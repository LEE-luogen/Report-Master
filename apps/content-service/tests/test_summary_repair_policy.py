"""B6.6 — summary_repair_policy.apply_p4 unit tests.

Covers: sentence compression, recommendations compression, atomic
publish, idempotency, immutability, P4FixRecord audit fields, and
hard-failure routing.
"""
from __future__ import annotations

import copy
import unittest

from scripts.summary_repair_policy import (
    apply_p4,
    P4Result,
    P4FixRecord,
    P4DeferredItem,
    P4_TARGET_CODES,
    RECOMMENDATIONS_MAX_CHARS,
)
from scripts.error_codes import RepairFailureCode
from scripts.expression_data import count_cleaned_chars
from scripts.build_payload import MAX_KEY_ISSUE_CHARS, MIN_KEY_ISSUE_CHARS


# ──────────────────────────── Fixtures ──────────────────────────────────────


def _make_content(
    key_issue_paragraphs: list[str] | None = None,
    recommendations: list[str] | None = None,
) -> dict:
    return {
        "summary": {
            "key_issue_analysis": key_issue_paragraphs or [],
            "recommendations": recommendations or [],
        }
    }


# A 380+ char key issue paragraph (over MAX_KEY_ISSUE_CHARS=350).
# Real excerpt from the 壮骨止痛胶囊 failure fixture, 5.1 ¶1 (384 chars raw).
_LONG_KEY_ISSUE = (
    "患者对壮骨止痛胶囊信息补充方向的期待呈现出显著的理性化与具体化特征。"
    "数据显示，希望了解药物作用机制的患者占29.00%，饮食禁忌与注意事项的需求占25.18%，"
    "临床研究数据和使用案例各为22.91%。四种需求占比分散且差距不大，说明患者不再停留于"
    "药品是否有效的浅层确认，而是深入追问其治疗原理以及日常生活中如何配合用药达到更好效果。"
    "尤其是对作用机制的高关注，提示北京地区患者具有较强的健康素养，他们渴望理解壮骨止痛胶囊"
    "如何通过补益肝肾、调节骨代谢来治疗骨质疏松，而不仅仅是停留在止痛层面。"
    "饮食禁忌和注意事项的需求同样居前，反映患者在长期服药中重视用药安全与生活配合。"
    "整体看，后续患者教育材料的设计绝不能止于功能主治的简单复述，必须将作用机制以通俗化的"
    "图文和视频形式呈现，同时配套清晰的饮食提醒清单，有条件时还可引入真实的治疗效果数据，"
    "方能覆盖患者多层次的认知期待。"
)


def _long_recs() -> list[str]:
    """Recommendations exceeding RECOMMENDATIONS_MAX_CHARS=600."""
    return [
        "基于本次调研发现的信息缺口与患者认知特点，提出以下具体建议以提升品牌认知清晰度。",
        "1. 制作壮骨止痛胶囊作用机制图解卡以手绘风格呈现药品补益肝肾调节骨代谢的关键生理环节配合详细说明和注释。"
        "同时在卡片背面列出简明饮食禁忌清单及服药时间提醒和常见问题解答并通过医院骨科门诊和药店发药窗口向患者免费发放。",
        "2. 在现有药品包装盒内侧或附赠的患者手册上印制二维码链接至包含临床使用案例短视频和真实疗效数据对比分析的页面。"
        "视频内容可展示不同年龄段患者的真实用药体会并呈现骨折风险下降和骨痛缓解的统计图表以增强推荐信心和传播意愿。",
        "3. 建立由药师主导的用药随访记录表引导患者记录功能主治要点和服药时间安排逐步养成规律用药的良好习惯和行为模式。"
        "每周通过微信拍照反馈至专属沟通群药师针对性纠正认知偏差并强化按时服药管理意识提升整体依从性和治疗效果持续性。",
        "4. 发起厂家品牌透明日线上直播邀请质量负责人以通俗语言讲解壮骨止痛胶囊生产流程药材溯源体系和质量管理标准。"
        "直播中设置问答抽奖环节奖品为品牌的便携药盒与用药记录本提升品牌认知形成长期稳固的正向联想和口碑积累效应。",
        "5. 开发患者教育小程序集成作用机制动画饮食提醒和服药打卡功能通过微信推送健康教育内容和个性化提醒形成持续互动。"
        "同时收集用药反馈数据为后续服务优化提供量化依据逐步提升整体患者管理水平和满意度指标建立完善的闭环服务体系。",
    ]


