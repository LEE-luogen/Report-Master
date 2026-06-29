"""Repair Policy — P3 deterministic fallback rewriter.

P3 is the LAST gate of the repair pipeline.  For any 4.x analysis paragraph
that P0/P1 (and later P2) could not bring into compliance, P3 attempts a
**full deterministic rewrite** from the questionnaire's option data.

Architecture (v3 design, locked-in via §3 of B6 plan):

  * Interface is **decoupled from upstream attempt count**: ``apply_p3``
    takes only ``content``, ``errors_structured``, ``questionnaire``.  No
    ``p2_attempts`` / ``retry_count`` / ``previous_stages`` fields.

  * ``P3Result.ok == True`` means **only** "all targeted paragraphs were
    successfully constructed and passed P3-local validation".  It does
    NOT mean the final preflight passed — that is the caller's job to
    verify by re-running ``preflight_report_content`` on
    ``repaired_content`` and writing ``FALLBACK_PREFLIGHT_FAILED`` to
    ``deferred`` if it fails.

  * **Atomic publish**: if ANY targeted paragraph fails, ``P3Result.ok``
    is False and the caller MUST discard ``repaired_content`` entirely.
    Partial-success is forbidden by design.

Data-sufficiency philosophy (修正 2 from B6 review):
  We do NOT use any fixed pct-coverage threshold.  A question is
  "sufficient" if and only if our builder can produce ≥ MIN_ANALYSIS_CHARS
  of distinct, non-repeating, non-templated text from its option fields.
  When that fails, we report ``FALLBACK_INSUFFICIENT_DATA`` and the whole
  job fails — because the source data is genuinely insufficient to make
  a compliant report.

Audit of ``expression_data`` reuse (修正 4 from B6 review, recorded as
implementation evidence):
  ``_main_conclusion`` / ``_interpretation`` / ``_closing_sentence`` /
  ``_pad_text`` were audited at B6 implementation time.  ALL of them
  inject question_type-dependent medical-inference language (efficacy /
  adverse_event / behavior / information / channel / economy / convenience
  branches).  Examples found in the live code:

    - efficacy:  "疗效感知总体稳定" / "长期治疗信心"
    - adverse_event:  "可耐受、可坚持" / "安全性预期" / "主要风险"
    - behavior:  "执行偏差" / "提醒机制" / "管理风险"
    - information:  "复杂用药疑问" / "风险识别" / "支持深度不足"

  These violate the P3 contract (no medical claims, no efficacy
  conclusions, no topic inference).  Decision: **expression_data is NOT
  reused**.  P3 ships its own deterministic builder using only
  ``facts_helpers`` SSOT + a tightly-scoped opening template.
"""
from __future__ import annotations

import copy
import hashlib
import re
from dataclasses import dataclass, field, asdict
from typing import Any

try:
    from .expression_data import MIN_ANALYSIS_CHARS, MAX_ANALYSIS_CHARS, count_cleaned_chars
    from .facts_helpers import (
        sorted_options,
        build_neutral_option_facts,
        build_rank_facts,
        build_aggregate_facts,
        safe_pct,
    )
    from .error_codes import RepairFailureCode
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
        safe_pct,
    )
    from error_codes import RepairFailureCode  # type: ignore[import]


# ──────────────────────────── Constants ────────────────────────────


# Target band: builder aims here; final length must be in hard bounds.
P3_TARGET_BAND: tuple[int, int] = (300, 350)
P3_HARD_BOUNDS: tuple[int, int] = (MIN_ANALYSIS_CHARS, MAX_ANALYSIS_CHARS)  # (250, 400)


# Content-level error codes that P3 attempts to repair via full-paragraph
# rewrite.  Includes LETTER_OPTION and FORBIDDEN_SUGGESTION_LANGUAGE — P0
# is the format-deletion specialist, but if P0 couldn't fix them, P3 falls
# back to a clean deterministic rewrite (NOT another deletion pass).
CONTENT_TARGET_CODES: frozenset[str] = frozenset({
    "TOO_SHORT",
    "TOO_LONG",
    "LETTER_OPTION",
    "FORBIDDEN_SUGGESTION_LANGUAGE",
    "MISSING_JUDGMENT_MARKER",
    "MISSING_CLOSING_MARKER",
    "MISSING_NUMERIC_PERCENT",
    "PROSE_QUALITY",
})

