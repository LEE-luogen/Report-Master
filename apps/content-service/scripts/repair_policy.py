"""Repair Policy — P0 local format fixes.

Pure, idempotent transformations on 4.x analysis paragraphs. Does NOT call
any AI model and does NOT pad content with stock phrases. P1 (data-driven
padding), P2 (single-paragraph AI rewrite), P3 (data-driven fallback) are
implemented in later batches (B4–B6).

Contract (set by B3 review):
  - apply_p0() must DEEP-COPY the incoming content. Callers' originals are
    never mutated.
  - Letter-option replacement is strictly per-question — we look up the
    question by the ErrorItem.question_ref and use that question's
    label→text mapping. No global A/B/C/D map ever flows here.
  - Punctuation/full-width fixes touch only PROVABLY safe cases: consecutive
    Chinese punctuation collapse, and Chinese-adjacent half-width
    , . ; → full-width. Numbers, percentages, decimals, ellipses, dates,
    and ASCII letters are off-limits.
  - Fix hashes are SHA-256 — never Python's built-in hash() (PYTHONHASHSEED
    randomizes it).

The module emits a structured ``RepairResult`` so the caller can attach a
top-level ``repair`` audit block on the wire (NOT inside data.* — data must
stay a clean structured_content.v1 payload).
"""
from __future__ import annotations

import copy
import hashlib
import re
from dataclasses import dataclass, field, asdict
from typing import Any


try:
    from .expression_data import LETTER_OPTION_PATTERNS
except ImportError:  # pragma: no cover — script-style import fallback
    from expression_data import LETTER_OPTION_PATTERNS  # type: ignore


# ──────────────────────────── Public data shape ────────────────────────────