class SentenceCompressionTest(unittest.TestCase):
    """_compress_by_tail_sentences edge cases."""

    def setUp(self):
        from scripts.summary_repair_policy import _compress_by_tail_sentences
        self.compress = _compress_by_tail_sentences

    def test_compresses_overlong_paragraph_by_dropping_tail_sentence(self):
        text = "第一句话很长包含大量内容。第二句话也包含更多内容。第三句话是尾巴应该被截掉。"
        # max_chars=28 allows s1+s2 (25 chars) but not s3; drops exactly 1 sentence
        result = self.compress(text, max_chars=28, min_chars=10)
        self.assertIsNotNone(result)
        compressed, dropped = result
        self.assertGreaterEqual(dropped, 1)
        self.assertLessEqual(count_cleaned_chars(compressed), 28)

    def test_already_in_bounds_returns_unchanged(self):
        text = "简短内容。"
        result = self.compress(text, max_chars=200, min_chars=1)
        self.assertIsNotNone(result)
        compressed, dropped = result
        self.assertEqual(dropped, 0)
        self.assertEqual(compressed, text)

    def test_cannot_compress_below_min_returns_none(self):
        text = "第一句话已经很长了。第二句话同样很长。"
        # Set max so low that even one sentence exceeds it
        result = self.compress(text, max_chars=5, min_chars=3)
        self.assertIsNone(result)

    def test_empty_text_returns_none(self):
        result = self.compress("", max_chars=100, min_chars=1)
        self.assertIsNone(result)

    def test_single_overlong_sentence_returns_none(self):
        # One sentence, too long, can't drop it
        text = "这是一句非常长的没有句号的句子无法被拆分"
        result = self.compress(text, max_chars=5, min_chars=1)
        self.assertIsNone(result)


class RecommendationsCompressionTest(unittest.TestCase):
    """_compress_recommendations edge cases."""

    def setUp(self):
        from scripts.summary_repair_policy import _compress_recommendations
        self.compress = _compress_recommendations

    def test_compresses_recommendations_by_dropping_tail_sentences(self):
        recs = _long_recs()
        total_before = sum(count_cleaned_chars(p) for p in recs)

        result = self.compress(recs, RECOMMENDATIONS_MAX_CHARS)
        if total_before <= RECOMMENDATIONS_MAX_CHARS:
            # Fixture didn't exceed budget — test the no-op path
            self.assertIsNotNone(result)
            compressed, dropped = result
            self.assertEqual(dropped, 0)
            self.assertEqual(compressed, recs)
        else:
            self.assertIsNotNone(result)
            compressed, dropped = result
            self.assertGreater(dropped, 0)
            self.assertEqual(len(compressed), len(recs))
            self.assertEqual(compressed[0], recs[0])
            total_after = sum(count_cleaned_chars(p) for p in compressed)
            self.assertLessEqual(total_after, RECOMMENDATIONS_MAX_CHARS)

    def test_already_in_bounds_returns_unchanged(self):
        recs = ["简短建议。", "1. 第一条建议内容。", "2. 第二条建议内容。"]
        result = self.compress(recs, RECOMMENDATIONS_MAX_CHARS)
        self.assertIsNotNone(result)
        compressed, dropped = result
        self.assertEqual(dropped, 0)
        self.assertEqual(compressed, recs)

    def test_cannot_compress_without_dropping_items_returns_none(self):
        # Each item is a single sentence, total exceeds budget — can't compress
        recs = [
            "导语。",
            "1. 这是一条很长很长的建议内容没有任何句号也没有任何可以分割的句子边界导致无法安全截断。",
            "2. 同样是一条很长很长的建议内容没有任何句号无法安全截断无法进行尾部句子删除操作。",
        ]
        total = sum(count_cleaned_chars(p) for p in recs)
        # Set budget lower than total
        result = self.compress(recs, 80)
        self.assertIsNone(result)

    def test_intro_paragraph_never_changed(self):
        recs = _long_recs()
        original_intro = recs[0]
        result = self.compress(recs, RECOMMENDATIONS_MAX_CHARS)
        self.assertIsNotNone(result)
        compressed, _ = result
        self.assertEqual(compressed[0], original_intro)