# Errors that are NOT paragraph-localizable.  P3 cannot help — deferred.
STRUCTURAL_CODES: frozenset[str] = frozenset({
    "PARAGRAPH_COUNT",
    "SUBTOPIC_MISMATCH",
    "SECTION_MISSING",
    "MISSING_METADATA",
    "THEME_NOT_FOUND",
    "DIMENSION_GROUPING_FAILED",
    "KEY_ISSUE_REF_NOT_ASSIGNED",
    "RECOMMENDATION_NO_CARRIER",
    "KEY_ISSUE_QUALITY",
    "OVERALL_ANALYSIS_QUALITY",
    "MARKDOWN_FORMAT",
    # B6.6 precise sub-codes — P4's surface, not P3's
    "KEY_ISSUE_TOO_LONG",
    "RECOMMENDATION_TOO_LONG",
})

# Forbidden patterns scanned against final P3 output.  Belt-and-suspenders:
# the builder by construction never produces these, but the scan catches
# any future regression introduced by template tweaks.
_FORBIDDEN_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?:^|[^0-9])([A-DＡ-Ｄ])[\.、][^0-9]"),  # A. / B. / etc. as option labels
    re.compile(r"选项[A-DＡ-Ｄ]|[A-DＡ-Ｄ]选项"),
    re.compile(r"仅[有]?(?=[\d\u4e00-\u9fff])"),         # 「仅 / 仅有」 + 数字或汉字
    re.compile(r"建议|应当|应该|须|需注意|应注意"),       # 医学因果 / 行为指令
    re.compile(r"显著改善|有效控制|疗效|起效|稳定性"),   # 疗效结论
    re.compile(r"竟然|令人意外|出人意料"),                # 主观惊讶副词
)

# pid format guard: "{section_number}#{subtopic_idx}#{paragraph_idx}"
_PID_RE = re.compile(r"^[\d.]+#\d+#\d+$")


# ──────────────────────────── Data classes ────────────────────────────


@dataclass
class BuildAudit:
    """Audit trail of which facts the builder consumed."""
    used_facts: list[str] = field(default_factory=list)
    length: int = 0


@dataclass
class FallbackRecord:
    """One paragraph's P3 deterministic-rewrite audit entry."""
    section_number: str = ""
    question_ref: str = ""
    subtitle: str = ""
    paragraph_id: str | None = None
    operator: str = "deterministic_fallback"
    triggered_by: list[str] = field(default_factory=list)
    before_sha256: str = ""
    after_sha256: str = ""
    chars_before: int = 0
    chars_after: int = 0
    used_facts: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DeferredItem:
    """An error P3 could not fix — destined for ``repair.deferred[]``.

    Mirrors ``repair_policy.DeferredItem`` shape so the caller can merge
    P3 hard_failures into ``repair_result.deferred`` without translation.
    """
    code: str
    section_number: str | None = None
    question_ref: str | None = None
    subtitle: str | None = None
    paragraph_id: str | None = None
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class P3Result:
    """Atomic result envelope for ``apply_p3``.

    Semantics (locked by B6 §1, 修正 4):
      - ``ok == True`` ⇔ all targeted paragraphs were successfully
        constructed AND passed P3-local validation
        (long enough + forbidden-token scan clean) AND hard_failures
        is empty.
      - ``ok == True`` does NOT imply the final preflight passes —
        the caller MUST re-run preflight on ``repaired_content`` and
        record ``FALLBACK_PREFLIGHT_FAILED`` if it fails.
      - ``ok == False`` ⇒ caller MUST discard ``repaired_content`` and
        ``fixes`` entirely, write ``hard_failures`` into
        ``repair.deferred``, and fail the whole job.
    """
    repaired_content: dict
    fixes: list[FallbackRecord]
    hard_failures: list[DeferredItem]
    ok: bool


# ──────────────────────────── Helpers ────────────────────────────


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _is_valid_pid_format(pid: str) -> bool:
    return bool(_PID_RE.match(pid or ""))


def _build_question_index(questionnaire: dict | None) -> dict[str, dict]:
    """{ "q01": {...}, "q02": {...} } from questionnaire.questions[]."""
    out: dict[str, dict] = {}
    if isinstance(questionnaire, dict):
        for q in questionnaire.get("questions", []) or []:
            num = q.get("number")
            if isinstance(num, int):
                out[f"q{num:02d}"] = q
    return out


def _resolve_paragraph(content: dict, pid: str) -> tuple[list, int] | None:
    """Locate paragraphs list and the index for pid.  Returns None if not found."""
    try:
        sn, st_idx_s, p_idx_s = pid.split("#")
        st_idx = int(st_idx_s)
        p_idx = int(p_idx_s)
    except (ValueError, AttributeError):
        return None

    for section in content.get("result_analysis", []) or []:
        if section.get("section_number") != sn:
            continue
        subtopics = section.get("subtopics", []) or []
        if not (0 <= st_idx < len(subtopics)):
            return None
        paragraphs = subtopics[st_idx].get("paragraphs", []) or []
        if not (0 <= p_idx < len(paragraphs)):
            return None
        return paragraphs, p_idx
    return None