@dataclass
class FixRecord:
    """One paragraph's repair audit entry."""

    section_number: str
    question_ref: str
    subtitle: str
    paragraph_id: str | None = None
    operators: list[str] = field(default_factory=list)  # e.g. ["normalize_whitespace", "replace_letter_options"]
    before_sha256: str = ""
    after_sha256: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DeferredItem:
    """An error P0 could not fix; should be picked up by P1/P2 in later batches."""

    code: str
    section_number: str | None = None
    question_ref: str | None = None
    subtitle: str | None = None
    paragraph_id: str | None = None
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RepairResult:
    content: dict
    fixes_applied: list[FixRecord] = field(default_factory=list)
    deferred: list[DeferredItem] = field(default_factory=list)

    def to_wire(self, *, applied: bool, stages: list[str] | None = None) -> dict[str, Any]:
        """Render the top-level ``repair`` field for the HTTP response."""
        return {
            "applied": applied,
            "stages": stages or (["P0"] if applied else []),
            "fixes_applied": [f.to_dict() for f in self.fixes_applied],
            "deferred": [d.to_dict() for d in self.deferred],
        }

    def merge_p1(self, p1_fixes: list) -> None:
        """Merge P1 PadFixRecord list into fixes_applied as dict entries.

        PadFixRecord uses ``operator`` (str); we store it as
        ``operators: [operator]`` to match the FixRecord wire shape.
        """
        for pf in p1_fixes:
            d = pf.to_dict()
            ops = [d.pop("operator")] if d.get("operator") else []
            d.pop("padded", None)  # internal field, not wire
            d["operators"] = ops
            # Wrap in a FixRecord so to_wire serializes it correctly.
            self.fixes_applied.append(FixRecord(
                section_number=d.get("section_number", ""),
                question_ref=d.get("question_ref", ""),
                subtitle=d.get("subtitle", ""),
                paragraph_id=d.get("paragraph_id"),
                operators=ops,
                before_sha256=d.get("before_sha256", ""),
                after_sha256=d.get("after_sha256", ""),
            ))

    def merge_p2(self, p2_fixes: list) -> None:
        """Merge P2 RewriteRecord list into fixes_applied as FixRecord entries.

        RewriteRecord uses ``operator`` (str, fixed ``"p2_llm_rewrite"``)
        and carries diagnostic fields (triggered_codes / input_tokens /
        output_tokens / duration_s).  Those extra fields are dropped from
        the wire shape to match FixRecord's contract — they remain
        accessible on the source RewriteRecord for metrics/debugging.
        """
        for pf in p2_fixes:
            d = pf.to_dict()
            ops = [d.pop("operator")] if d.get("operator") else []
            for extra in ("triggered_codes", "input_tokens", "output_tokens", "duration_s"):
                d.pop(extra, None)
            d["operators"] = ops
            self.fixes_applied.append(FixRecord(
                section_number=d.get("section_number", ""),
                question_ref=d.get("question_ref", ""),
                subtitle=d.get("subtitle", ""),
                paragraph_id=d.get("paragraph_id"),
                operators=ops,
                before_sha256=d.get("before_sha256", ""),
                after_sha256=d.get("after_sha256", ""),
            ))

    def merge_p3(self, p3_fixes: list) -> None:
        """Merge P3 FallbackRecord list into fixes_applied as dict entries.

        FallbackRecord uses ``operator`` (str, fixed "deterministic_fallback")
        and carries extra audit fields (``triggered_by`` / ``chars_before`` /
        ``chars_after`` / ``used_facts``).  Those extra fields are dropped
        from the wire shape to match FixRecord's contract — they remain
        accessible via the source FallbackRecord for ops/debugging.
        """
        for pf in p3_fixes:
            d = pf.to_dict()
            ops = [d.pop("operator")] if d.get("operator") else []
            # Strip P3-specific audit fields from wire shape
            for extra in ("triggered_by", "chars_before", "chars_after", "used_facts"):
                d.pop(extra, None)
            d["operators"] = ops
            self.fixes_applied.append(FixRecord(
                section_number=d.get("section_number", ""),
                question_ref=d.get("question_ref", ""),
                subtitle=d.get("subtitle", ""),
                paragraph_id=d.get("paragraph_id"),
                operators=ops,
                before_sha256=d.get("before_sha256", ""),
                after_sha256=d.get("after_sha256", ""),
            ))

    def merge_p4(self, p4_fixes: list) -> None:
        """Merge P4 P4FixRecord list into fixes_applied as FixRecord entries.

        P4FixRecord uses ``location`` (str, e.g. ``"5.1 key_issue_analysis[0]"``)
        and carries audit fields (chars_before / chars_after /
        sentences_dropped).  ``location`` is mapped to ``section_number``;
        other diagnostic fields are dropped from the wire.
        """
        for pf in p4_fixes:
            d = pf.to_dict()
            ops = [d.pop("operator")] if d.get("operator") else []
            for extra in ("chars_before", "chars_after", "sentences_dropped"):
                d.pop(extra, None)
            d["operators"] = ops
            self.fixes_applied.append(FixRecord(
                section_number=d.get("location", ""),
                question_ref="",
                subtitle="",
                paragraph_id=None,
                operators=ops,
                before_sha256=d.get("before_sha256", ""),
                after_sha256=d.get("after_sha256", ""),
            ))


# ──────────────────────────── Hash helper ────────────────────────────


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ──────────────────────────── P0 operators ────────────────────────────
# Each operator is a pure str -> str function. They must be idempotent
# (apply(apply(x)) == apply(x)) so re-running P0 on already-clean text is a
# no-op. Operators NEVER:
#   - touch numbers, ASCII letters, percentages, dates, ellipses
#   - change paragraph length in semantically meaningful ways
#   - invent content


def normalize_whitespace(text: str) -> str:
    """Collapse runs of whitespace to a single space, then strip ends.

    Whitespace inside Chinese prose is mostly noise; we collapse but don't
    delete so that any Chinese/ASCII boundary the model placed survives.
    The downstream char-count metric (count_cleaned_chars) drops ALL
    whitespace anyway, so the exact in-text spacing doesn't affect length.
    """
    return re.sub(r"\s+", " ", text).strip()


# Safe duplicate-punctuation collapse: only the punctuation marks that have
# zero risk of touching numbers, decimals, or English idioms.
_DUP_PUNCT_RULES = [
    (re.compile(r"，{2,}"), "，"),
    (re.compile(r"。{2,}"), "。"),
    (re.compile(r"；{2,}"), "；"),
    (re.compile(r"、{2,}"), "、"),
    # Mixed Chinese-comma / Chinese-period sequences (the model sometimes
    # emits "，。" or "。，"). Keep the period — sentence boundary wins.
    (re.compile(r"[，、]+(。)"), r"\1"),
]


