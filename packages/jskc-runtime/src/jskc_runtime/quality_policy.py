"""Canonical report quality policy — single source of truth.

Defines suggestion ranges for report content quality and stable warning codes.
No other module (Schema, prompt, preflight, tests) may duplicate these ranges;
consumers must import from here.

The policy only covers *quality* dimensions: length, count, label quality,
quantification, and wording. It does NOT cover structural rules (Schema
required/type), question binding, meta validation, or numeric consistency —
those are blockers handled elsewhere.
"""

# ---------------------------------------------------------------------------
# Stable warning codes
# ---------------------------------------------------------------------------
CONTENT_LENGTH_REVIEW = "CONTENT_LENGTH_REVIEW"
CONTENT_COUNT_REVIEW = "CONTENT_COUNT_REVIEW"
CATEGORY_LABEL_REVIEW = "CATEGORY_LABEL_REVIEW"
QUANTIFICATION_REVIEW = "QUANTIFICATION_REVIEW"
WORDING_REVIEW = "WORDING_REVIEW"
AI_NUMERIC_POLLUTION = "AI_NUMERIC_POLLUTION"

# ---------------------------------------------------------------------------
# Quality suggestion ranges (lo, hi) — advisory, not blocking
# ---------------------------------------------------------------------------
QUALITY_RANGES: dict[str, tuple[int, int] | int] = {
    # Section-level length ranges (character count)
    "overview": (120, 300),
    "background_para": (100, 320),
    "objective": (20, 140),
    "question_intro": (40, 160),
    "insight": (50, 220),
    "overall": (80, 300),
    "category_label": (2, 12),

    # Section-level count ranges (item / paragraph count)
    "background_count": (2, 2),
    "objectives_count": (3, 5),
    "insights_count": (3, 4),
    "strengths_count": (3, 5),
    "gaps_count": (2, 4),
    "recommendations_count": (3, 5),
    "outlook_count": (3, 4),
    "recommendation_actions_count": (1, 3),

    # Minimum number of insights paragraphs that mention data / quantification
    "insights_with_data_min": 2,
}
