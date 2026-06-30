from __future__ import annotations

import base64
import copy
import json
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from app import app
from scripts.output_validator import validate_docx_output


REPO_ROOT = Path(__file__).resolve().parents[3]
CONTENT_SCHEMA = REPO_ROOT / "docs" / "schemas" / "structured_content.v1.schema.json"
PLACEHOLDER_SCHEMA = REPO_ROOT / "docs" / "schemas" / "template_placeholder.v1.schema.json"


def _validator(path: Path) -> Draft202012Validator:
    schema = json.loads(path.read_text(encoding="utf-8"))
    return Draft202012Validator(schema)


def _repeat_to_len(seed: str, min_len: int) -> str:
    out = seed
    while len(out) < min_len:
        out += seed
    return out[:min_len]


def sample_content_v1() -> dict:
    analysis = _repeat_to_len(
        "从结果看，本题呈现出明显分布差异，其中45.0%选择主要选项，说明多数患者在该环节体验较为一致；仍有约30.0%分散在其他选项，提示后续需结合随访与宣教进一步解释差异来源。",
        260,
    )
    key_issue_para = _repeat_to_len(
        "重点问题显示分布存在集中趋势，其中60.0%集中于主选项，说明该问题对患者体验影响显著；同时仍有较大比例选择次要选项，提示需要通过工具化提醒与教育材料补齐认知与执行环节。",
        260,
    )
    return {
        "contract_version": "content-v1",
        "meta": {
            "report_title": "厄贝沙坦氢氯噻嗪片用药体验与疗效反馈问卷调研分析报告",
            "theme": "厄贝沙坦氢氯噻嗪片用药体验与疗效反馈-患者调查问卷",
            "product": "厄贝沙坦氢氯噻嗪片",
            "region": "北京市",
            "survey_period": "2025年10月01日——2025年10月31日",
            "survey_period_display": "2025年10月01日-10月31日",
            "sample_size": 1789,
            "valid_count": 1789,
            "question_count": 10,
            "report_date": "2026年06月25日",
            "service_unit": "北京玖麟空科技有限公司",
        },
        "sections": {
            "preface": {
                "content": [
                    "本次调研面向北京市患者群体开展，围绕真实用药体验与疗效反馈进行系统整理，旨在从患者视角还原关键场景特征并形成可落地建议。",
                    "报告结合样本统计与结构化分析，从维度分布、单题结果与重点问题三个层面展开，为后续患者教育与区域服务优化提供依据。",
                ]
            },
            "project_background": {
                "content": [
                    "随着慢病长期管理需求提升，真实世界用药反馈逐渐成为患者管理的重要观察内容，能够支撑更精细化的沟通与教育策略。",
                    "本次调研聚焦北京市患者在使用目标品种过程中的真实体验与行为表现，通过结构化问卷与维度化分析识别优势与薄弱环节。",
                ]
            },
            "result_analysis": {
                "intro": "本章从维度与单题两个层面对问卷结果进行拆解，结合样本分布与关键差异点，形成可用于行动的解释。",
                "overview_charts": [
                    {
                        "chart_ref": "chart_4_overview_pie",
                        "title": "问卷结果分析维度占比饼状图",
                        "chart_type": "pie",
                        "categories": ["药品疗效", "药品安全性"],
                        "values": [2, 2],
                    },
                    {
                        "chart_ref": "chart_4_overview_bar",
                        "title": "问卷结果分析维度题目数量横向柱形图",
                        "chart_type": "bar",
                        "categories": ["药品疗效", "药品安全性"],
                        "values": [2, 2],
                    },
                ],
                "dimensions": [
                    {
                        "section_number": "4.1",
                        "title": "药品疗效",
                        "intro": "围绕疗效感知与控压表现，观察患者对核心结果的主观反馈与差异来源。",
                        "items": [
                            {
                                "question_ref": "q01",
                                "subtitle": "血压控制效果分析",
                                "question": "您认为本品对血压控制的效果如何？",
                                "table": {
                                    "columns": ["选项", "人数", "占比"],
                                    "rows": [
                                        ["非常满意", 805, "45.0%"],
                                        ["比较满意", 536, "30.0%"],
                                        ["一般", 268, "15.0%"],
                                        ["不满意", 180, "10.0%"],
                                    ],
                                },
                                "analysis": analysis,
                                "chart": None,
                            },
                            {
                                "question_ref": "q02",
                                "subtitle": "控压稳定性分析",
                                "question": "您在使用本品期间血压波动情况如何？",
                                "table": {
                                    "columns": ["选项", "人数", "占比"],
                                    "rows": [
                                        ["波动很小", 894, "50.0%"],
                                        ["偶有波动", 536, "30.0%"],
                                        ["波动较大", 359, "20.0%"],
                                    ],
                                },
                                "analysis": analysis,
                                "chart": None,
                            },
                        ],
                    },
                    {
                        "section_number": "4.2",
                        "title": "药品安全性",
                        "intro": "从不良反应与用药顾虑角度，观察患者对安全性体验的分布特征。",
                        "items": [
                            {
                                "question_ref": "q03",
                                "subtitle": "不良反应发生情况分析",
                                "question": "您在使用本品过程中是否出现不良反应？",
                                "table": {
                                    "columns": ["选项", "人数", "占比"],
                                    "rows": [
                                        ["未出现", 1252, "70.0%"],
                                        ["轻微", 358, "20.0%"],
                                        ["较明显", 179, "10.0%"],
                                    ],
                                },
                                "analysis": analysis,
                                "chart": None,
                            },
                        ],
                    },
                ],
            },
            "summary": {
                "key_issue_items": [
                    {
                        "question_ref": "q01",
                        "heading": "1. 血压控制现状与特征",
                        "chart_title": "患者血压控制效果",
                        "chart_type": "pie",
                        "categories": ["非常满意", "比较满意", "一般", "不满意"],
                        "values": [45.0, 30.0, 15.0, 10.0],
                    },
                    {
                        "question_ref": "q03",
                        "heading": "2. 不良反应发生率",
                        "chart_title": "不良反应发生情况",
                        "chart_type": "pie",
                        "categories": ["未出现", "轻微", "较明显"],
                        "values": [70.0, 20.0, 10.0],
                    },
                ],
                "key_issue_analysis": [key_issue_para, key_issue_para],
                "overall_analysis": [
                    "总体看，样本在疗效感知方面呈现较为一致的正向反馈，为后续维持稳定用药与沟通策略提供了基础。",
                    "在安全性体验方面，多数患者未出现明显不良反应，但仍有一定比例存在轻微不适，需要强化解释与随访。",
                    "综合不同维度表现，建议优先围绕重点问题形成工具化支持方案，并同步优化区域宣教材料与触达方式。",
                ],
                "recommendations": [
                    "基于调研结果，为进一步提升患者管理质量，提出以下建议：",
                    "1. 通过随访小程序与用药提醒卡，强化疗效与安全性关键知识点的持续触达。",
                    "2. 建立门诊宣教折页与标准话术，提升对轻微不适的解释一致性并降低顾虑。",
                ],
            },
        },
        "attachments": {
            "attachment1_name": "问卷调查附件",
            "attachment2_name": "问卷调查明细表",
            "questions": [
                {
                    "question_ref": "q01",
                    "number": 1,
                    "question": "您认为本品对血压控制的效果如何？",
                    "options": [
                        {"code": "A", "text": "非常满意", "count": 805, "pct": "45.0%"},
                        {"code": "B", "text": "比较满意", "count": 536, "pct": "30.0%"},
                        {"code": "C", "text": "一般", "count": 268, "pct": "15.0%"},
                        {"code": "D", "text": "不满意", "count": 180, "pct": "10.0%"},
                    ],
                },
                {
                    "question_ref": "q03",
                    "number": 3,
                    "question": "您在使用本品过程中是否出现不良反应？",
                    "options": [
                        {"code": "A", "text": "未出现", "count": 1252, "pct": "70.0%"},
                        {"code": "B", "text": "轻微", "count": 358, "pct": "20.0%"},
                        {"code": "C", "text": "较明显", "count": 179, "pct": "10.0%"},
                    ],
                },
            ],
        },
        "quality": {"status": "passed", "errors": [], "warnings": []},
    }


