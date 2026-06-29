"""SSOT contract tests for facts_helpers module.

These tests exercise the public helpers directly so that future consumers
(B6 P3, B5 P2) can rely on them. ``test_pad_policy.py`` covers the
end-to-end P1 path which transitively exercises the same module.
"""
from __future__ import annotations

import math
import unittest

from scripts.facts_helpers import (
    safe_pct,
    safe_count,
    detect_question_type,
    sorted_options,
    build_neutral_option_facts,
    build_rank_facts,
    build_aggregate_facts,
)


class SafePctTest(unittest.TestCase):
    def test_valid_strings(self):
        self.assertEqual(safe_pct("41.00%"), 41.0)
        self.assertEqual(safe_pct("41"), 41.0)
        self.assertEqual(safe_pct("0"), 0.0)
        self.assertEqual(safe_pct("100"), 100.0)

    def test_valid_numbers(self):
        self.assertEqual(safe_pct(41), 41.0)
        self.assertEqual(safe_pct(41.5), 41.5)

    def test_invalid(self):
        self.assertIsNone(safe_pct("abc"))
        self.assertIsNone(safe_pct(""))
        self.assertIsNone(safe_pct(None))
        self.assertIsNone(safe_pct(-1))
        self.assertIsNone(safe_pct(101))
        self.assertIsNone(safe_pct(float("inf")))
        self.assertIsNone(safe_pct(float("nan")))
        self.assertIsNone(safe_pct(True))   # bool rejected
        self.assertIsNone(safe_pct(False))


class SafeCountTest(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(safe_count(0), 0)
        self.assertEqual(safe_count(100), 100)
        self.assertEqual(safe_count("42"), 42)

    def test_invalid(self):
        self.assertIsNone(safe_count(True))   # bool rejected
        self.assertIsNone(safe_count(False))
        self.assertIsNone(safe_count(-1))
        self.assertIsNone(safe_count("abc"))
        self.assertIsNone(safe_count(None))
        self.assertIsNone(safe_count(3.14))   # float rejected
        self.assertIsNone(safe_count("-5"))


class DetectQuestionTypeTest(unittest.TestCase):
    def test_single_full_width(self):
        self.assertEqual(detect_question_type({"question": "Q1（单选）"}), "single")

    def test_single_half_width(self):
        self.assertEqual(detect_question_type({"question": "Q1(单选)"}), "single")

    def test_multi_full_width(self):
        self.assertEqual(detect_question_type({"question": "Q2（多选）"}), "multi")

    def test_multi_half_width(self):
        self.assertEqual(detect_question_type({"question": "Q2(多选)"}), "multi")

    def test_unknown_no_annotation(self):
        self.assertEqual(detect_question_type({"question": "您的年龄？"}), "unknown")

    def test_unknown_none(self):
        self.assertEqual(detect_question_type(None), "unknown")

    def test_unknown_empty(self):
        self.assertEqual(detect_question_type({}), "unknown")


class BuildNeutralFactsTest(unittest.TestCase):
    def test_text_pct_only_when_no_count(self):
        opt = {"text": "甲", "pct": "60.00%"}
        self.assertEqual(build_neutral_option_facts(opt), ["甲占比60.00%"])

    def test_text_pct_and_count_when_valid(self):
        opt = {"text": "甲", "pct": "60.00%", "count": 100}
        self.assertEqual(
            build_neutral_option_facts(opt),
            ["甲占比60.00%", "100人选择甲"],
        )

    def test_empty_when_no_text(self):
        self.assertEqual(build_neutral_option_facts({"pct": "60%"}), [])

    def test_empty_when_no_pct(self):
        self.assertEqual(build_neutral_option_facts({"text": "甲"}), [])

    def test_count_zero_drops_count_fact(self):
        opt = {"text": "甲", "pct": "0%", "count": 0}
        self.assertEqual(build_neutral_option_facts(opt), ["甲占比0%"])


class BuildRankFactsTest(unittest.TestCase):
    def test_no_rank_with_fewer_than_2_options(self):
        opts = sorted_options({"options": [{"text": "甲", "pct": "100%"}]})
        self.assertEqual(build_rank_facts(opts), [])

    def test_two_options_top_yes_low_no(self):
        opts = sorted_options({"options": [
            {"text": "甲", "pct": "60%"},
            {"text": "乙", "pct": "40%"},
        ]})
        facts = build_rank_facts(opts)
        self.assertEqual(len(facts), 1)
        self.assertIn("最高", facts[0])
        for f in facts:
            self.assertNotIn("最低", f)

    def test_three_options_both_labels(self):
        opts = sorted_options({"options": [
            {"text": "甲", "pct": "60%"},
            {"text": "乙", "pct": "30%"},
            {"text": "丙", "pct": "10%"},
        ]})
        facts = build_rank_facts(opts)
        self.assertEqual(len(facts), 2)
        self.assertTrue(any("最高" in f for f in facts))
        self.assertTrue(any("最低" in f for f in facts))

    def test_tied_top_no_label(self):
        opts = sorted_options({"options": [
            {"text": "甲", "pct": "40%"},
            {"text": "乙", "pct": "40%"},
            {"text": "丙", "pct": "20%"},
        ]})
        facts = build_rank_facts(opts)
        for f in facts:
            self.assertNotIn("最高", f)

    def test_tied_low_no_label(self):
        opts = sorted_options({"options": [
            {"text": "甲", "pct": "60%"},
            {"text": "乙", "pct": "20%"},
            {"text": "丙", "pct": "20%"},
        ]})
        facts = build_rank_facts(opts)
        for f in facts:
            self.assertNotIn("最低", f)


class BuildAggregateFactsTest(unittest.TestCase):
    def test_single_choice_aggregate(self):
        q = {"question": "Q1（单选）", "options": [
            {"text": "甲", "pct": "60%"},
            {"text": "乙", "pct": "30%"},
        ]}
        opts = sorted_options(q)
        facts = build_aggregate_facts(q, opts)
        self.assertEqual(len(facts), 1)
        self.assertIn("合计占比", facts[0])
        self.assertIn("90", facts[0])

    def test_multi_choice_no_aggregate(self):
        q = {"question": "Q1（多选）", "options": [
            {"text": "甲", "pct": "60%"},
            {"text": "乙", "pct": "30%"},
        ]}
        self.assertEqual(build_aggregate_facts(q, sorted_options(q)), [])

    def test_unknown_no_aggregate(self):
        q = {"question": "Q1?", "options": [
            {"text": "甲", "pct": "60%"},
            {"text": "乙", "pct": "30%"},
        ]}
        self.assertEqual(build_aggregate_facts(q, sorted_options(q)), [])

    def test_single_below_50_no_aggregate(self):
        q = {"question": "Q1（单选）", "options": [
            {"text": "甲", "pct": "30%"},
            {"text": "乙", "pct": "20%"},
        ]}
        self.assertEqual(build_aggregate_facts(q, sorted_options(q)), [])


if __name__ == "__main__":
    unittest.main()
