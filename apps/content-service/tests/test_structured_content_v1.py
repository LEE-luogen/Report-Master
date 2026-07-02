"""Tests for the content-v1 contract output produced by build_structured_content.

Six scenarios are covered:
  1. happy path  →  structured_content.v1 JSON passes schema + has expected fields
  2. key_issue_question_refs missing in meta  →  ValueError surfaces
  3. 4.x analysis paragraph too short  →  ValueError surfaces
  4. 5.3 recommendations missing concrete carrier  →  ValueError surfaces
  5. fixed-dimension theme hit  →  output reflects fixed dimensions from library
  6. dynamic dimensions from meta.dimensions_json  →  output reflects custom dims
"""
from __future__ import annotations

import copy
import json
import re
import tempfile
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

from scripts.build_payload import parse_markdown_content
from scripts.build_structured_content import build_structured_content

from tests.test_jlk_pipeline import (
    AI_ADHERENCE_KEY_ISSUE_1,
    adherence_questionnaire,
    dynamic_ai_dimensions,
    dynamic_markdown,
    efficacy_questionnaire,
    minimal_markdown,
    sample_markdown,
)


REPO_ROOT = Path(__file__).resolve().parents[3]
SCHEMA_PATH = (
    REPO_ROOT / "docs" / "schemas" / "structured_content.v1.schema.json"
)


def _load_schema_validator() -> Draft202012Validator:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    return Draft202012Validator(schema)


def _parse_sample(markdown: str):
    """Write markdown to a temp file and return parsed (meta, content)."""
    with tempfile.TemporaryDirectory() as temp_dir:
        report_content = Path(temp_dir) / "content.md"
        report_content.write_text(markdown, encoding="utf-8")
        return parse_markdown_content(report_content)


