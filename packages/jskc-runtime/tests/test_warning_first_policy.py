"""Test the canonical report quality policy SSOT.

These tests assert that ``QUALITY_RANGES`` contains the exact suggestion
ranges defined in the warning-first delivery plan. The policy module must
be the single source of truth — no other module may duplicate these ranges.
"""

from pathlib import Path

from jskc_runtime.quality_policy import (
    CONTENT_COUNT_REVIEW,
    CONTENT_LENGTH_REVIEW,
    CATEGORY_LABEL_REVIEW,
    QUANTIFICATION_REVIEW,
    WORDING_REVIEW,
    QUALITY_RANGES,
)


def test_warning_codes_are_stable():
    """Warning codes must match the documented stable set."""
    assert CONTENT_LENGTH_REVIEW == "CONTENT_LENGTH_REVIEW"
    assert CONTENT_COUNT_REVIEW == "CONTENT_COUNT_REVIEW"
    assert CATEGORY_LABEL_REVIEW == "CATEGORY_LABEL_REVIEW"
    assert QUANTIFICATION_REVIEW == "QUANTIFICATION_REVIEW"
    assert WORDING_REVIEW == "WORDING_REVIEW"


def test_quality_ranges_overview():
    assert QUALITY_RANGES["overview"] == (120, 300)


def test_quality_ranges_background():
    assert QUALITY_RANGES["background_para"] == (100, 320)
    assert QUALITY_RANGES["background_count"] == (2, 2)


def test_quality_ranges_objectives():
    assert QUALITY_RANGES["objective"] == (20, 140)
    assert QUALITY_RANGES["objectives_count"] == (3, 5)


def test_quality_ranges_question_intro():
    assert QUALITY_RANGES["question_intro"] == (40, 160)


def test_quality_ranges_category_label():
    assert QUALITY_RANGES["category_label"] == (2, 12)


def test_quality_ranges_insights():
    assert QUALITY_RANGES["insight"] == (50, 220)
    assert QUALITY_RANGES["insights_count"] == (3, 4)


def test_quality_ranges_overall():
    assert QUALITY_RANGES["overall"] == (80, 300)


def test_quality_ranges_summary_counts():
    assert QUALITY_RANGES["strengths_count"] == (3, 5)
    assert QUALITY_RANGES["gaps_count"] == (2, 4)
    assert QUALITY_RANGES["recommendations_count"] == (3, 5)
    assert QUALITY_RANGES["outlook_count"] == (3, 4)


def test_quality_ranges_insights_with_data_min():
    assert QUALITY_RANGES["insights_with_data_min"] == 2


def test_quality_ranges_recommendation_actions():
    assert QUALITY_RANGES["recommendation_actions_count"] == (1, 3)


def test_policy_does_not_contain_schema_rules():
    """Policy must not contain Schema required, question binding, or meta rules."""
    for key in QUALITY_RANGES:
        assert "required" not in key.lower()
        assert "binding" not in key.lower()
        assert "meta" not in key.lower()


def test_policy_no_business_hardcode():
    """Policy must be business-agnostic; no specific profile/theme/product names."""
    import jskc_runtime.quality_policy as mod
    src = (Path(mod.__file__).read_text(encoding="utf-8")
           if getattr(mod, "__file__", None) else "")
    for token in ("kangcai", "康彩", "jiangsu", "江苏", "厄贝沙坦", "irbesartan"):
        assert token not in src.lower()