def fix_punctuation(text: str) -> str:
    """Collapse provably-safe consecutive Chinese punctuation.

    Explicitly avoids:
      - half-width period . (decimals, ellipses, abbreviations)
      - half-width comma , (English idioms, numeric formatting)
      - percent sign and digits
      - ellipsis …… ...
      - hyphen/dash in dates and ranges

    No "add a missing period at the end" — that's not a preflight error and
    silently appending punctuation can change boundary semantics.
    """
    out = text
    for pattern, replacement in _DUP_PUNCT_RULES:
        out = pattern.sub(replacement, out)
    return out


# Chinese codepoint range used for "next to a Chinese char" detection.
_CN = r"\u4e00-\u9fff"

# Half→full width conversions that fire ONLY when both neighbours are
# Chinese characters. This guarantees we never touch:
#   - "39.13%"  (digits on both sides of the dot)
#   - "Plan B." (ASCII letter on the left)
#   - "2024-01-15" (digits and hyphens around)
# A full-width period inside numeric context would corrupt the value.
_HALF_TO_FULL_RULES = [
    (re.compile(rf"(?<=[{_CN}]),(?=[{_CN}])"), "，"),
    (re.compile(rf"(?<=[{_CN}]);(?=[{_CN}])"), "；"),
    (re.compile(rf"(?<=[{_CN}]):(?=[{_CN}])"), "："),
    # NOTE: half-width "." is deliberately NOT converted. Even between
    # Chinese chars it can legitimately appear in mixed-language tokens
    # (e.g. "用药.md", model artifacts) and the cost of corruption far
    # exceeds the benefit of cleanup. Preflight does not require Chinese
    # period anyway.
]


def half_to_full_width(text: str) -> str:
    """Convert half-width , ; : to full-width ONLY between two Chinese chars."""
    out = text
    for pattern, repl in _HALF_TO_FULL_RULES:
        out = pattern.sub(repl, out)
    return out


# ── Letter-option replacement ──────────────────────────────────────────

# Context pattern for option-selection verbs immediately preceding a letter label.
# Only these verbs justify automatic replacement of a bare [ABCD]. token.
_OPTION_VERB_PATTERN = re.compile(
    r"(?:选择|选了|答案为|答为|回答|勾选|填写|选取|优先选择|倾向于)\s*([ABCD])\."
)


# Build the question option map once per question — strictly per-ref.
def _option_map_for(question: dict | None) -> dict[str, str]:
    """Return {'A': '医生推荐', 'B': ...} for ONE question; empty if unresolved."""
    if not isinstance(question, dict):
        return {}
    out: dict[str, str] = {}
    for opt in question.get("options", []) or []:
        label = str(opt.get("label", "")).strip().upper()
        text = str(opt.get("text", "")).strip()
        if label in {"A", "B", "C", "D"} and text:
            out[label] = text
    return out


