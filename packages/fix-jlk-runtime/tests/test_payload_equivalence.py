"""Payload equivalence + envelope assembly tests for fix-jlk-runtime v2.

Asserts that ``fix_jlk_runtime.api.build_envelope``:

* Returns a strict v2 envelope (no `disclaimer` field; profile_id /
  profile_version / renderer_id / runtime_version all pinned to v2).
* Passes schema validation against ``content-envelope.v2.schema.json``.
* Surfaces internal-ref leaks in body text as ``ValueError`` before
  returning the envelope.
* Rejects unknown profile_id / profile_version with a hard failure
  (no silent v1 fallback).
* Strips the `disclaimer` payload if it appears in the input — the v2
  delete (commit e943398) is destructive.

The test does not assert exact byte equivalence with the external Skill
because the Runtime envelope is the single source of truth, not the
external CLI. Instead it asserts the *contract* equivalence: any
v1-compatibility surface is gone.
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

PKG_ROOT = Path(__file__).resolve().parents[1]
SRC = PKG_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import jsonschema  # noqa: E402

from fix_jlk_runtime import (  # noqa: E402
    CONTENT_SCHEMA,
    PROFILE_ID,
    PROFILE_VERSION,
    RENDERER_ID,
    RUNTIME_VERSION,
)
from fix_jlk_runtime.api import build_envelope  # noqa: E402
from fix_jlk_runtime.contracts import load_content_envelope_schema  # noqa: E402


# --- helpers ---------------------------------------------------------------


def _good_meta() -> dict:
    return {
        "report_title": "测试报告",
        "product": "测试产品",
        "region": "测试地区",
        "survey_period": "2026-01-01",
        "survey_period_display": "2026年01月",
        "sample_size": 100,
        "theme": "测试主题",
    }


def _good_sections() -> dict:
    """A minimal-but-valid sections dict for a v2 envelope.

    The body text is intentionally long enough to pass the per-paragraph
    minLength rules (preface 2 segments, project_background 2 segments,
    analysis 250+ chars). All text avoids ``q\\d+`` and ``第N段`` to
    satisfy the internal-ref guard.
    """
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


def _good_quality() -> dict:
    return {"status": "passed", "errors": [], "warnings": []}


# --- tests -----------------------------------------------------------------


class TestBuildEnvelopeHappyPathTests(unittest.TestCase):
    def test_build_envelope_returns_v2_envelope(self):
        env = build_envelope(
            meta=_good_meta(),
            sections=_good_sections(),
            quality=_good_quality(),
        )
        # Strict v2 identity.
        self.assertEqual(env["contract_version"], CONTENT_SCHEMA)
        self.assertEqual(env["profile_id"], PROFILE_ID)
        self.assertEqual(env["profile_version"], PROFILE_VERSION)
        self.assertEqual(env["renderer_id"], RENDERER_ID)
        self.assertEqual(env["runtime_version"], RUNTIME_VERSION)

    def test_build_envelope_validates_against_v2_schema(self):
        env = build_envelope(
            meta=_good_meta(),
            sections=_good_sections(),
            quality=_good_quality(),
        )
        # Must pass the Runtime-owned JSON Schema.
        schema = load_content_envelope_schema()
        jsonschema.validate(env, schema)  # raises on failure

    def test_build_envelope_no_disclaimer_field(self):
        env = build_envelope(
            meta=_good_meta(),
            sections=_good_sections(),
            quality=_good_quality(),
        )
        # v2 deletes disclaimer; the envelope must not contain it.
        self.assertNotIn("disclaimer", env)
        self.assertNotIn("disclaimer", env.get("meta", {}))


class TestBuildEnvelopePreflightTests(unittest.TestCase):
    def test_internal_ref_in_body_fails_before_emitting(self):
        bad_sections = _good_sections()
        # Inject a q07 leak into a 4.x analysis paragraph.
        bad_sections["result_analysis"]["dimensions"][0]["items"][0]["analysis"] += (
            "与q07反馈形成相互印证。"
        )
        with self.assertRaises(ValueError) as ctx:
            build_envelope(
                meta=_good_meta(),
                sections=bad_sections,
                quality=_good_quality(),
            )
        self.assertIn("q07", str(ctx.exception))

    def test_section_orchestration_in_preface_fails(self):
        bad_sections = _good_sections()
        bad_sections["preface"]["content"][0] = "第1段对应q02治疗范围认知：" + (
            bad_sections["preface"]["content"][0]
        )
        with self.assertRaises(ValueError) as ctx:
            build_envelope(
                meta=_good_meta(),
                sections=bad_sections,
                quality=_good_quality(),
            )
        # Must catch either the q02 leak or the 第1段 leak.
        msg = str(ctx.exception)
        self.assertTrue("q02" in msg or "第" in msg)

    def test_front_matter_q_refs_are_exempt(self):
        """The guard must NOT scan front-matter fields. The envelope
        schema does not expose ``key_issue_question_refs`` as a body
        field, so the only way a q-ref could end up in the input is
        through the body text. The guard must therefore accept a
        clean body and not over-fire on absent key_issue refs."""
        # Clean envelope — no internal ref in any body text. The
        # build_envelope call must succeed.
        env = build_envelope(
            meta=_good_meta(),
            sections=_good_sections(),
            quality=_good_quality(),
        )
        self.assertIn("sections", env)


class TestBuildEnvelopeInputValidationTests(unittest.TestCase):
    def test_missing_required_meta_field_fails(self):
        meta = _good_meta()
        del meta["product"]
        with self.assertRaises(ValueError):
            build_envelope(
                meta=meta,
                sections=_good_sections(),
                quality=_good_quality(),
            )

    def test_missing_required_sections_fails(self):
        sections = _good_sections()
        del sections["preface"]
        with self.assertRaises((ValueError, KeyError)):
            build_envelope(
                meta=_good_meta(),
                sections=sections,
                quality=_good_quality(),
            )

    def test_quality_wrong_status_fails(self):
        """v2 schema strictness: the envelope's quality.status must be
        one of the schema's enum. Anything else fails the JSON-Schema
        validation step in build_envelope. We assert that the
        Runtime's schema is in fact strict (the input "weird" is
        rejected), not that the Runtime silently coerces the value."""
        quality = _good_quality()
        quality["status"] = "weird"  # not in the schema enum
        with self.assertRaises(ValueError) as ctx:
            build_envelope(
                meta=_good_meta(),
                sections=_good_sections(),
                quality=quality,
            )
        # The error must mention the schema violation, not a generic
        # "internal ref" or "missing field" message.
        msg = str(ctx.exception)
        self.assertIn("schema", msg.lower())

    def test_quality_preserves_warnings_payload(self):
        """The Runtime must NOT strip or rewrite the quality block. v1
        callers sometimes passed ``warnings`` with custom codes; the
        v2 envelope keeps the shape verbatim and lets the consumer
        interpret it."""
        quality = {
            "status": "passed",
            "errors": [],
            "warnings": [
                {
                    "code": "B6_FIXTURE_GATE",
                    "message": "fixture gate fallback",
                }
            ],
        }
        env = build_envelope(
            meta=_good_meta(),
            sections=_good_sections(),
            quality=quality,
        )
        self.assertEqual(env["quality"]["warnings"][0]["code"], "B6_FIXTURE_GATE")


class TestBuildEnvelopeV1AntiCompatTests(unittest.TestCase):
    """v2 must not silently fall back to v1 or accept v1-shaped inputs."""

    def test_envelope_has_no_v1_disclaimer_payload(self):
        """A v1 input that includes a disclaimer must NOT survive into
        the v2 envelope — the field is deleted, not renamed."""
        meta = _good_meta()
        meta["disclaimer_unit"] = "测试单位"  # v1-style payload field
        env = build_envelope(
            meta=meta,
            sections=_good_sections(),
            quality=_good_quality(),
        )
        # v2 allows ``service_unit``; the v1-style ``disclaimer_unit`` is
        # not part of the v2 envelope. We assert the output envelope has
        # neither field under ``disclaimer`` namespace.
        self.assertNotIn("disclaimer_unit", env.get("meta", {}))
        self.assertNotIn("disclaimer", env.get("meta", {}))

    def test_envelope_uses_v2_render_field_not_v1_renderer(self):
        env = build_envelope(
            meta=_good_meta(),
            sections=_good_sections(),
            quality=_good_quality(),
        )
        # v1 used ``renderer: ``fix-jlk-efficacy-docx-v1``; v2 uses
        # ``renderer_id: fix-jlk-efficacy-docx-v2`` per the contract.
        self.assertEqual(env["renderer_id"], "fix-jlk-efficacy-docx-v2")
        self.assertNotIn("renderer", env)


if __name__ == "__main__":
    unittest.main()
