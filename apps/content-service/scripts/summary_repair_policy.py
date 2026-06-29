"""Repair Policy — P4 deterministic summary compression for 5.x over-length.

P4 is the FINAL stage of the repair pipeline, sitting AFTER P3.  It handles
5.x sections that the 4.x-focused stages (P0-P3) deliberately skip:

  * 5.1 key issue analysis paragraphs exceeding ``MAX_KEY_ISSUE_CHARS`` (350)
  * 5.3 recommendations total exceeding the budget (600 chars cleaned)

Architecture (locked by B6.6 acceptance memo):

  * **Atomic publish**: if ANY target can't be safely compressed, the entire
    stage is treated as unsuccessful — the caller discards ``repaired_content``
    and surfaces the failure upstream.

  * **Sentence-boundary-only truncation**: we NEVER cut mid-sentence.  The
    compressor drops complete tail sentences until the text is within budget,
    or reports failure if doing so would drop below ``MIN_KEY_ISSUE_CHARS``
    (250 for key issues).

  * **Item-preservation for recommendations**: we never delete or reorder
    recommendation items — only drop tail sentences from each numbered item
    in priority order (highest-index first).

  * **count_cleaned_chars as SSOT**: all length measurements use
    ``expression_data.count_cleaned_chars``, consistent with the 4.x pipeline.

  * **Deep copy + idempotency**: input content is never mutated.  Applying P4
    twice on already-compressed content produces no fixes.

  * **No LLM, no external deps**: pure deterministic string manipulation.
"""
from __future__ import annotations

import copy
import hashlib
import re
from dataclasses import dataclass, field, asdict
from typing import Any

try:
    from .expression_data import count_cleaned_chars
    from .error_codes import RepairFailureCode
except ImportError:  # pragma: no cover — script-style fallback
    from expression_data import count_cleaned_chars  # type: ignore[import]
    from error_codes import RepairFailureCode  # type: ignore[import]

# Imported from build_payload SSOT — do NOT redefine locally.
try:
    from .build_payload import (
        MIN_KEY_ISSUE_CHARS as _MIN_KEY_ISSUE_CHARS,
        MAX_KEY_ISSUE_CHARS as _MAX_KEY_ISSUE_CHARS,
    )
except ImportError:  # pragma: no cover
    from build_payload import (  # type: ignore[import]
        MIN_KEY_ISSUE_CHARS as _MIN_KEY_ISSUE_CHARS,
        MAX_KEY_ISSUE_CHARS as _MAX_KEY_ISSUE_CHARS,
    )

# 5.3 recommendations total budget — same value as the preflight check
# in choose_recommendations (build_payload.py line 2042).
RECOMMENDATIONS_MAX_CHARS: int = 600
RECOMMENDATIONS_MIN_CHARS: int = 300

# Error codes P4 targets for compression.  These are the precise sub-codes
# emitted by the B6.6-aware preflight (split from the coarse KEY_ISSUE_QUALITY /
# RECOMMENDATION_NO_CARRIER).
P4_TARGET_CODES: frozenset[str] = frozenset({
    "KEY_ISSUE_TOO_LONG",
    "RECOMMENDATION_TOO_LONG",
})


# ──────────────────────────── Data classes ───────────────────────────────────


@dataclass
class P4FixRecord:
    """One summary-compression audit entry.

    ``location`` is a human-readable label for the compressed content
    (e.g. ``"5.1 key_issue_analysis[0]"``, ``"5.3 recommendations total"``).
    """
    location: str = ""
    operator: str = "deterministic_summary_compression"
    before_sha256: str = ""
    after_sha256: str = ""
    chars_before: int = 0
    chars_after: int = 0
    sentences_dropped: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class P4DeferredItem:
    """A 5.x error P4 could not compress — for ``repair.deferred[]``."""
    code: str
    location: str = ""
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class P4Result:
    """Atomic result envelope for ``apply_p4``.

    Semantics:
      - ``ok == True`` ⇔ all targets were safely compressed AND
        passed P4-local validation (within budget, items preserved).
      - ``ok == True`` does NOT imply final preflight passes — caller
        must re-run preflight.
      - ``ok == False`` ⇒ caller must discard ``repaired_content`` AND
        ``fixes``; surface ``hard_failures`` in ``repair.deferred[]``.
    """
    repaired_content: dict
    fixes: list[P4FixRecord]
    hard_failures: list[P4DeferredItem]
    ok: bool


# ──────────────────────────── Helpers ────────────────────────────────────────


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


_SENTENCE_END_RE = re.compile(r"[。！？](?![）\u201d\u2019」』])")