def replace_letter_options(text: str, question: dict | None) -> tuple[str, bool]:
    """Replace letter-option tokens using THIS question's mapping only.

    Returns (new_text, fully_resolved). ``fully_resolved`` is True iff
    every letter-option occurrence found in the text was replaced; if any
    letter remained (mapping missing, ambiguous context), the caller MUST
    defer the original error to P2 — never silently drop the token.

    Automatic replacement is STRICT — only three safe contexts:

      1. ``选项A`` → mapping text.  If the option text already immediately
         follows (e.g. ``选项A非常了解``), strip ONLY the ``选项A`` prefix
         to avoid duplication.
      2. ``A.<mapping-text>`` — label immediately followed by its own option
         text → strip just the ``A.`` label, keep the text intact.
      3. Option-selection verb (选择/选了/答案为/答为/回答/勾选/填写/
         选取/优先选择/倾向于) + ``A.`` → replace with mapping text.

      Anything else (bare ``A.`` without verb context, ``Plan B.``,
      ``维生素D.``) → leave text unchanged, return fully_resolved=False
      so the caller defers.
    """
    mapping = _option_map_for(question)

    new_text = text

    # ─ Case 1: 选项A with duplicate protection ─
    def _sub_option_word(m: re.Match[str]) -> str:
        letter = m.group(1)
        if letter not in mapping:
            return m.group(0)  # unmapped → leave
        opt_text = mapping[letter]
        # Duplicate protection: if option text already immediately follows,
        # strip only the 选项X prefix (avoid 选项A非常了解 → 非常了解非常了解)
        after = new_text[m.end():]
        if after.startswith(opt_text):
            return ""  # strip prefix only
        return opt_text

    new_text = re.sub(r"选项([ABCD])", _sub_option_word, new_text)

    # ─ Case 2: A.<mapping-text> → strip just the "A." label ─
    def _sub_dot_label_case2(m: re.Match[str]) -> str:
        letter = m.group(1)
        if letter not in mapping:
            return m.group(0)
        opt_text = mapping[letter]
        tail = new_text[m.end():]
        if tail.startswith(opt_text):
            return ""  # strip label; keep mapping text
        return m.group(0)  # not case-2; leave for case-3 or defer

    new_text = re.sub(r"(?<![A-Za-z])([ABCD])\.", _sub_dot_label_case2, new_text)

    # ─ Case 3: option-verb + A. → replace with mapping text ─
    def _sub_verb_label(m: re.Match[str]) -> str:
        letter = m.group(1)
        if letter not in mapping:
            return m.group(0)  # unmapped → leave
        # Replace just the letter-label part; keep the verb
        return m.group(0)[: m.start(1) - m.start()] + mapping[letter]

    new_text = _OPTION_VERB_PATTERN.sub(_sub_verb_label, new_text)

    # Did anything letter-shaped survive?
    fully_resolved = not any(re.search(p, new_text) for p in LETTER_OPTION_PATTERNS)
    return new_text, fully_resolved

# ──────────────────────────── Orchestrator ────────────────────────────


# Codes P0 attempts to fix. Other codes (TOO_SHORT, TOO_LONG, MISSING_*,
# PARAGRAPH_COUNT, ...) are out of P0's scope and stay as errors for the
# 2nd preflight pass; B4-B6 will handle them.
_P0_HANDLED_CODES = {
    "LETTER_OPTION",
    "FORBIDDEN_SUGGESTION_LANGUAGE",  # P0 can't safely strip "建议" — defer
    "PROSE_QUALITY",                  # mostly defer; whitespace ops may help
}


def _iter_4x_paragraphs(content: dict):
    """Yield (paragraph_id, section_number, subtitle, subtopic, idx).

    paragraph_id format: ``"{section_number}#{subtopic_index}#{paragraph_index}"`` where
    ``subtopic_index`` is the positional index within the section's
    subtopics list (0-based).  This is stable across runs and matches the
    ``paragraph_id`` emitted by ``require_ai_analysis_paragraphs`` in
    ``build_payload.py``.
    """
    for section in content.get("result_analysis", []) or []:
        sn = section.get("section_number", "")
        for st_idx, subtopic in enumerate(section.get("subtopics", []) or []):
            subtitle = subtopic.get("subtitle", subtopic.get("title", ""))
            for idx, _para in enumerate(subtopic.get("paragraphs", []) or []):
                pid = f"{sn}#{st_idx}#{idx}"
                yield pid, sn, subtitle, subtopic, idx


def _questionnaire_index(questionnaire: dict | None) -> dict[str, dict]:
    """Build {question_ref: question_dict} for per-ref lookups."""
    out: dict[str, dict] = {}
    if not isinstance(questionnaire, dict):
        return out
    for q in questionnaire.get("questions", []) or []:
        num = q.get("number")
        if isinstance(num, int):
            out[f"q{num:02d}"] = q
    return out