class StructuredContentV1Test(unittest.TestCase):
    def test_happy_path_emits_valid_content_v1_json(self) -> None:
        """场景 1：合格输入应产出符合 content-v1 schema 的 JSON。"""
        meta, content = _parse_sample(sample_markdown())
        sc = build_structured_content(efficacy_questionnaire(), meta, content)

        # schema 校验
        validator = _load_schema_validator()
        errors = list(validator.iter_errors(sc))
        self.assertEqual(
            errors,
            [],
            msg="\n".join(f"{list(e.absolute_path)}: {e.message}" for e in errors[:5]),
        )

        # 顶层契约字段
        self.assertEqual(sc["contract_version"], "content-v1")
        self.assertEqual(sc["meta"]["product"], "厄贝沙坦氢氯噻嗪片")
        self.assertEqual(sc["meta"]["region"], "北京市")
        self.assertEqual(sc["meta"]["sample_size"], 1789)
        self.assertEqual(
            sc["meta"]["survey_period"], "2025年10月01日——2025年10月31日"
        )

        # 不包含模板特定字段（剥离设计）
        self.assertNotIn("chart_map", sc)
        self.assertNotIn("red_font_replacements", sc)
        self.assertNotIn("service", sc)
        self.assertNotIn("disclaimer", sc)

        # 4.x 维度结构
        dims = sc["sections"]["result_analysis"]["dimensions"]
        self.assertGreaterEqual(len(dims), 1)
        self.assertRegex(dims[0]["section_number"], r"^4\.[0-9]+$")
        for dim in dims:
            for item in dim["items"]:
                self.assertRegex(item["question_ref"], r"^q\d{2,}$")
                self.assertGreaterEqual(len(item["analysis"]), 250)
                self.assertLessEqual(len(item["analysis"]), 300)
                self.assertEqual(item["table"]["columns"][:3], ["选项", "人数", "占比"])

        # 5.x 摘要
        self.assertEqual(len(sc["sections"]["summary"]["key_issue_items"]), 2)
        self.assertEqual(len(sc["sections"]["summary"]["key_issue_analysis"]), 2)
        self.assertGreaterEqual(len(sc["sections"]["summary"]["overall_analysis"]), 3)
        self.assertEqual(sc["quality"]["status"], "passed")

    def test_missing_key_issue_question_refs_raises(self) -> None:
        """场景 2：meta 缺少 key_issue_question_refs 必须立即抛错。"""
        markdown = minimal_markdown().replace(
            "key_issue_question_refs: '[\"q03\", \"q08\"]'\n", ""
        )
        meta, content = _parse_sample(markdown)
        with self.assertRaisesRegex(ValueError, "key_issue_question_refs"):
            build_structured_content(adherence_questionnaire(), meta, content)

    def test_short_4x_analysis_raises(self) -> None:
        """场景 3：4.x 单题分析字数不足必须立即抛错。"""
        meta, content = _parse_sample(sample_markdown())
        # 把 4.1 第一个 subtopic 改成过短正文
        bad_content = copy.deepcopy(content)
        bad_content["result_analysis"][0]["subtopics"][0]["paragraphs"] = [
            "过短的分析正文。"
        ]
        with self.assertRaises(ValueError) as ctx:
            build_structured_content(efficacy_questionnaire(), meta, bad_content)
        message = str(ctx.exception)
        self.assertIn("4.1", message)
        self.assertIn("q01", message)

    def test_recommendations_missing_concrete_carrier_raises(self) -> None:
        """场景 4：5.3 建议缺少具体载体（工具/材料）必须抛错。"""
        meta, content = _parse_sample(minimal_markdown())
        bad_content = copy.deepcopy(content)
        # 删除每条建议中的具体载体词，仅保留笼统表述
        bad_content["summary"]["recommendations"] = [
            "基于调研结果，为进一步提升心达康胶囊患者依从性管理质量，提出以下建议：",
            "1. 加强教育与提醒，提升患者依从性。",
            "2. 完善管理体系，增强长期治疗坚持。",
            "3. 推动健康指导，使患者形成稳定习惯。",
        ]
        with self.assertRaisesRegex(ValueError, "5\\.3"):
            build_structured_content(adherence_questionnaire(), meta, bad_content)

    def test_fixed_dimension_theme_hits_library(self) -> None:
        """场景 5：固定维度主题命中库时，使用库中规划而非默认模板。"""
        theme = "厄贝沙坦氢氯噻嗪片用药体验与疗效反馈-患者调查问卷"
        markdown = sample_markdown().replace(
            "---\nproduct:", f"---\ntheme: {theme}\nproduct:"
        )
        meta, content = _parse_sample(markdown)
        sc = build_structured_content(efficacy_questionnaire(), meta, content)
        self.assertEqual(sc["meta"]["theme"], theme)
        # 命中的固定维度数量应 ≥ 默认 efficacy 模板（7）；标题来自库
        dims = sc["sections"]["result_analysis"]["dimensions"]
        self.assertGreaterEqual(len(dims), 1)
        # 至少包含与库定义相符的维度名（库中此 theme 包含「药品疗效」与「药品安全性」）
        titles = [d["title"] for d in dims]
        self.assertIn("药品疗效", titles)
        self.assertIn("药品安全性", titles)

    def test_dynamic_dimensions_from_meta_json(self) -> None:
        """场景 6：meta.dimensions_json 提供动态维度时，输出应按动态规划组织。"""
        meta, content = _parse_sample(dynamic_markdown())
        meta_with_dims = {
            **meta,
            "dimensions_json": json.dumps(dynamic_ai_dimensions()),
        }
        sc = build_structured_content(
            adherence_questionnaire(), meta_with_dims, content
        )
        dims = sc["sections"]["result_analysis"]["dimensions"]
        self.assertEqual(len(dims), 3)
        self.assertEqual(dims[0]["title"], "药物认知与信息获取")
        self.assertEqual(dims[1]["title"], "用药行为与依从性")
        self.assertEqual(dims[2]["title"], "健康教育与支持需求")
        validator = _load_schema_validator()
        errors = list(validator.iter_errors(sc))
        self.assertEqual(errors, [])

    def test_recommendations_count_out_of_range_rejected(self) -> None:
        """场景 7：choose_recommendations 拒绝超出 3-5 范围的建议数。

        对齐 QUALITY_RANGES["recommendations_count"] = (3, 5)。
        不依赖 AI，直接调用 choose_recommendations 验证 count enforce。
        """
        from scripts.build_payload import choose_recommendations

        preamble = "基于本次调研结果，为持续优化患者管理与服务质量，结合当前发现的各类问题与改进方向，现提出以下具体建议。"

        # 2 条编号建议 — 低于最小 3
        recs_2 = [
            preamble,
            "1. 针对患者用药依从性不足的问题，应加强用药指导与定期随访管理，通过系统化方案提升患者长期用药的执行稳定性。",
            "2. 围绕患者自我监测意识薄弱的问题，应完善健康教育体系并优化监测流程，帮助患者建立规律监测习惯。",
        ]
        with self.assertRaises(ValueError) as ctx:
            choose_recommendations(recs_2, [])
        self.assertIn("3-5", str(ctx.exception))

        # 6 条编号建议 — 高于最大 5
        recs_6 = [preamble] + [f"{i}. 建议{i}的内容描述文字，需要足够长以通过字数检查。" for i in range(1, 7)]
        with self.assertRaises(ValueError) as ctx:
            choose_recommendations(recs_6, [])
        self.assertIn("3-5", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