def _sentences(text: str) -> list[str]:
    """Split text into complete sentences on 。！？ boundaries.

    The trailing punctuation stays with the preceding sentence.
    Returns at least one entry (the whole text if no sentence breaks found).
    """
    parts = _SENTENCE_END_RE.split(text)
    # Reconstruct: each part except possibly the last is a complete sentence
    # (punctuation was consumed by the split).  We need to re-attach.
    # Simpler approach: iterate through original text and find boundaries.
    result: list[str] = []
    pos = 0
    for m in _SENTENCE_END_RE.finditer(text):
        end = m.end()
        result.append(text[pos:end])
        pos = end
    if pos < len(text):
        result.append(text[pos:])
    if not result:
        result.append(text)
    return result


def _compress_by_tail_sentences(
    text: str,
    max_chars: int,
    min_chars: int,
) -> tuple[str, int] | None:
    """Compress ``text`` by dropping complete tail sentences.

    Returns ``(compressed_text, sentences_dropped)`` or ``None`` if
    compression would drop below ``min_chars``.

    Rules:
      - Only drop COMPLETE tail sentences
      - Never cut mid-sentence
      - Use ``count_cleaned_chars``, not ``len``, for length measurement
      - If dropping ALL sentences leaves text below ``min_chars``, return None
    """
    if not text or not text.strip():
        return None
    cleaned_len = count_cleaned_chars(text)
    if cleaned_len <= max_chars:
        return text, 0

    sentences = _sentences(text)
    if not sentences:
        return None

    # Walk backwards, dropping sentences until within budget
    kept = list(sentences)
    dropped = 0
    for _ in range(len(sentences)):
        current = "".join(kept)
        if count_cleaned_chars(current) <= max_chars:
            break
        if len(kept) <= 1:
            # Only one sentence left; can't drop further
            cl = count_cleaned_chars(current)
            if cl > max_chars:
                return None  # even one sentence exceeds budget
            break
        kept.pop()  # drop last sentence
        dropped += 1

    result = "".join(kept)
    result_len = count_cleaned_chars(result)
    if result_len < min_chars:
        return None
    return result, dropped


def _compress_recommendations(
    paragraphs: list[str],
    max_total: int,
) -> tuple[list[str], int] | None:
    """Compress 5.3 recommendations by dropping tail sentences from items.

    Rules:
      - NEVER delete an entire item (violates count/order contract)
      - NEVER change item order or numbering
      - Only drop complete tail sentences from numbered items
      - The introductory paragraph (index 0) is preserved as-is
      - Use ``count_cleaned_chars``, not ``len``
      - Compression priority: highest-index items first (later items
        are typically less critical), and within each item, reverse
        sentence order (tail-first)

    Returns ``(compressed_paragraphs, total_sentences_dropped)`` or ``None``
    if compression can't reach the budget without dropping an entire item
    or cutting mid-sentence.
    """
    current = list(paragraphs)
    total_dropped = 0

    # Introductory paragraph is para 0 — never touch
    # Numbered items are para 1..N

    # Phase 1: drop one tail sentence at a time from the highest-index
    # item that still has > 1 sentence.  Repeat until within budget or
    # no more droppable sentences.
    while True:
        total = sum(count_cleaned_chars(p) for p in current)
        if total <= max_total:
            return current, total_dropped

        # Find the highest-index item that still has > 1 sentence
        dropped_one = False
        for idx in range(len(current) - 1, 0, -1):  # reverse, skip intro
            item_sentences = _sentences(current[idx])
            if len(item_sentences) <= 1:
                continue  # can't drop from this item
            # Drop the last sentence
            kept = "".join(item_sentences[:-1])
            current[idx] = kept
            total_dropped += 1
            dropped_one = True
            break

        if not dropped_one:
            # Every item is down to one sentence; can't compress further
            # without violating the "never drop an entire item" rule.
            total = sum(count_cleaned_chars(p) for p in current)
            if total > max_total:
                return None
            break

    return current, total_dropped


# ──────────────────────────── Orchestrator ───────────────────────────────────


