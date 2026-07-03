"""Tests for the Fix-JLK v2 content producer and its dispatch wiring.

Two layers are exercised:

1. **Producer unit tests** — call ``generate_fix_jlk_v2_content``
   directly with hand-built inputs and assert the v2 envelope contract:
   * profile_id / profile_version / renderer_id / runtime_version pinned
   * no `disclaimer` field on the envelope
   * internal-ref leaks raise a ``ValueError`` carrying the
     ``FIX_JLK_V2_INTERNAL_REF_LEAKED`` code
   * v1-only meta fields (``disclaimer_unit`` / ``disclaimer_text``)
     are silently dropped
   * missing required content sections fail with
     ``FIX_JLK_V2_INPUT_INVALID``

2. **Profile registry dispatch tests** — verify that the v2 producer
   is registered under the right key in the profile registry so the
   existing ``_resolve_profile_for_draft`` (which uses
   ``get_profile_versioned``) can route v2 requests to it. These
   tests do not start uvicorn; they only inspect the registry.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _good_v2_content() -> dict:
    """A minimal valid v2 ``content`` block (preface / project_background
    / result_analysis / summary). All body text avoids q-refs to
    satisfy the internal-ref guard."""
    return {
        "preface": {"content": [
            "本段前言介绍调研背景与目的，不含任何内部题号或编排痕迹。",
            "本段前言进一步阐述产品在目标区域的应用价值与本次调研必要性。",
        ]},
        "project_background": {"content": [
            "本段背景描述宏观市场与区域特征。",
            "本段背景说明现有数据缺口与本次调研必要性。",
        ]},
        "result_analysis": {
            "intro": "本次结果分析针对全部有效样本展开。",
            "overview_charts": [
                {
                    "chart_ref": "chart_overview_pie",
                    "title": "维度占比饼状图",
                    "chart_type": "pie",
                    "categories": ["维度1", "维度2"],
                    "values": [50.0, 50.0],
                },
                {
                    "chart_ref": "chart_overview_bar",
                    "title": "维度横向柱形图",
                    "chart_type": "bar",
                    "categories": ["维度1", "维度2"],
                    "values": [5, 5],
                },
            ],
            "dimensions": [
                {
                    "section_number": "4.1",
                    "title": "维度1",
                    "intro": "维度引言。",
                    "items": [
                        {
                            "question_ref": "q01",
                            "subtitle": "小标题",
                            "question": "题目",
                            "table": {
                                "columns": ["选项", "人数", "占比"],
                                "rows": [
                                    ["A", 10, "10.00%"],
                                    ["B", 20, "20.00%"],
                                    ["C", 30, "30.00%"],
                                ],
                            },
                            "analysis": (
                                "本次统计显示，30.00%的患者在服用后症状改善，"
                                "65.00%的患者在两周内症状改善程度达到预期值，"
                                "仅有5.00%的患者表示症状改善不明显。"
                                "这表明产品在适应证定位上需强化，"
                                "需进一步明确核心适应证并在复诊沟通中前置预期管理。"
                                "整体看，应在复诊沟通中前置预期管理，"
                                "通过医患沟通群与药店药师口头交代引导患者理解产品价值。"
                                "后续建议在产品沟通话术与复诊问询中主动提及该维度，"
                                "在临床端应同步推进适应证沟通并形成标准传递路径，"
                                "通过复诊清单与随访表将核心指标纳入标准化必查项，"
                                "并将复查提醒结构化推送至基层医院电子提醒系统。"
                            ),
                        }
                    ],
                }
            ],
        },
        "summary": {
            "key_issue_analysis": ["x" * 260, "y" * 260],
            "overall_analysis": ["段1", "段2", "段3"],
            "recommendations": ["建议1", "建议2", "建议3"],
        },
    }


def _good_kwargs() -> dict:
    return {
        "product": "测试产品",
        "region": "测试地区",
        "survey_period": "2026-01-01",
        "sample_size": 100,
        "service_unit": "测试单位",
        "theme": "测试主题",
    }


def _good_questionnaire() -> dict:
    return {"questions": [{"number": 1, "question": "题目", "options": []}]}


# ---------------------------------------------------------------------------
# Producer unit tests
# ---------------------------------------------------------------------------


class FixJLKv2ProducerContractTests(unittest.TestCase):
    def setUp(self) -> None:
        # Import inside setUp so the producer is registered before any
        # downstream code reads the registry.
        from profiles.fix_jlk.producer_v2 import (  # noqa: E402
            generate_fix_jlk_v2_content,
        )
        self.generate = generate_fix_jlk_v2_content

    def test_returns_strict_v2_envelope(self):
        env = self.generate(
            _good_questionnaire(),
            None,
            _good_v2_content(),
            **_good_kwargs(),
        )
        self.assertEqual(env["contract_version"], "fix-jlk-content-v2")
        self.assertEqual(env["profile_id"], "fix-jlk-patient-questionnaire")
        self.assertEqual(env["profile_version"], "2.0.0")
        self.assertEqual(env["renderer_id"], "fix-jlk-efficacy-docx-v2")
        self.assertEqual(env["runtime_version"], "2.0.0")

    def test_envelope_has_no_disclaimer(self):
        env = self.generate(
            _good_questionnaire(),
            None,
            _good_v2_content(),
            **_good_kwargs(),
        )
        self.assertNotIn("disclaimer", env)
        self.assertNotIn("disclaimer", env.get("meta", {}))

    def test_v1_disclaimer_meta_fields_dropped(self):
        v1_kwargs = _good_kwargs()
        v1_kwargs["service_unit"] = "v1 单位"
        env = self.generate(
            _good_questionnaire(),
            # v1-style meta carrying disclaimer_unit must be stripped.
            {"disclaimer_unit": "v1 单位", "report_title": "测试报告"},
            _good_v2_content(),
            **v1_kwargs,
        )
        # v2 envelope must not carry the v1 disclaimer_unit field.
        self.assertNotIn("disclaimer_unit", env.get("meta", {}))

    def test_internal_ref_leak_in_4x_fails_with_stable_code(self):
        bad_content = _good_v2_content()
        bad_content["result_analysis"]["dimensions"][0]["items"][0][
            "analysis"
        ] += "与q07反馈形成相互印证。"
        with self.assertRaises(ValueError) as ctx:
            self.generate(
                _good_questionnaire(),
                None,
                bad_content,
                **_good_kwargs(),
            )
        msg = str(ctx.exception)
        self.assertIn("FIX_JLK_V2_INTERNAL_REF_LEAKED", msg)
        self.assertIn("q07", msg)

    def test_internal_ref_leak_in_preface_fails(self):
        bad_content = _good_v2_content()
        bad_content["preface"]["content"][0] = (
            "第1段对应q02治疗范围认知：" + bad_content["preface"]["content"][0]
        )
        with self.assertRaises(ValueError) as ctx:
            self.generate(
                _good_questionnaire(),
                None,
                bad_content,
                **_good_kwargs(),
            )
        self.assertIn("FIX_JLK_V2_INTERNAL_REF_LEAKED", str(ctx.exception))

    def test_missing_content_fails_with_input_invalid_code(self):
        with self.assertRaises(ValueError) as ctx:
            self.generate(
                _good_questionnaire(),
                None,
                None,
                **_good_kwargs(),
            )
        self.assertIn("FIX_JLK_V2_INPUT_INVALID", str(ctx.exception))

    def test_missing_section_fails_with_input_invalid_code(self):
        bad_content = _good_v2_content()
        del bad_content["preface"]
        with self.assertRaises(ValueError) as ctx:
            self.generate(
                _good_questionnaire(),
                None,
                bad_content,
                **_good_kwargs(),
            )
        self.assertIn("FIX_JLK_V2_INPUT_INVALID", str(ctx.exception))

    def test_missing_sample_size_fails_with_input_invalid_code(self):
        kwargs = _good_kwargs()
        del kwargs["sample_size"]
        with self.assertRaises(ValueError) as ctx:
            self.generate(
                _good_questionnaire(),
                None,
                _good_v2_content(),
                **kwargs,
            )
        self.assertIn("FIX_JLK_V2_INPUT_INVALID", str(ctx.exception))


# ---------------------------------------------------------------------------
# Profile registry dispatch tests
# ---------------------------------------------------------------------------


class ProfileRegistryDispatchTests(unittest.TestCase):
    """Verify the v2 producer is registered under the right key so
    ``_resolve_profile_for_draft`` can route ``profile_version=2.0.0``
    to it. v1 must remain routable via ``profile_version=1.0.0``."""

    def setUp(self) -> None:
        # Force the v2 producer module to load (side effect: registration).
        import profiles.fix_jlk.producer_v2  # noqa: F401
        import profiles.fix_jlk.producer  # noqa: F401

    def test_v2_profile_resolvable_by_version(self):
        from scripts.profile_registry import get_profile_versioned  # noqa: E402

        entry = get_profile_versioned(
            "fix-jlk-patient-questionnaire", "2.0.0"
        )
        self.assertEqual(entry.profile_version, "2.0.0")
        self.assertEqual(entry.content_schema, "fix-jlk-content-v2")

    def test_v1_profile_resolvable_by_version(self):
        from scripts.profile_registry import get_profile_versioned  # noqa: E402

        entry = get_profile_versioned(
            "fix-jlk-patient-questionnaire", "1.0.0"
        )
        self.assertEqual(entry.profile_version, "1.0.0")
        self.assertEqual(entry.content_schema, "fix-jlk-content-v1")

    def test_unknown_version_raises_keyerror(self):
        from scripts.profile_registry import get_profile_versioned  # noqa: E402

        with self.assertRaises(KeyError):
            get_profile_versioned(
                "fix-jlk-patient-questionnaire", "9.9.9"
            )

    def test_v2_producer_does_not_become_default(self):
        """v1 keeps the legacy default slot so callers that resolve by
        ``profile_id`` alone (without specifying a version) still get
        v1. This is the established convention from the kangcai v2
        rollout."""
        from scripts.profile_registry import get_profile  # noqa: E402

        entry = get_profile("fix-jlk-patient-questionnaire")
        self.assertEqual(entry.profile_version, "1.0.0")


if __name__ == "__main__":
    unittest.main()
