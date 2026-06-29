"""Stable error code constants and structured ErrorItem for preflight/repair.

These codes form the *public contract* for the Repair Policy.
Do NOT rename existing codes — downstream tooling (web/worker, repair_policy)
matches on the exact string. Add new codes; never repurpose old ones.

Each code is a stable identifier; the dynamic facts (actual chars, deficit,
expected band, paragraph id, etc.) live in the structured fields of ErrorItem.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any


# ──────────────────────────── Stable error codes ────────────────────────────


class ErrorCode:
    """Stable preflight / repair error codes.

    Keep these strings frozen — repair_policy.py and the web worker match on
    exact string equality. Never embed dynamic values in the code itself
    (e.g. SHORT_BY_8 is forbidden; use TOO_SHORT + deficit=8 instead).
    """

    # 4.x analysis paragraph quality
    TOO_SHORT = "TOO_SHORT"
    TOO_LONG = "TOO_LONG"
    LETTER_OPTION = "LETTER_OPTION"
    FORBIDDEN_SUGGESTION_LANGUAGE = "FORBIDDEN_SUGGESTION_LANGUAGE"
    MISSING_JUDGMENT_MARKER = "MISSING_JUDGMENT_MARKER"
    MISSING_CLOSING_MARKER = "MISSING_CLOSING_MARKER"
    MISSING_NUMERIC_PERCENT = "MISSING_NUMERIC_PERCENT"
    PROSE_QUALITY = "PROSE_QUALITY"

    # Structural
    PARAGRAPH_COUNT = "PARAGRAPH_COUNT"
    SUBTOPIC_MISMATCH = "SUBTOPIC_MISMATCH"
    SECTION_MISSING = "SECTION_MISSING"

    # Whole-document level (kept for completeness; preflight may emit these)
    MISSING_METADATA = "MISSING_METADATA"
    THEME_NOT_FOUND = "THEME_NOT_FOUND"
    DIMENSION_GROUPING_FAILED = "DIMENSION_GROUPING_FAILED"
    KEY_ISSUE_REF_NOT_ASSIGNED = "KEY_ISSUE_REF_NOT_ASSIGNED"
    RECOMMENDATION_NO_CARRIER = "RECOMMENDATION_NO_CARRIER"
    KEY_ISSUE_QUALITY = "KEY_ISSUE_QUALITY"
    OVERALL_ANALYSIS_QUALITY = "OVERALL_ANALYSIS_QUALITY"
    MARKDOWN_FORMAT = "MARKDOWN_FORMAT"

    # 5.x precise sub-codes (B6.6) — split from the coarse KEY_ISSUE_QUALITY /
    # RECOMMENDATION_NO_CARRIER so the repair pipeline can route only
    # length violations to P4 deterministic compression.
    KEY_ISSUE_TOO_LONG = "KEY_ISSUE_TOO_LONG"
    RECOMMENDATION_TOO_LONG = "RECOMMENDATION_TOO_LONG"

    # Used when the validator cannot map a failure to a specific code yet
    # (transitional — every UNCATEGORIZED occurrence should eventually be
    # replaced with a stable code).
    UNCATEGORIZED = "UNCATEGORIZED"


# Severity levels for error codes
class ErrorSeverity:
    """Severity levels for quality checks.
    
    BLOCKER: Cannot generate file at all (technical failure)
    REVIEW_REQUIRED: File generated but needs human review
    INFO: Optimization suggestion, doesn't affect status
    """
    BLOCKER = "blocker"
    REVIEW_REQUIRED = "review_required"
    INFO = "info"


# Mapping from error code to severity level
# This is the single source of truth for severity classification
ERROR_SEVERITY_MAP: dict[str, str] = {
    # BLOCKER: Technical failures that prevent file generation
    ErrorCode.MISSING_METADATA: ErrorSeverity.BLOCKER,
    ErrorCode.THEME_NOT_FOUND: ErrorSeverity.BLOCKER,
    ErrorCode.DIMENSION_GROUPING_FAILED: ErrorSeverity.BLOCKER,
    ErrorCode.KEY_ISSUE_REF_NOT_ASSIGNED: ErrorSeverity.BLOCKER,
    ErrorCode.MARKDOWN_FORMAT: ErrorSeverity.BLOCKER,
    
    # REVIEW_REQUIRED: Content quality issues that should be reviewed by human
    ErrorCode.TOO_SHORT: ErrorSeverity.REVIEW_REQUIRED,
    ErrorCode.TOO_LONG: ErrorSeverity.REVIEW_REQUIRED,
    ErrorCode.LETTER_OPTION: ErrorSeverity.REVIEW_REQUIRED,
    ErrorCode.FORBIDDEN_SUGGESTION_LANGUAGE: ErrorSeverity.REVIEW_REQUIRED,
    ErrorCode.MISSING_JUDGMENT_MARKER: ErrorSeverity.REVIEW_REQUIRED,
    ErrorCode.MISSING_CLOSING_MARKER: ErrorSeverity.REVIEW_REQUIRED,
    ErrorCode.MISSING_NUMERIC_PERCENT: ErrorSeverity.REVIEW_REQUIRED,
    ErrorCode.PROSE_QUALITY: ErrorSeverity.REVIEW_REQUIRED,
    ErrorCode.PARAGRAPH_COUNT: ErrorSeverity.REVIEW_REQUIRED,
    ErrorCode.SUBTOPIC_MISMATCH: ErrorSeverity.REVIEW_REQUIRED,
    ErrorCode.SECTION_MISSING: ErrorSeverity.REVIEW_REQUIRED,
    ErrorCode.RECOMMENDATION_NO_CARRIER: ErrorSeverity.REVIEW_REQUIRED,
    ErrorCode.KEY_ISSUE_QUALITY: ErrorSeverity.REVIEW_REQUIRED,
    ErrorCode.OVERALL_ANALYSIS_QUALITY: ErrorSeverity.REVIEW_REQUIRED,
    ErrorCode.KEY_ISSUE_TOO_LONG: ErrorSeverity.REVIEW_REQUIRED,
    ErrorCode.RECOMMENDATION_TOO_LONG: ErrorSeverity.REVIEW_REQUIRED,
    
    # INFO: Minor optimization suggestions
    ErrorCode.UNCATEGORIZED: ErrorSeverity.INFO,
}


def get_error_severity(code: str) -> str:
    """Get severity level for an error code.
    
    Args:
        code: Error code string
        
    Returns:
        Severity level (blocker, review_required, or info)
    """
    return ERROR_SEVERITY_MAP.get(code, ErrorSeverity.INFO)


# ─────────────── Repair-stage failure codes (NOT preflight codes) ───────────────


class RepairFailureCode:
    """Reasons a repair stage (P0/P1/P2/P3) could not fix a paragraph.

    These codes live ONLY in ``repair.deferred[].code`` — never in
    ``structured_content.v1`` data, never in preflight ``errors_structured``.

    Kept as a separate class (not folded into ``ErrorCode``) so consumers can
    distinguish content-validation errors from repair-failure reasons.

    Codes are stable; downstream tooling matches on exact string equality.
    """

    # paragraph_id missing, malformed, or unresolvable within current content
    FALLBACK_NOT_TARGETABLE = "FALLBACK_NOT_TARGETABLE"

    # Structural / non-paragraph errors that P3 deliberately does not handle
    # (includes unknown / unsupported error codes — surfaced safely as
    # structural rather than silently rewriting).
    FALLBACK_STRUCTURAL_ERROR = "FALLBACK_STRUCTURAL_ERROR"

    # paragraph_id resolves but its question_ref is not in the questionnaire
    FALLBACK_QUESTION_NOT_FOUND = "FALLBACK_QUESTION_NOT_FOUND"

    # builder could not produce a ≥ MIN_ANALYSIS_CHARS paragraph without
    # repeating facts, using padding phrases, or inferring topic context
    FALLBACK_INSUFFICIENT_DATA = "FALLBACK_INSUFFICIENT_DATA"

    # builder produced text but it failed P3 local validation (length /
    # forbidden-token scan)
    FALLBACK_VALIDATION_FAILED = "FALLBACK_VALIDATION_FAILED"

    # P3 output passed local validation but failed the caller's
    # post-P3 preflight (caller writes this code, apply_p3 does not)
    FALLBACK_PREFLIGHT_FAILED = "FALLBACK_PREFLIGHT_FAILED"

    # ── P2 (B5) — LLM rewrite stage failures ───────────────────────────────
    # Exactly 5 codes per v3 design.  Internal cause-of-failure detail
    # (timeout vs format vs hallucination) lives in metrics, not in
    # repair.deferred — the API contract surfaces only these aggregate
    # codes to keep the failure-routing space stable.

    # No questionnaire supplied OR no question maps to a target pid.
    # P2 refuses to call the LLM without a fact source.  Paragraph
    # passes through to P3 (which has its own data-sufficiency check).
    FALLBACK_P2_NO_QUESTIONNAIRE = "FALLBACK_P2_NO_QUESTIONNAIRE"

    # pid resolves but its question_ref is absent from the questionnaire.
    # (Distinct from FALLBACK_QUESTION_NOT_FOUND so callers can tell
    # which stage detected the mismatch.)
    FALLBACK_P2_QUESTION_NOT_FOUND = "FALLBACK_P2_QUESTION_NOT_FOUND"

    # Per-invocation budget exhausted: total deadline, total tokens, or
    # max_paragraphs reached.  Remaining target paragraphs receive this
    # code so the caller knows to route them to P3.
    FALLBACK_P2_BUDGET_EXHAUSTED = "FALLBACK_P2_BUDGET_EXHAUSTED"

    # LLM API call failed (timeout / network / rate-limit / auth / etc.)
    # Sub-categorisation (timeout vs other) lives in P2Metrics, not here.
    FALLBACK_P2_LLM_ERROR = "FALLBACK_P2_LLM_ERROR"

    # LLM produced text but it failed P2 local validation: output format
    # (multiline / markdown / preamble), hallucination (digit not in
    # canonical fact pack), or hard-bound length violation.  Sub-cause
    # lives in P2Metrics.
    FALLBACK_P2_VALIDATION_FAILED = "FALLBACK_P2_VALIDATION_FAILED"

    # ── P4 (B6.6) — summary-compression stage failures ────────────────────
    # P4 runs AFTER P3 and only handles 5.x over-length issues.
    # It's atomic: if any target can't be safely compressed, the whole
    # stage is treated as unsuccessful and the original content is
    # preserved (caller surfaces the failure upstream).

    # 5.1 key issue paragraph too long — compression dropped below
    # 250 chars or couldn't find a safe sentence boundary within budget.
    FALLBACK_P4_KEY_ISSUE_TOO_LONG = "FALLBACK_P4_KEY_ISSUE_TOO_LONG"

    # 5.3 recommendations total too long — couldn't compress to ≤ 600
    # chars without dropping an entire item or cutting mid-sentence.
    FALLBACK_P4_RECOMMENDATIONS_TOO_LONG = "FALLBACK_P4_RECOMMENDATIONS_TOO_LONG"


# ──────────────────────────── ErrorItem dataclass ────────────────────────────


@dataclass
class ErrorItem:
    """Structured representation of a single preflight failure.

    Always emits both ``code`` and ``message`` so consumers can branch on the
    stable code while still showing a human-readable summary. Dynamic values
    (actual, deficit, etc.) live in dedicated fields — never inside ``code``.

    section_number / question_ref / subtitle locate the failure inside the
    report; repair_policy uses these to decide which paragraph to repair.
    """

    code: str
    message: str
    section_number: str | None = None
    question_ref: str | None = None
    subtitle: str | None = None
    paragraph_id: str | None = None

    # Char-count facts (only populated for TOO_SHORT / TOO_LONG).
    # ``deficit`` is positive chars-short (TOO_SHORT only).
    # ``excess`` is positive chars-over (TOO_LONG only).
    # Always positive numbers — never negative. Repair Policy reads these
    # directly to decide P1 (data-driven padding) vs P2 (full rewrite);
    # mixing signs invites direction bugs.
    actual: int | None = None
    minimum: int | None = None
    maximum: int | None = None
    target_band: tuple[int, int] | None = None
    deficit: int | None = None  # positive int, chars short of `minimum`
    excess: int | None = None   # positive int, chars over `maximum`

    # Optional free-form extra context (e.g. matched forbidden phrase)
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        # Drop None values to keep the wire payload clean; keep zero/empty-dict
        return {k: v for k, v in d.items() if v is not None and v != {}}


def err_item_to_legacy_string(item: ErrorItem) -> str:
    """Compatibility shim: render a structured error as the legacy string.

    Existing callers (web worker, older tests) read ``errors: list[str]``.
    We keep the legacy strings flowing alongside the new structured list so
    nothing breaks during the B1→B8 rollout.
    """
    return item.message


__all__ = ["ErrorCode", "ErrorItem", "err_item_to_legacy_string"]