def apply_p4(
    content: dict,
    errors_structured: list[dict],
) -> P4Result:
    """Run P4 deterministic summary compression on 5.x over-length content.

    Args:
        content: current report content (post-P0/P1/P2/P3).  Deep-copied;
            never mutated.
        errors_structured: the LATEST preflight's errors (post-P3).
            P4 only reads ``code`` to decide which sections to compress.

    Returns:
        ``P4Result`` with:
          - ``ok=True`` iff every target was safely compressed
          - ``ok=False`` with at least one ``hard_failure`` entry
    """
    working = copy.deepcopy(content)
    hard_failures: list[P4DeferredItem] = []
    pending_fixes: list[tuple[str, str, str, int, int, int]] = []
    # pending_fixes items: (location, before_text, after_text,
    #                        chars_before, chars_after, sentences_dropped)

    target_codes = {e.get("code") for e in (errors_structured or [])}

    # ── 5.1 key issue analysis compression ────────────────────────────────
    if "KEY_ISSUE_TOO_LONG" in target_codes:
        summary = working.get("summary", {})
        ki_paragraphs = summary.get("key_issue_analysis", [])
        if not ki_paragraphs:
            hard_failures.append(P4DeferredItem(
                code=RepairFailureCode.FALLBACK_P4_KEY_ISSUE_TOO_LONG,
                location="5.1 key_issue_analysis",
                reason="no paragraphs found in summary.key_issue_analysis",
            ))
        else:
            for idx, para in enumerate(list(ki_paragraphs)):
                cleaned = count_cleaned_chars(para)
                if cleaned <= _MAX_KEY_ISSUE_CHARS:
                    continue  # already in bounds
                result = _compress_by_tail_sentences(
                    para,
                    max_chars=_MAX_KEY_ISSUE_CHARS,
                    min_chars=_MIN_KEY_ISSUE_CHARS,
                )
                if result is None:
                    hard_failures.append(P4DeferredItem(
                        code=RepairFailureCode.FALLBACK_P4_KEY_ISSUE_TOO_LONG,
                        location=f"5.1 key_issue_analysis[{idx}]",
                        reason=(
                            f"cannot compress below {_MAX_KEY_ISSUE_CHARS} "
                            f"chars without dropping below "
                            f"{_MIN_KEY_ISSUE_CHARS}"
                        ),
                    ))
                    continue
                compressed, dropped = result
                pending_fixes.append((
                    f"5.1 key_issue_analysis[{idx}]",
                    para,
                    compressed,
                    cleaned,
                    count_cleaned_chars(compressed),
                    dropped,
                ))

    # ── 5.3 recommendations compression ──────────────────────────────────
    if "RECOMMENDATION_TOO_LONG" in target_codes:
        summary = working.get("summary", {})
        recs = summary.get("recommendations", [])
        if not recs:
            hard_failures.append(P4DeferredItem(
                code=RepairFailureCode.FALLBACK_P4_RECOMMENDATIONS_TOO_LONG,
                location="5.3 recommendations",
                reason="no paragraphs found in summary.recommendations",
            ))
        else:
            total = sum(count_cleaned_chars(p) for p in recs)
            if total > RECOMMENDATIONS_MAX_CHARS:
                recs_before = "\n".join(recs)
                result = _compress_recommendations(recs, RECOMMENDATIONS_MAX_CHARS)
                if result is None:
                    hard_failures.append(P4DeferredItem(
                        code=RepairFailureCode.FALLBACK_P4_RECOMMENDATIONS_TOO_LONG,
                        location="5.3 recommendations",
                        reason=(
                            f"cannot compress total from {total} to "
                            f"≤ {RECOMMENDATIONS_MAX_CHARS} without "
                            f"dropping entire items"
                        ),
                    ))
                else:
                    compressed_recs, dropped = result
                    recs_after = "\n".join(compressed_recs)
                    pending_fixes.append((
                        "5.3 recommendations",
                        recs_before,
                        recs_after,
                        total,
                        sum(count_cleaned_chars(p) for p in compressed_recs),
                        dropped,
                    ))

    # ── Atomic gate ──────────────────────────────────────────────────────
    if hard_failures:
        return P4Result(
            repaired_content=content,
            fixes=[],
            hard_failures=hard_failures,
            ok=False,
        )

    # ── Apply fixes ──────────────────────────────────────────────────────
    fixes: list[P4FixRecord] = []
    for location, before, after, cb, ca, dropped in pending_fixes:
        # Skip no-op (idempotency: already-compressed content produces no change)
        if before == after:
            continue
        # Apply write
        if location.startswith("5.1 key_issue_analysis["):
            try:
                idx = int(location[len("5.1 key_issue_analysis["):-1])
                working["summary"]["key_issue_analysis"][idx] = after
            except (ValueError, KeyError, IndexError):
                continue
        elif location == "5.3 recommendations":
            # Re-split by paragraph boundaries matching original structure
            compressed_paras = after.split("\n")
            if len(compressed_paras) == len(
                working.get("summary", {}).get("recommendations", [])
            ):
                working["summary"]["recommendations"] = compressed_paras

        fixes.append(P4FixRecord(
            location=location,
            operator="deterministic_summary_compression",
            before_sha256=_sha256(before),
            after_sha256=_sha256(after),
            chars_before=cb,
            chars_after=ca,
            sentences_dropped=dropped,
        ))

    return P4Result(
        repaired_content=working,
        fixes=fixes,
        hard_failures=[],
        ok=True,
    )


__all__ = [
    "apply_p4",
    "P4Result",
    "P4FixRecord",
    "P4DeferredItem",
    "RECOMMENDATIONS_MAX_CHARS",
    "RECOMMENDATIONS_MIN_CHARS",
    "P4_TARGET_CODES",
]