def apply_p0(
    content: dict,
    errors_structured: list[dict],
    questionnaire: dict | None,
) -> RepairResult:
    """Run P0 local format fixes on the failed 4.x paragraphs.

    Args:
        content: parsed report content; will NOT be mutated (deep-copied).
        errors_structured: list of ErrorItem dicts from preflight.
        questionnaire: the original questionnaire payload (for letter-option
            mapping). Pass None to disable letter-option repair entirely.

    Returns a RepairResult with the repaired content (deep copy), a list of
    per-paragraph fix records, and a tentative deferred list.

    The caller (app.py) MUST rebuild ``deferred`` after the 2nd preflight:
      - 2nd preflight passes → ``deferred = []``
      - 2nd preflight fails  → ``deferred`` = all errors from 2nd preflight,
        with ``reason`` supplemented from tentative deferred where the
        ``(paragraph_id, code)`` matches.
    """
    # Hard contract: never mutate the caller's content.
    repaired = copy.deepcopy(content)
    fixes: list[FixRecord] = []
    deferred: list[DeferredItem] = []

    # Group failed paragraphs by paragraph_id (stable identifier from
    # require_ai_analysis_paragraphs). Errors without paragraph_id cannot
    # be safely located and are deferred immediately.
    failed_by_pid: dict[str, list[dict]] = {}
    for err in errors_structured or []:
        pid = err.get("paragraph_id")
        if not pid:
            # No stable id — cannot locate; defer immediately.
            deferred.append(DeferredItem(
                code=err.get("code", ""),
                section_number=err.get("section_number"),
                question_ref=err.get("question_ref"),
                subtitle=err.get("subtitle"),
                reason="missing paragraph_id; cannot locate paragraph for repair",
            ))
            continue
        failed_by_pid.setdefault(pid, []).append(err)

    if not failed_by_pid:
        return RepairResult(content=repaired, fixes_applied=fixes, deferred=deferred)

    q_index = _questionnaire_index(questionnaire)

    # Walk the 4.x structure and only touch paragraphs that match a failure.
    for pid, sn, subtitle, subtopic, idx in _iter_4x_paragraphs(repaired):
        errs = failed_by_pid.get(pid)
        if not errs:
            continue  # Already-passing paragraph — strictly do not rewrite.

        qref = next(
            (e.get("question_ref") for e in errs if e.get("question_ref")),
            "",
        )

        paragraphs = subtopic.get("paragraphs", []) or []
        if idx >= len(paragraphs):
            continue
        original = str(paragraphs[idx] or "")
        if not original:
            continue

        before = original
        operators: list[str] = []
        current = original

        # ── R0.1 whitespace ──
        new = normalize_whitespace(current)
        if new != current:
            operators.append("normalize_whitespace")
            current = new

        # ── R0.2 punctuation ──
        new = fix_punctuation(current)
        if new != current:
            operators.append("fix_punctuation")
            current = new

        # ── R0.3 half→full width ──
        new = half_to_full_width(current)
        if new != current:
            operators.append("half_to_full_width")
            current = new

        # ── R0.4 letter options (only if this question has a LETTER_OPTION error) ──
        has_letter_err = any(
            e.get("code") == "LETTER_OPTION" for e in errs
        )
        letter_resolved = True
        if has_letter_err:
            question = q_index.get(qref)
            new, letter_resolved = replace_letter_options(current, question)
            if new != current:
                operators.append("replace_letter_options")
                current = new
            if not letter_resolved:
                deferred.append(
                    DeferredItem(
                        code="LETTER_OPTION",
                        section_number=sn,
                        question_ref=qref,
                        subtitle=subtitle,
                        paragraph_id=pid,
                        reason="ambiguous_context; deferred to P2 single-paragraph rewrite",
                    )
                )

        # NOTE: non-letter errors (TOO_SHORT, MISSING_*, etc.) are NOT
        # appended to deferred here. The caller rebuilds deferred from the
        # 2nd preflight's errors_structured, supplementing reason from
        # tentative deferred where (paragraph_id, code) matches.

        # Only record a fix if we actually changed the text.
        if current != before:
            paragraphs[idx] = current
            subtopic["paragraphs"] = paragraphs
            fixes.append(
                FixRecord(
                    section_number=sn,
                    question_ref=qref,
                    subtitle=subtitle,
                    paragraph_id=pid,
                    operators=operators,
                    before_sha256=_sha256(before),
                    after_sha256=_sha256(current),
                )
            )

    return RepairResult(content=repaired, fixes_applied=fixes, deferred=deferred)


__all__ = [
    "RepairResult",
    "FixRecord",
    "DeferredItem",
    "apply_p0",
    "normalize_whitespace",
    "fix_punctuation",
    "half_to_full_width",
    "replace_letter_options",
]
