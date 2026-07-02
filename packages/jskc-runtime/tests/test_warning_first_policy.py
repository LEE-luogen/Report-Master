"""Test the canonical report quality policy SSOT.

These tests assert that ``QUALITY_RANGES`` contains the exact suggestion
ranges defined in the warning-first delivery plan. The policy module must
be the single source of truth — no other module may duplicate these ranges.

Also includes E2E proof that quality warnings do not block envelope build
or DOCX rendering.
"""

import copy
import json
import tempfile
from pathlib import Path

import pytest

from jskc_runtime import build_envelope, render_validated
from jskc_runtime.questionnaire import parse_sheet
from jskc_runtime.theme_library import find_theme, load_library
from jskc_runtime.quality_policy import (
    CONTENT_COUNT_REVIEW,
    CONTENT_LENGTH_REVIEW,
    CATEGORY_LABEL_REVIEW,
    QUANTIFICATION_REVIEW,
    WORDING_REVIEW,
    QUALITY_RANGES,
)

FIX = Path(__file__).resolve().parent / "fixtures"
LIB = load_library()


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


# ---------------------------------------------------------------------------
# E2E: quality warnings → review_required → still renders DOCX
# ---------------------------------------------------------------------------

def _make_thin_content(base_content: dict) -> dict:
    """Return a structurally valid but quality-short copy of the content."""
    c = copy.deepcopy(base_content)
    meta = c["meta"]
    region = meta.get("region", "江苏")
    vc = meta.get("valid_count", 100)
    # Must mention region and valid_count (structural requirement), but keep short
    c["overview"] = f"本报告基于{region}地区{vc}名患者。"
    c["background"] = ["简短背景介绍。" for _ in c["background"]]
    c["objectives"] = ["目标" for _ in c["objectives"]]
    for ref in c["question_analysis"]:
        qa = c["question_analysis"][ref]
        qa["intro"] = "简介。"
        # Keep category_labels count matching original (matches binding)
        qa["insights"] = ["分析内容。" for _ in qa["insights"]]
    c["summary"]["overall"] = "总体评价。"
    # Keep summary item counts matching original (at least 1 each)
    return c


def test_warning_content_builds_envelope():
    """Structurally valid but quality-short content → envelope built, review_required."""
    content = json.loads((FIX / "master-content.json").read_text(encoding="utf-8"))
    quest = parse_sheet(FIX / "master-questionnaire.xlsx")
    theme = find_theme(LIB, content["meta"]["theme"])

    thin = _make_thin_content(content)
    envelope = build_envelope(
        questionnaire=quest,
        report_content=thin,
        theme_name=content["meta"]["theme"],
    )

    quality = envelope["quality"]
    assert quality["status"] == "review_required", f"expected review_required, got {quality['status']}"
    assert len(quality["warnings"]) > 0, "should have at least one warning"

    # Every warning must have required fields
    for w in quality["warnings"]:
        assert "code" in w, f"warning missing code: {w}"
        assert w.get("severity") == "review_required", f"bad severity: {w}"
        assert "location" in w, f"warning missing location: {w}"
        assert "actual" in w
        assert "expected" in w
        assert "fix" in w
        assert "message" in w


def test_overview_region_wording_mismatch_warns_but_does_not_block():
    """A correct colloquial region reference is editable wording, not a blocker."""
    content = json.loads((FIX / "adherence-content.json").read_text(encoding="utf-8"))
    quest = parse_sheet(FIX / "adherence-questionnaire.xlsx")
    content["meta"]["region"] = "重庆市"
    content["overview"] = content["overview"].replace("江苏省南京市1200名", "重庆地区1200名")

    envelope = build_envelope(
        questionnaire=quest,
        report_content=content,
        theme_name=content["meta"]["theme"],
    )

    assert envelope["quality"]["status"] == "review_required"
    assert any(
        warning["code"] == WORDING_REVIEW
        and warning["location"] == "overview.region"
        for warning in envelope["quality"]["warnings"]
    )


