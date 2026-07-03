"""Internal-ref guard tests for the fix-jlk-runtime v2 validator.

These tests are ported directly from the external Fix-JLK Skill
(``scripts/_internal_ref_guard.py`` + ``tests/test_internal_ref_guard.py``)
into the Runtime so the same rules can be enforced both inside the
monorepo pipeline and inside a standalone exported Skill.

The guard forbids two patterns from the rendered body text:

* ``q\\d+`` — internal question identifiers (``q01`` / ``Q07`` / ...).
  Front matter (the ``key_issue_question_refs`` field) is exempt
  because it never reaches the Word document.
* ``第N段`` — section-orchestration language that leaks the pipeline
  structure into the report body.

This module targets the Runtime's ``validation`` submodule which is
dependency-free (no FastAPI / Prisma / external paths).
"""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

PKG_ROOT = Path(__file__).resolve().parents[1]
SRC = PKG_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from fix_jlk_runtime.validation import (  # noqa: E402
    INTERNAL_REF_PATTERN,
    INTERNAL_SECTION_REF_PATTERN,
    InternalRefIssue,
    assert_clean_body_text,
    find_internal_ref_violations,
)


class TestInternalRefPattern(unittest.TestCase):
    """Pattern must hit Chinese-adjacent refs; must not over-fire on clean text."""

    def test_chinese_adjacent_q07_hits(self):
        # The exact wording that previously leaked through.
        text = "与q07反馈形成相互印证"
        self.assertTrue(INTERNAL_REF_PATTERN.search(text))

    def test_chinese_adjacent_q14_hits(self):
        text = "q14的改进方向反馈"
        self.assertTrue(INTERNAL_REF_PATTERN.search(text))

    def test_uppercase_q03_hits(self):
        text = "Q03统计结果"
        self.assertIsNotNone(INTERNAL_REF_PATTERN.search(text))

    def test_clean_text_does_not_hit(self):
        text = "本次统计显示，46.99%的患者在服药后症状改善。"
        self.assertIsNone(INTERNAL_REF_PATTERN.search(text))

    def test_letter_options_dont_hit(self):
        # "A. 全文" must NOT trigger — different forbidden pattern.
        text = "A. 体检时偶然发现"
        self.assertIsNone(INTERNAL_REF_PATTERN.search(text))

    def test_empty_and_whitespace(self):
        self.assertIsNone(INTERNAL_REF_PATTERN.search(""))
        self.assertIsNone(INTERNAL_REF_PATTERN.search("   "))


class TestSectionOrchestrationPattern(unittest.TestCase):
    """`第N段` / `第 N 段对应qXX` must be caught."""

    def test_section_marker_hits(self):
        text = "第1段对应q02治疗范围认知"
        self.assertTrue(INTERNAL_SECTION_REF_PATTERN.search(text))

    def test_ordinal_one_month_does_not_hit(self):
        # "第一个月" is a reader-facing ordinal, not internal section.
        text = "患者在第一个月内复诊"
        self.assertIsNone(INTERNAL_SECTION_REF_PATTERN.search(text))


class TestFindInternalRefViolations(unittest.TestCase):
    def test_multiple_violations_in_one_text(self):
        text = "第1段对应q02范围；与q07反馈相互印证；第2段对应q05。"
        issues = find_internal_ref_violations(text)
        # Expect at least: 3 internal_refs (q02, q07, q05) + 2 section
        # orchestrations (第1段, 第2段). Order not asserted.
        rules = [i.rule for i in issues]
        self.assertGreaterEqual(rules.count("internal_ref"), 3)
        self.assertGreaterEqual(rules.count("section_orchestration"), 2)

    def test_clean_text_returns_empty(self):
        text = "本次反馈显示，46.99%的患者认为改善挺明显。"
        self.assertEqual(find_internal_ref_violations(text), [])

    def test_assert_clean_raises_with_location(self):
        with self.assertRaises(ValueError) as ctx:
            assert_clean_body_text(
                "与q07反馈形成相互印证",
                location="4.2 / q07 / 服药频次便捷度分析",
            )
        msg = str(ctx.exception)
        self.assertIn("4.2 / q07 / 服药频次便捷度分析", msg)
        self.assertIn("q07", msg)

    def test_assert_clean_passes_on_clean_text(self):
        # Should not raise.
        assert_clean_body_text(
            "本次统计显示，46.99%的患者认为改善挺明显。",
            location="4.2 / q05 / 复查项目认知分析",
        )

    def test_issues_carry_rule_and_snippet(self):
        issues = find_internal_ref_violations("与q07反馈形成相互印证")
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0].rule, "internal_ref")
        self.assertIsInstance(issues[0].snippet, str)
        self.assertGreater(len(issues[0].snippet), 0)
        self.assertIsInstance(issues[0].description, str)

    def test_internal_ref_issue_is_frozen(self):
        issue = InternalRefIssue(
            rule="internal_ref",
            snippet="q07",
            description="desc",
        )
        with self.assertRaises(Exception):
            issue.rule = "section_orchestration"  # type: ignore[misc]


class TestPatternStabilityContract(unittest.TestCase):
    """Pin the patterns to their committed regex strings so downstream
    consumers (e.g. tests in other modules) can rely on them."""

    def test_internal_ref_pattern_source(self):
        # The pattern source is "q\d+" (case-insensitive). The actual
        # ``flags`` attribute is the integer combination of IGNORECASE
        # and any implicit flags (e.g. UNICODE). We assert the pattern
        # source is stable and IGNORECASE is set in the combination.
        self.assertEqual(INTERNAL_REF_PATTERN.pattern, r"q\d+")
        self.assertTrue(INTERNAL_REF_PATTERN.flags & re.IGNORECASE)

    def test_section_orchestration_pattern_source(self):
        self.assertEqual(INTERNAL_SECTION_REF_PATTERN.pattern, r"第\s*\d+\s*段")


if __name__ == "__main__":
    unittest.main()