def _get_paragraph(content: dict, pid: str) -> str | None:
    located = _resolve_paragraph(content, pid)
    if located is None:
        return None
    paragraphs, p_idx = located
    return str(paragraphs[p_idx] or "")


def _set_paragraph(content: dict, pid: str, new_text: str) -> None:
    located = _resolve_paragraph(content, pid)
    if located is None:
        raise KeyError(f"paragraph_id not resolvable in content: {pid}")
    paragraphs, p_idx = located
    paragraphs[p_idx] = new_text


# ──────────────────────────── Builder ────────────────────────────


def _clean_stem_for_opening(question: dict) -> str:
    """Extract question stem text, stripped of annotations & punctuation.

    Steps:
      1. Take question["question"]
      2. Remove leading numbering ``1.`` / ``Q1.`` / ``（1）`` etc.
      3. Remove ``（单选）`` / ``（多选）`` (also half-width)
      4. Trim trailing ``？`` / ``?`` / ``。`` / ``：`` / ``:``
      5. No topic-inference, no business templates.
    """
    text = str(question.get("question") or "").strip()
    if not text:
        return ""
    text = re.sub(r"^[Qq]?\d+[\.、)]\s*", "", text)
    text = re.sub(r"^[（(]\s*\d+\s*[)）]\s*", "", text)
    text = re.sub(r"[（(]\s*(?:单选|多选)\s*[)）]", "", text)
    text = text.rstrip("？?。：:")
    return text.strip()


def _build_opening(question: dict) -> str:
    """Fixed-template opening sentence using only stem-derived text.

    Example: "您对药物的了解程度（单选）？" →
             "本题反馈显示，受访者对您对药物的了解程度的反馈分布如下。"

    No topic inference.  The opening only references the cleaned stem
    text plus the fixed connector "本题反馈显示".
    """
    stem = _clean_stem_for_opening(question)
    if not stem:
        return "本题反馈显示，受访者的反馈分布如下。"
    return f"本题反馈显示，受访者关于{stem}的反馈分布如下。"


def _collect_independent_facts(question: dict) -> list[str]:
    """Collect ALL independent facts from a question, each appearing at most once.

    Returns facts in priority order (consumers may take a prefix to fit
    the target length, but they must NOT duplicate any of these):

      Priority 1 — distribution facts (one per valid option):
        - "{text}占比{pct}"

      Priority 2 — rank facts (at most 2, complies with B4 tie/min-size):
        - "最高占比为{text}（{pct}）"  (strict top, ≥2 valid options)
        - "最低占比为{text}（{pct}）"  (strict bottom, ≥3 valid options)

      Priority 3 — count facts (one per valid option, only when count > 0):
        - "{count}人选择{text}"

      Priority 4 — aggregate fact (single-choice only, top-2 sum > 50%):
        - "选择{A}和{B}的患者合计占比{X}%"

    No fact is repeated.  No padding phrase.  No medical claim.
    """
    if not isinstance(question, dict):
        return []
    options = sorted_options(question)
    if not options:
        return []

    seen: set[str] = set()
    out: list[str] = []

    def _push(facts: list[str]) -> None:
        for f in facts:
            if f and f not in seen:
                seen.add(f)
                out.append(f)

    # Priority 1: distribution facts (text + pct only, no count yet)
    for opt in options:
        # build_neutral_option_facts produces [text+pct, count+text] when
        # both valid.  We extract only the text+pct part here to keep
        # priority 1 vs priority 3 separated.
        neutral = build_neutral_option_facts(opt)
        if neutral:
            _push([neutral[0]])  # the "{text}占比{pct}" fact

    # Priority 2: rank facts (tie + min-size protected)
    _push(build_rank_facts(options))

    # Priority 3: count facts
    for opt in options:
        neutral = build_neutral_option_facts(opt)
        if len(neutral) >= 2:
            _push([neutral[1]])  # the "{count}人选择{text}" fact

    # Priority 4: single-choice aggregate
    _push(build_aggregate_facts(question, options))

    return out