def test_duplicate_category_labels_warn_but_do_not_block():
    """Duplicate labels are editable quality issues, not render blockers."""
    content = json.loads((FIX / "master-content.json").read_text(encoding="utf-8"))
    quest = parse_sheet(FIX / "master-questionnaire.xlsx")
    first_ref = next(iter(content["question_analysis"]))
    labels = content["question_analysis"][first_ref]["category_labels"]
    labels[1] = labels[0]

    envelope = build_envelope(
        questionnaire=quest,
        report_content=content,
        theme_name=content["meta"]["theme"],
    )

    assert envelope["quality"]["status"] == "review_required"
    assert any(
        warning["code"] == CATEGORY_LABEL_REVIEW
        and "必须唯一" in warning["expected"]
        for warning in envelope["quality"]["warnings"]
    )


def test_warning_content_renders_docx():
    """Quality-short content → envelope builds → render_validated produces valid DOCX."""
    content = json.loads((FIX / "master-content.json").read_text(encoding="utf-8"))
    quest = parse_sheet(FIX / "master-questionnaire.xlsx")

    thin = _make_thin_content(content)
    envelope = build_envelope(
        questionnaire=quest,
        report_content=thin,
        theme_name=content["meta"]["theme"],
    )
    assert envelope["quality"]["status"] == "review_required"

    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "warning-test.docx"
        validation = render_validated(envelope=envelope, output_path=out)

        assert validation["passed"], f"render validation failed: {validation.get('errors', [])}"
        assert out.exists(), "DOCX file should exist after render_validated"

        # Parse DOCX and verify 4 chapters exist
        from zipfile import ZipFile
        with ZipFile(out) as z:
            assert "word/document.xml" in z.namelist()
            doc_xml = z.read("word/document.xml").decode("utf-8")
            assert "报告概述" in doc_xml
            assert "调研基本信息" in doc_xml
            assert "样本统计与关键分析" in doc_xml
            assert "总结" in doc_xml


def test_blocker_content_still_rejected():
    """Structural errors (missing question) must still block envelope build."""
    from jskc_runtime.errors import ContentPreflightError
    content = json.loads((FIX / "master-content.json").read_text(encoding="utf-8"))
    quest = parse_sheet(FIX / "master-questionnaire.xlsx")

    # Remove a required question → binding failure
    del content["question_analysis"]["q01"]
    with pytest.raises(ContentPreflightError):
        build_envelope(
            questionnaire=quest,
            report_content=content,
            theme_name=content["meta"]["theme"],
        )


def test_ai_numeric_pollution_becomes_review_required():
    """Fake percentage in AI insights is dropped; envelope builds with review_required."""
    from jskc_runtime.quality_policy import AI_NUMERIC_POLLUTION

    content = json.loads((FIX / "master-content.json").read_text(encoding="utf-8"))
    quest = parse_sheet(FIX / "master-questionnaire.xlsx")

    ref = list(content["question_analysis"].keys())[0]
    polluted = "根据调查，88.88%的患者表示满意。"
    content["question_analysis"][ref]["insights"][0] = polluted

    envelope = build_envelope(
        questionnaire=quest,
        report_content=content,
        theme_name=content["meta"]["theme"],
    )
    assert envelope["quality"]["status"] == "review_required"
    warnings = envelope["quality"]["warnings"]
    assert any(w.get("code") == AI_NUMERIC_POLLUTION for w in warnings)
    # Polluted paragraph must have been removed from the rendered payload.
    all_insights = " ".join(
        ins
        for dim in envelope["content"]["dimensions"]
        for q in dim["questions"]
        for ins in q.get("insights", [])
    )
    assert polluted not in all_insights
    # Authoritative facts are still present.
    assert any(
        q.get("facts")
        for dim in envelope["content"]["dimensions"]
        for q in dim["questions"]
    )