class TemplateServiceAPITest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)
        cls.content_schema = _validator(CONTENT_SCHEMA)
        cls.placeholder_schema = _validator(PLACEHOLDER_SCHEMA)

    def test_health_endpoint(self) -> None:
        resp = self.client.get("/health")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["service"], "template-service")

    def test_scan_returns_placeholder_manifest(self) -> None:
        resp = self.client.post("/scan", json={"renderer_id": "fix-jlk-efficacy-docx-v1"})
        self.assertEqual(resp.status_code, 200, msg=resp.text)
        body = resp.json()
        self.assertIn("request_id", body)
        manifest = body["data"]
        errors = list(self.placeholder_schema.iter_errors(manifest))
        self.assertEqual(errors, [], msg=[f"{list(e.absolute_path)}: {e.message}" for e in errors[:3]])

    def test_scan_uses_uploaded_docx_when_provided(self) -> None:
        # 用一个不含任何占位符的最小 docx 调 /scan，验证 occurrences 来自上传文件
        # 而不是内置 efficacy 模板
        empty_docx = (
            REPO_ROOT
            / "apps"
            / "content-service"
            / "tests"
            / "fixtures"
            / "templates"
            / "efficacy-report-template-v0.docx"
        )
        if not empty_docx.is_file():
            self.skipTest(f"fixture not found: {empty_docx}")
        b64 = base64.b64encode(empty_docx.read_bytes()).decode("ascii")
        resp = self.client.post(
            "/scan",
            json={"template_docx_base64": b64, "renderer_id": "fix-jlk-efficacy-docx-v1"},
        )
        self.assertEqual(resp.status_code, 200, msg=resp.text)
        body = resp.json()
        # 至少要拿到 placeholders 列表（即使是空），且 manifest schema 合法
        manifest = body["data"]
        self.assertIn("placeholders", manifest)
        errors = list(self.placeholder_schema.iter_errors(manifest))
        self.assertEqual(errors, [], msg=[f"{list(e.absolute_path)}: {e.message}" for e in errors[:3]])

    def test_preflight_rejects_missing_service_unit(self) -> None:
        c = sample_content_v1()
        broken = copy.deepcopy(c)
        broken["meta"]["service_unit"] = None
        resp = self.client.post(
            "/preflight",
            json={
                "content_v1": broken,
                "renderer_id": "fix-jlk-efficacy-docx-v1",
                "template_type": "用药体验与疗效反馈",
            },
        )
        self.assertEqual(resp.status_code, 400, msg=resp.text)
        body = resp.json()
        self.assertEqual(body["error"]["code"], "TEMPLATE_PREFLIGHT_FAILED")

    def test_preflight_template_type_mismatch(self) -> None:
        resp = self.client.post(
            "/preflight",
            json={
                "content_v1": sample_content_v1(),
                "renderer_id": "fix-jlk-efficacy-docx-v1",
                "template_type": "INVALID_TEMPLATE_TYPE",
            },
        )
        self.assertEqual(resp.status_code, 400, msg=resp.text)
        body = resp.json()
        self.assertEqual(body["error"]["code"], "TEMPLATE_PREFLIGHT_FAILED")
        self.assertTrue(body["error"]["details"])
        self.assertTrue(any(item.get("code") == "TEMPLATE_TYPE_MISMATCH" for item in body["error"]["details"]))

    def test_render_happy_path_returns_valid_docx(self) -> None:
        content = sample_content_v1()
        errors = list(self.content_schema.iter_errors(content))
        self.assertEqual(errors, [], msg=[f"{list(e.absolute_path)}: {e.message}" for e in errors[:3]])

        resp = self.client.post(
            "/render",
            json={
                "content_v1": content,
                "renderer_id": "fix-jlk-efficacy-docx-v1",
                "template_type": "用药体验与疗效反馈",
                "output_filename": "test.docx",
            },
        )
        self.assertEqual(resp.status_code, 200, msg=resp.text)
        body = resp.json()
        self.assertIn("data", body)
        self.assertIn("docx_base64", body["data"])
        data = base64.b64decode(body["data"]["docx_base64"])

        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "out.docx"
            out.write_bytes(data)
            validation = validate_docx_output(out)
            self.assertEqual(validation["status"], "ok", msg=validation)