def _assemble_paragraph(opening: str, facts: list[str]) -> str:
    """Concatenate opening + facts as Chinese sentences ending in 。."""
    parts: list[str] = []
    for s in [opening, *facts]:
        s = (s or "").strip()
        if not s:
            continue
        if not s.endswith(("。", "！", "？")):
            s = s + "。"
        parts.append(s)
    return "".join(parts)


def _build_paragraph_p3(question: dict) -> tuple[str, BuildAudit] | None:
    """Construct a P3-compliant paragraph from question option data.

    Returns ``None`` when the data is insufficient to produce a paragraph
    that:
      - Has length in P3_HARD_BOUNDS ``[250, 400]``
      - Does not repeat any fact
      - Does not use any padding / topic-inference template

    Length scheduling (修正 2 / 修正 3):
      1. Try opening + all facts.  If ≤ 400 and ≥ 250 → done.
      2. If > 400 → drop facts from the tail (lowest priority first)
         until ≤ 400; check ≥ 250.  If can't satisfy both → None.
      3. If still < 250 with all facts included → None (truly insufficient).
         **NEVER pad with template phrases.**
    """
    opening = _build_opening(question)
    facts = _collect_independent_facts(question)
    if not facts:
        return None

    # Step 1: try full assembly
    para = _assemble_paragraph(opening, facts)
    n = count_cleaned_chars(para)

    # Step 3: too short → genuinely insufficient
    if n < P3_HARD_BOUNDS[0]:
        return None

    # Step 2: too long → trim tail
    used_facts = list(facts)
    while n > P3_HARD_BOUNDS[1] and len(used_facts) > 1:
        used_facts.pop()  # drop lowest-priority fact
        para = _assemble_paragraph(opening, used_facts)
        n = count_cleaned_chars(para)

    # Final check: still must be in bounds
    if n < P3_HARD_BOUNDS[0] or n > P3_HARD_BOUNDS[1]:
        return None

    # Optionally trim further to hit target band [300, 350]; but only if
    # doing so doesn't drop below 250.  We pop one at a time, never going
    # below 300 if avoidable.
    while n > P3_TARGET_BAND[1] and len(used_facts) > 1:
        trial_facts = used_facts[:-1]
        trial = _assemble_paragraph(opening, trial_facts)
        trial_n = count_cleaned_chars(trial)
        if trial_n < P3_TARGET_BAND[0]:
            break  # would drop below target — keep current
        used_facts = trial_facts
        para = trial
        n = trial_n

    return para, BuildAudit(used_facts=used_facts, length=n)


def _validate_p3_output(text: str) -> bool:
    """P3-local validation: length in hard bounds + no forbidden tokens."""
    n = count_cleaned_chars(text)
    if n < P3_HARD_BOUNDS[0] or n > P3_HARD_BOUNDS[1]:
        return False
    for pat in _FORBIDDEN_PATTERNS:
        if pat.search(text):
            return False
    return True


# ──────────────────────────── Orchestrator ────────────────────────────


