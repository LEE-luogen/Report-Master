"""Repair Policy — P1 data-driven padding for short 4.x paragraphs.

This module adds a SINGLE data-grounded sentence to paragraphs that are
too short (deficit ≤ 30 chars after P0).  Every inserted fact is derived
strictly from the original questionnaire options (pct / count / text).
We never invent medical claims, efficacy conclusions, or generic
fillers such as "注意休息" or "合理饮食".

B4 hardening (post-review): see git history c59a74b → d6e426a.

B6 refactor: fact-generation logic extracted to ``facts_helpers`` (SSOT
shared with P3 fallback).  Public output of ``unused_facts_for_question``
remains byte-identical with B4.

Contract:
  - ``pad_one_paragraph`` returns (maybe_padded_text, padded) — ``padded``
    is True only when the text was actually extended AND now meets
    MIN_ANALYSIS_CHARS.
  - ``apply_p1`` deep-copies content, walks failed 4.x paragraphs that
    carry a ``TOO_SHORT`` error with valid ``paragraph_id``, and returns a
    result tuple suitable for the multi-stage repair audit in ``app.py``.
  - Facts are derived ONLY from ``question["options"]``.  If no unused
    fact exists for a question, padding cannot occur and the paragraph
    stays untouched (caller defers to P2).
"""
from __future__ import annotations

import copy
import hashlib
import re
from dataclasses import dataclass, asdict
from typing import Any

try:
    from .expression_data import MIN_ANALYSIS_CHARS, MAX_ANALYSIS_CHARS, count_cleaned_chars
    from .facts_helpers import (
        sorted_options,
        build_neutral_option_facts,
        build_rank_facts,
        build_aggregate_facts,
    )
except ImportError:
    from expression_data import (  # type: ignore[import]
        MIN_ANALYSIS_CHARS,
        MAX_ANALYSIS_CHARS,
        count_cleaned_chars,
    )
    from facts_helpers import (  # type: ignore[import]
        sorted_options,
        build_neutral_option_facts,
        build_rank_facts,
        build_aggregate_facts,
    )


# ──────────────────────────── Fact generation ────────────────────────────


def unused_facts_for_question(question: dict | None, used_text: str) -> list[str]:
    """Return fact strings derived from *this* question's options that are NOT
    already present in ``used_text`` (significant-token substring match).

    Returns an empty list when the question dict is None or has no options,
    or when every candidate fact has already been mentioned.

    B6 refactor: implementation delegates to ``facts_helpers``; output is
    byte-identical with B4.
    """
    if not isinstance(question, dict):
        return []
    options = sorted_options(question)
    if not options:
        return []

    candidates: list[str] = []

    # Per-option neutral facts (no rank labels)
    for opt in options:
        candidates.extend(build_neutral_option_facts(opt))

    # Role-restricted rank facts
    candidates.extend(build_rank_facts(options))

    # Aggregate fact (single-choice only)
    candidates.extend(build_aggregate_facts(question, options))

    # Dedup while preserving order, then filter against used_text
    seen: set[str] = set()
    facts: list[str] = []
    for f in candidates:
        if f in seen:
            continue
        seen.add(f)
        if _is_new_fact(f, used_text):
            facts.append(f)
    return facts


def _is_new_fact(fact: str, used_text: str) -> bool:
    """Return True if the fact's significant tokens are NOT in used_text.

    'Significant' means digits/percentages and Chinese word segments of
    length ≥ 2. Once any significant token is found in the paragraph, the
    fact is considered already-present.
    """
    lo_used = used_text.lower()
    tokens = re.findall(r"\d+(?:\.\d+)?%?|[^\x00-\x7f]{2,}", fact)
    if not tokens:
        return False
    for tok in tokens:
        if tok.lower() in lo_used:
            return False
    return True


# ──────────────────────────── Padding logic ────────────────────────────


_CLOSING_MARKERS: tuple[str, ...] = ("整体看", "整体来看", "后续", "仍需", "仍")
_SENTENCE_ENDERS: str = "。！？；.!?;"


def _rightmost_marker_pos(paragraph: str) -> int:
    """Return the rightmost occurrence position across ALL closing markers.

    Returns -1 when no marker is present.
    """
    best = -1
    for marker in _CLOSING_MARKERS:
        pos = paragraph.rfind(marker)
        if pos > best:
            best = pos
    return best


def _insert_fact(paragraph: str, fact: str) -> str:
    """Insert ``fact`` as a complete sentence at the rightmost legal position.

    句界保护：插入点左侧必须以句末标点结尾；不是则补「。」。
    Fact 自身以「。」结尾。
    """
    pos = _rightmost_marker_pos(paragraph)
    if pos > 0:
        left = paragraph[:pos]
        right = paragraph[pos:]
        if left and left[-1] not in _SENTENCE_ENDERS:
            left = left + "。"
        return left + fact + "。" + right
    # No marker → append at end with boundary protection
    tail = paragraph.rstrip()
    sep = "" if tail and tail[-1] in _SENTENCE_ENDERS else "。"
    return tail + sep + fact + "。"