# ───────────────────────── Kangcai fixtures & tests ─────────────────────────


def kangcai_content_v1(sample_size: int = 941) -> dict:
    """Build a minimal valid Kangcai envelope (10 questions, sample=941).

    Matches what content-service produces for the failing production task
    described in the audit (10 questions, total 941 per question).
    """
    questions_per_dim = 5
    total_questions = 10
    dimensions = []
    for dim_idx in range(total_questions // questions_per_dim):
        dim_questions = []
        for q_offset in range(questions_per_dim):
            q_num = dim_idx * questions_per_dim + q_offset + 1
            dim_questions.append(
                {
                    "question_ref": f"q{q_num:02d}",
                    "source_number": q_num,
                    "display_number": q_offset + 1,
                    "analysis_title": f"题目{q_num}分析",
                    "question_text": f"问题{q_num}的描述文本？",
                    "table": {
                        "headers": ["分类", "评价标准", "患者人数", "占比"],
                        "rows": [
                            [f"选项A", f"选项A", str(int(sample_size * 0.5)), "50%"],
                            [f"选项B", f"选项B", str(int(sample_size * 0.3)), "30%"],
                            [f"选项C", f"选项C", str(sample_size - int(sample_size * 0.5) - int(sample_size * 0.3)), "20%"],
                        ],
                    },
                    "insights": [f"题目{q_num}的洞察文本，描述本题的分析结论。"],
                }
            )
        dimensions.append(
            {
                "dimension_ref": f"d{dim_idx + 1:02d}",
                "name": f"维度{dim_idx + 1}",
                "questions": dim_questions,
            }
        )

    return {
        "contract_version": "report-content-envelope-v1",
        "profile_id": "jiangsu-kangcai-patient-questionnaire",
        "profile_version": "1.0.0",
        "content_schema": "jiangsu-kangcai-content-v1",
        "meta": {
            "report_title": "心达康胶囊患者问卷调研报告",
            "product": "心达康胶囊",
            "region": "安徽省",
            "survey_period": "2026年5月1日——2026年5月31日",
            "survey_period_display": "2026年5月1日-5月31日",
            "sample_size": sample_size,
            "theme": "心达康胶囊患者用药体验调研",
            "service_provider": "江苏康彩",
            "template_type": "kangcai-patient-questionnaire",
        },
        "content": {
            "report_meta": {
                "theme": "心达康胶囊患者用药体验调研",
                "brand": "江苏康彩",
                "service_provider": "江苏康彩",
            },
            "overview": "本报告旨在分析心达康胶囊患者用药体验。",
            "background": [
                "本次调研覆盖安徽省，调研时间为2026年5月。",
                f"共收集有效问卷{sample_size}份。",
            ],
            "objectives": [
                "了解心达康胶囊患者用药体验和满意度。",
                "分析患者用药过程中的痛点和需求。",
            ],
            "dimensions": dimensions,
            "summary": {
                "overall": "综合分析患者用药体验整体表现良好。",
                "strengths": ["产品疗效认可度较高。", "安全性得到信任。"],
                "gaps": ["用药便利性有待提升。", "信息获取渠道不足。"],
                "recommendations": ["优化用药指导。", "加强患者教育。"],
                "outlook": ["持续关注患者需求。", "加强医患沟通。"],
            },
        },
        "quality": {
            "status": "passed",
            "errors": [],
            "warnings": [],
        },
    }


@unittest.skip("Phase 10: kangcai v1 renderer removed; use test_kangcai_v2.py for v2 tests")
class KangcaiRendererTest(unittest.TestCase):
    """End-to-end tests for the Kangcai renderer route."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def test_render_happy_path(self) -> None:
        """康彩 fixture（10题×941）/render 应返回 200 并包含正确数据。"""
        content = kangcai_content_v1(sample_size=941)
        resp = self.client.post(
            "/render",
            json={
                "content_v1": content,
                "renderer_id": "kangcai-docx-v1",
                "template_type": "kangcai-patient-questionnaire",
                "output_filename": "kangcai-test.docx",
            },
        )
        self.assertEqual(resp.status_code, 200, msg=resp.text)
        body = resp.json()
        data = base64.b64decode(body["data"]["docx_base64"])

        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "kangcai.docx"
            out.write_bytes(data)
            # Inspect the rendered docx contents.
            from docx import Document
            doc = Document(str(out))
            all_text = "\n".join(p.text for p in doc.paragraphs)
            for table in doc.tables:
                for row in table.rows:
                    for cell in row.cells:
                        for para in cell.paragraphs:
                            all_text += "\n" + para.text

            # Sample size and product must appear.
            self.assertIn("941", all_text)
            self.assertIn("心达康胶囊", all_text)
            self.assertIn("2026年5月1日-5月31日", all_text)

            # All 10 question analyses must be present.
            for q_num in range(1, 11):
                self.assertIn(f"题目{q_num}分析", all_text, msg=f"missing 题目{q_num}分析")

            # No leftover tokens or prototype markers.
            self.assertNotIn("{{", all_text)
            self.assertNotIn("__TPL_", all_text)
            self.assertNotIn("None", all_text)
            # Quick sanity: at least one data table per question.
            self.assertGreaterEqual(len(doc.tables), 10)

    def test_render_missing_sample_size_returns_validation_error(self) -> None:
        """康彩 envelope 缺失 sample_size 时返回 400 VALIDATION_ERROR，
        而不是 TEMPLATE_RENDER_FAILED 或 500。"""
        content = kangcai_content_v1()
        content["meta"]["sample_size"] = None
        resp = self.client.post(
            "/render",
            json={
                "content_v1": content,
                "renderer_id": "kangcai-docx-v1",
                "template_type": "kangcai-patient-questionnaire",
            },
        )
        self.assertEqual(resp.status_code, 400, msg=resp.text)
        body = resp.json()
        self.assertEqual(body["error"]["code"], "VALIDATION_ERROR")
        # Field path must be surfaced so the operator can find the missing field.
        details = body["error"].get("details", [])
        flat = " ".join(str(d) for d in details)
        self.assertIn("sample_size", flat)

    def test_render_missing_dimensions_returns_validation_error(self) -> None:
        """康彩 envelope 缺失 dimensions 时同样返回 VALIDATION_ERROR。"""
        content = kangcai_content_v1()
        content["content"]["dimensions"] = []
        resp = self.client.post(
            "/render",
            json={
                "content_v1": content,
                "renderer_id": "kangcai-docx-v1",
                "template_type": "kangcai-patient-questionnaire",
            },
        )
        self.assertEqual(resp.status_code, 400, msg=resp.text)
        body = resp.json()
        self.assertEqual(body["error"]["code"], "VALIDATION_ERROR")


class RendererRegistryTest(unittest.TestCase):
    """Ensure the registry differentiates renderer implementations."""

    @unittest.skip("Phase 10: kangcai-docx-v1 removed from registry")
    def test_two_renderer_ids_map_to_different_implementations(self) -> None:
        from scripts.renderer_registry import get_renderer

        legacy = get_renderer("fix-jlk-efficacy-docx-v1")
        kangcai = get_renderer("kangcai-docx-v1")

        # Each entry must have its own adapter and factory.
        self.assertIsNotNone(legacy.content_adapter)
        self.assertIsNotNone(legacy.renderer_factory)
        self.assertIsNotNone(kangcai.content_adapter)
        self.assertIsNotNone(kangcai.renderer_factory)

        # They must be distinct callables, not the same function.
        self.assertIsNot(legacy.content_adapter, kangcai.content_adapter)
        self.assertIsNot(legacy.renderer_factory, kangcai.renderer_factory)

        # Spot-check that Fix-JLK still uses the legacy renderer.
        from scripts.render_from_template import TemplateRenderer
        from scripts.kangcai_renderer import KangcaiRenderer
        legacy_instance = legacy.renderer_factory(
            legacy.template_docx_path,
            {"meta": {"product": "x"}},  # not actually rendered
        )
        self.assertIsInstance(legacy_instance, TemplateRenderer)

        kangcai_instance = kangcai.renderer_factory(
            kangcai.template_docx_path,
            {
                "meta": {
                    "product": "心达康胶囊",
                    "region": "安徽省",
                    "survey_period_display": "2026年5月",
                    "sample_size": 941,
                    "theme": "",
                    "service_provider": "江苏康彩",
                },
                "report_meta": {"theme": "", "brand": "江苏康彩", "service_provider": "江苏康彩"},
                "overview": "x",
                "background": ["x"],
                "objectives": ["x"],
                "dimensions": [],
                "summary": {
                    "overall": "x",
                    "strengths": ["x"],
                    "gaps": ["x"],
                    "recommendations": ["x"],
                    "outlook": ["x"],
                },
            },
        )
        self.assertIsInstance(kangcai_instance, KangcaiRenderer)

    def test_unknown_renderer_id_returns_validation_error(self) -> None:
        client = TestClient(app)
        resp = client.post(
            "/render",
            json={
                "content_v1": kangcai_content_v1(),
                "renderer_id": "unknown-renderer",
                "template_type": "kangcai-patient-questionnaire",
            },
        )
        self.assertEqual(resp.status_code, 400, msg=resp.text)
        self.assertEqual(resp.json()["error"]["code"], "VALIDATION_ERROR")


if __name__ == "__main__":
    unittest.main()