def apply_p3(
    content: dict,
    errors_structured: list[dict],
    questionnaire: dict | None,
) -> P3Result:
    """Run P3 deterministic fallback rewriter.

    Interface is deliberately decoupled from upstream attempt count.

    Args:
        content: current report content (post-P0/P1/P2 — but P3 does not
            care which stages preceded it).  Deep-copied; never mutated.
        errors_structured: the LATEST preflight's errors.  P3 only uses
            ``code`` and ``paragraph_id`` to decide what to rewrite.
        questionnaire: original questionnaire data; the only source of
            facts allowed in P3 output.

    Returns:
        P3Result with:
          - ok=True iff every targeted paragraph was constructed
            successfully and validated locally; caller must still run
            final preflight on ``repaired_content``.
          - ok=False with at least one hard_failure entry; caller MUST
            discard ``repaired_content`` and ``fixes``.
    """
    working = copy.deepcopy(content)
    hard_failures: list[DeferredItem] = []

    # ── Step 1: error triage + same-paragraph aggregation ──
    targets_by_pid: dict[str, list[str]] = {}
    pid_meta: dict[str, dict[str, str]] = {}

    for err in errors_structured or []:
        pid = err.get("paragraph_id") or ""
        code = err.get("code", "")
        meta = {
            "question_ref": err.get("question_ref", "") or "",
            "subtitle": err.get("subtitle", "") or "",
            "section_number": err.get("section_number", "") or "",
        }

        if not pid or not _is_valid_pid_format(pid):
            hard_failures.append(DeferredItem(
                code=RepairFailureCode.FALLBACK_NOT_TARGETABLE,
                paragraph_id=pid or None,
                **meta,  # type: ignore[arg-type]
                reason=f"paragraph_id missing or malformed: {pid!r}",
            ))
            continue

        if code in STRUCTURAL_CODES:
            hard_failures.append(DeferredItem(
                code=RepairFailureCode.FALLBACK_STRUCTURAL_ERROR,
                paragraph_id=pid,
                **meta,  # type: ignore[arg-type]
                reason=f"structural error code not handled by P3: {code}",
            ))
            continue

        if code not in CONTENT_TARGET_CODES:
            # Unknown / unsupported code — safest is to defer, not rewrite.
            hard_failures.append(DeferredItem(
                code=RepairFailureCode.FALLBACK_STRUCTURAL_ERROR,
                paragraph_id=pid,
                **meta,  # type: ignore[arg-type]
                reason=f"unsupported error code for P3: {code}",
            ))
            continue

        targets_by_pid.setdefault(pid, []).append(code)
        if pid not in pid_meta:
            pid_meta[pid] = meta

    # ── Step 2: build for each target paragraph ──
    q_index = _build_question_index(questionnaire)
    pending_writes: list[tuple[str, str, FallbackRecord]] = []

    for pid, triggered_codes in targets_by_pid.items():
        meta = pid_meta[pid]
        qref = meta["question_ref"]
        question = q_index.get(qref)

        if question is None:
            hard_failures.append(DeferredItem(
                code=RepairFailureCode.FALLBACK_QUESTION_NOT_FOUND,
                paragraph_id=pid,
                **meta,  # type: ignore[arg-type]
                reason=f"question_ref {qref!r} not in questionnaire",
            ))
            continue

        # Verify the paragraph actually exists at this pid in working content
        para_before = _get_paragraph(working, pid)
        if para_before is None:
            hard_failures.append(DeferredItem(
                code=RepairFailureCode.FALLBACK_NOT_TARGETABLE,
                paragraph_id=pid,
                **meta,  # type: ignore[arg-type]
                reason="paragraph_id does not resolve in current content",
            ))
            continue

        # Build (data sufficiency is decided by the builder itself, 修正 2)
        build_result = _build_paragraph_p3(question)
        if build_result is None:
            hard_failures.append(DeferredItem(
                code=RepairFailureCode.FALLBACK_INSUFFICIENT_DATA,
                paragraph_id=pid,
                **meta,  # type: ignore[arg-type]
                reason="builder cannot produce a compliant paragraph "
                       "from question option data alone",
            ))
            continue

        new_para, audit = build_result
        if not _validate_p3_output(new_para):
            hard_failures.append(DeferredItem(
                code=RepairFailureCode.FALLBACK_VALIDATION_FAILED,
                paragraph_id=pid,
                **meta,  # type: ignore[arg-type]
                reason="P3 output failed length or forbidden-token scan",
            ))
            continue

        record = FallbackRecord(
            section_number=meta["section_number"],
            question_ref=qref,
            subtitle=meta["subtitle"],
            paragraph_id=pid,
            operator="deterministic_fallback",
            triggered_by=list(triggered_codes),
            before_sha256=_sha256(para_before),
            after_sha256=_sha256(new_para),
            chars_before=count_cleaned_chars(para_before),
            chars_after=audit.length,
            used_facts=list(audit.used_facts),
        )
        pending_writes.append((pid, new_para, record))

    # ── Step 3: atomic publish gate ──
    if hard_failures:
        # Any failure → discard everything.  Return the ORIGINAL content
        # reference (not the deep-copy); callers must ignore it anyway.
        return P3Result(
            repaired_content=content,
            fixes=[],
            hard_failures=hard_failures,
            ok=False,
        )

    # Drop no-op writes (before == after).  This is what makes apply_p3
    # idempotent on already-repaired content: second call with the same
    # stale errors produces identical text → before_sha256 == after_sha256
    # → no fix recorded → ok=True with empty fixes list.
    effective_writes = [
        (pid, new_para, record)
        for pid, new_para, record in pending_writes
        if record.before_sha256 != record.after_sha256
    ]

    # Apply effective writes to working content
    for pid, new_para, _record in effective_writes:
        _set_paragraph(working, pid, new_para)

    return P3Result(
        repaired_content=working,
        fixes=[record for _, _, record in effective_writes],
        hard_failures=[],
        ok=True,
    )


__all__ = [
    "P3Result",
    "FallbackRecord",
    "DeferredItem",
    "BuildAudit",
    "apply_p3",
    "CONTENT_TARGET_CODES",
    "STRUCTURAL_CODES",
    "P3_TARGET_BAND",
    "P3_HARD_BOUNDS",
]