def pad_one_paragraph(paragraph: str, question: dict | None, deficit: int) -> tuple[str, bool]:
    """Try to pad a single 4.x paragraph with ONE data-driven sentence.

    Returns ``(new_paragraph, success)``.  ``success`` is True when the
    resulting text meets ``count_cleaned_chars() >= MIN_ANALYSIS_CHARS``.

    单句语义（不可改）：本函数永远只插入**一句**事实。若一句不够补到
    MIN_ANALYSIS_CHARS，返回原段、success=False；上层应交 P2 处理，
    严禁循环堆叠多个事实。

    No-ops (returns the original unchanged) when:
      - ``deficit <= 0`` (already long enough)
      - ``deficit > 30`` (beyond P1 scope; caller should use P2)
      - No unused facts are available
      - All candidate facts would push the paragraph over MAX_ANALYSIS_CHARS
        OR fail to reach MIN_ANALYSIS_CHARS
    """
    if deficit <= 0 or deficit > 30:
        return paragraph, False

    facts = unused_facts_for_question(question, paragraph)
    if not facts:
        return paragraph, False

    for fact in facts:
        candidate = _insert_fact(paragraph, fact)
        cand_len = count_cleaned_chars(candidate)
        if cand_len > MAX_ANALYSIS_CHARS:
            continue  # 单句超过上限，试下一个事实
        if cand_len >= MIN_ANALYSIS_CHARS:
            return candidate, True
        # 单句不足以达标，按「一次一句」语义放弃，不尝试再加一句

    return paragraph, False


# ──────────────────────────── Orchestrator ────────────────────────────


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass
class PadFixRecord:
    """One paragraph's P1 data-padding audit entry."""
    section_number: str = ""
    question_ref: str = ""
    subtitle: str = ""
    paragraph_id: str | None = None
    operator: str = "pad_data_driven"
    before_sha256: str = ""
    after_sha256: str = ""
    padded: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def apply_p1(
    content: dict,
    errors_structured: list[dict],
    questionnaire: dict | None,
) -> tuple[dict, list[PadFixRecord]]:
    """Run P1 data-driven padding on TOO_SHORT 4.x paragraphs.

    Behavior (B4 hardened):
      - Deep-copies ``content``; never mutates caller's input.
      - For each ``TOO_SHORT`` error with a valid ``paragraph_id``, computes
        the **actual deficit from the current (post-P0) paragraph text**;
        skips paragraphs already long enough or still > 30 short.
      - Single-fact insertion only (delegates >30 deficit to P2).
    """
    repaired = copy.deepcopy(content)
    fixes: list[PadFixRecord] = []

    qref_by_pid: dict[str, str] = {}
    for err in errors_structured or []:
        if err.get("code") != "TOO_SHORT":
            continue
        pid = err.get("paragraph_id")
        if not pid:
            continue
        qref_by_pid.setdefault(pid, err.get("question_ref") or "")

    if not qref_by_pid:
        return repaired, fixes

    q_index: dict[str, dict] = {}
    if isinstance(questionnaire, dict):
        for q in questionnaire.get("questions", []) or []:
            num = q.get("number")
            if isinstance(num, int):
                q_index[f"q{num:02d}"] = q

    for section in repaired.get("result_analysis", []) or []:
        sn = section.get("section_number", "")
        for st_idx, subtopic in enumerate(section.get("subtopics", []) or []):
            subtitle = subtopic.get("subtitle", subtopic.get("title", ""))
            paragraphs = subtopic.get("paragraphs", []) or []
            for p_idx, _para in enumerate(paragraphs):
                pid = f"{sn}#{st_idx}#{p_idx}"
                if pid not in qref_by_pid:
                    continue
                qref = qref_by_pid[pid]
                question = q_index.get(qref)
                para = str(paragraphs[p_idx] or "")

                actual_deficit = MIN_ANALYSIS_CHARS - count_cleaned_chars(para)
                if actual_deficit <= 0:
                    continue
                if actual_deficit > 30:
                    continue

                new_para, success = pad_one_paragraph(para, question, actual_deficit)
                if success:
                    before = para
                    paragraphs[p_idx] = new_para
                    subtopic["paragraphs"] = paragraphs
                    fixes.append(PadFixRecord(
                        section_number=sn,
                        question_ref=qref,
                        subtitle=subtitle,
                        paragraph_id=pid,
                        operator="pad_data_driven",
                        before_sha256=_sha256(before),
                        after_sha256=_sha256(new_para),
                        padded=True,
                    ))

    return repaired, fixes


__all__ = [
    "unused_facts_for_question",
    "pad_one_paragraph",
    "apply_p1",
    "PadFixRecord",
]