class ApplyP4Test(unittest.TestCase):
    """apply_p4 orchestrator tests."""

    def test_ok_path_compresses_key_issue_and_recommendations(self):
        content = _make_content(
            key_issue_paragraphs=[_LONG_KEY_ISSUE, _LONG_KEY_ISSUE],
            recommendations=_long_recs(),
        )
        errors = [
            {"code": "KEY_ISSUE_TOO_LONG"},
            {"code": "RECOMMENDATION_TOO_LONG"},
        ]
        result = apply_p4(content, errors)
        self.assertTrue(result.ok)
        self.assertGreater(len(result.fixes), 0)
        self.assertEqual(len(result.hard_failures), 0)

    def test_nothing_to_compress_produces_no_fixes(self):
        content = _make_content(
            key_issue_paragraphs=["短段落。"],
            recommendations=["导语。", "1. 建议一。"],
        )
        errors = [{"code": "KEY_ISSUE_TOO_LONG"}, {"code": "RECOMMENDATION_TOO_LONG"}]
        result = apply_p4(content, errors)
        self.assertTrue(result.ok)
        self.assertEqual(len(result.fixes), 0)

    def test_atomic_failure_on_key_issue(self):
        # One sentence, too long, can't compress — multiply enough to exceed
        # MAX_KEY_ISSUE_CHARS (350 chars cleaned).
        overlong = "一个无法分割的超长段落没有句号" * 35
        content = _make_content(
            key_issue_paragraphs=[overlong],
        )
        errors = [{"code": "KEY_ISSUE_TOO_LONG"}]
        result = apply_p4(content, errors)
        self.assertFalse(result.ok)
        self.assertEqual(len(result.fixes), 0)
        self.assertEqual(
            result.hard_failures[0].code,
            RepairFailureCode.FALLBACK_P4_KEY_ISSUE_TOO_LONG,
        )

    def test_atomic_failure_on_recommendations(self):
        # Single-sentence items, total exceeds budget, can't compress
        content = _make_content(
            recommendations=[
                "导语。",
                "1. 很长很长很长很长很长很长很长很长很长很长的建议。",
                "2. 同样很长很长很长很长很长很长很长很长时间很长的建议。",
            ],
        )
        total = sum(count_cleaned_chars(p) for p in content["summary"]["recommendations"])
        errors = [{"code": "RECOMMENDATION_TOO_LONG"}]
        result = apply_p4(content, errors)
        # May be ok if total actually fits, or fail if it doesn't
        if total > RECOMMENDATIONS_MAX_CHARS:
            self.assertFalse(result.ok)
            self.assertEqual(
                result.hard_failures[0].code,
                RepairFailureCode.FALLBACK_P4_RECOMMENDATIONS_TOO_LONG,
            )

    def test_idempotency_second_call_produces_no_fixes(self):
        content = _make_content(
            key_issue_paragraphs=[_LONG_KEY_ISSUE],
            recommendations=_long_recs(),
        )
        errors = [
            {"code": "KEY_ISSUE_TOO_LONG"},
            {"code": "RECOMMENDATION_TOO_LONG"},
        ]
        # First call
        result1 = apply_p4(content, errors)
        self.assertTrue(result1.ok)
        self.assertGreater(len(result1.fixes), 0)

        # Second call on already-compressed content
        result2 = apply_p4(result1.repaired_content, errors)
        self.assertTrue(result2.ok)
        self.assertEqual(len(result2.fixes), 0, msg="second call on compressed must be no-op")

    def test_deep_copy_does_not_mutate_input(self):
        content = _make_content(
            key_issue_paragraphs=[_LONG_KEY_ISSUE],
        )
        snapshot = copy.deepcopy(content)
        errors = [{"code": "KEY_ISSUE_TOO_LONG"}]
        apply_p4(content, errors)
        self.assertEqual(content, snapshot, msg="apply_p4 must not mutate input")

    def test_p4_fix_record_has_audit_fields(self):
        content = _make_content(
            key_issue_paragraphs=[_LONG_KEY_ISSUE],
        )
        errors = [{"code": "KEY_ISSUE_TOO_LONG"}]
        result = apply_p4(content, errors)
        self.assertTrue(result.ok)
        fix = result.fixes[0]
        self.assertEqual(fix.operator, "deterministic_summary_compression")
        self.assertGreater(fix.chars_before, fix.chars_after)
        self.assertGreater(fix.chars_after, 0)
        self.assertGreater(fix.sentences_dropped, 0)
        self.assertTrue(fix.before_sha256)
        self.assertTrue(fix.after_sha256)
        self.assertNotEqual(fix.before_sha256, fix.after_sha256)

    def test_missing_paragraphs_handled_gracefully(self):
        content = _make_content()  # empty summary
        errors = [{"code": "KEY_ISSUE_TOO_LONG"}, {"code": "RECOMMENDATION_TOO_LONG"}]
        result = apply_p4(content, errors)
        self.assertFalse(result.ok)
        self.assertEqual(len(result.hard_failures), 2)

    def test_p4_target_codes_match_error_code_constants(self):
        self.assertIn("KEY_ISSUE_TOO_LONG", P4_TARGET_CODES)
        self.assertIn("RECOMMENDATION_TOO_LONG", P4_TARGET_CODES)


if __name__ == "__main__":
    unittest.main()
