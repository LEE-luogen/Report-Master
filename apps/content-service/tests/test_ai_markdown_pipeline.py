"""端到端测试：AI markdown → /generate → structured_content.v1.json

测试目标：验证新的两步流程正确工作，替代旧的 /generate-from-questionnaire 程序化模式。

测试数据：壮骨止痛胶囊 / 北京市 / 壮骨止痛胶囊药品认知度调研（患者）
数据来源：01-2.问卷选项统计-壮骨认知患者-北京.xlsx

运行方式：
    cd apps/content-service
    python -m pytest tests/test_ai_markdown_pipeline.py -x -v

注意事项：
    - 需要 OPENAI_API_KEY 环境变量（或使用默认的 DeepSeek 配置）
    - 测试会实际调用 AI API，可能需要 30-60 秒
    - 如果 AI 服务不可用，测试会跳过
"""
from __future__ import annotations

import json
import os
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import app

REPO_ROOT = Path(__file__).resolve()
# 向上查找 AGENTS.md 定位仓库根目录，不依赖固定层级
while not (REPO_ROOT / "AGENTS.md").exists():
    parent = REPO_ROOT.parent
    if parent == REPO_ROOT:
        raise FileNotFoundError("AGENTS.md not found — cannot locate repository root")
    REPO_ROOT = parent
SCHEMA_PATH = REPO_ROOT / "docs" / "schemas" / "structured_content.v1.schema.json"

# 真实 AI 测试需要显式启用，避免 CI 中因 AI 输出不确定性导致 flaky 失败
RUN_REAL_AI_TESTS = os.environ.get("RUN_REAL_AI_TESTS", "").strip().lower() in {"1", "true", "yes", "on"}


def _validator() -> Draft202012Validator:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    return Draft202012Validator(schema)


# ── 测试用问卷数据 ──────────────────────────────────────────────────────────
# 来源：壮骨认知患者-北京.xlsx 的解析结果
# 包含 10 道题，4 个维度

ZHUANGGU_QUESTIONNAIRE = {
    "meta": {
        "title": "壮骨止痛胶囊药品认知度调研（患者）",
        "source_file": "01-2.问卷选项统计-壮骨认知患者-北京.xlsx",
    },
    "questions": [
        {
            "number": "1",
            "question": "您最初是通过什么途径了解到壮骨止痛胶囊的？",
            "total": 969,
            "options": [
                {"label": "A", "text": "医生推荐", "count": 482, "pct": "49.74%"},
                {"label": "B", "text": "药店推荐", "count": 198, "pct": "20.43%"},
                {"label": "C", "text": "亲友介绍", "count": 156, "pct": "16.10%"},
                {"label": "D", "text": "网络广告", "count": 88, "pct": "9.08%"},
                {"label": "E", "text": "其他", "count": 45, "pct": "4.64%"},
            ],
        },
        {
            "number": "2",
            "question": "您对壮骨止痛胶囊的主治功能了解程度如何？",
            "total": 969,
            "options": [
                {"label": "A", "text": "非常了解", "count": 312, "pct": "32.20%"},
                {"label": "B", "text": "比较了解", "count": 389, "pct": "40.14%"},
                {"label": "C", "text": "一般了解", "count": 186, "pct": "19.20%"},
                {"label": "D", "text": "不太了解", "count": 82, "pct": "8.46%"},
            ],
        },
        {
            "number": "3",
            "question": "您在使用壮骨止痛胶囊前是否咨询过医生？",
            "total": 969,
            "options": [
                {"label": "A", "text": "是", "count": 623, "pct": "64.29%"},
                {"label": "B", "text": "否", "count": 346, "pct": "35.71%"},
            ],
        },
        {
            "number": "4",
            "question": "您使用壮骨止痛胶囊的主要原因是什么？",
            "total": 969,
            "options": [
                {"label": "A", "text": "骨质疏松", "count": 398, "pct": "41.07%"},
                {"label": "B", "text": "关节疼痛", "count": 312, "pct": "32.20%"},
                {"label": "C", "text": "腰腿疼痛", "count": 186, "pct": "19.20%"},
                {"label": "D", "text": "其他", "count": 73, "pct": "7.53%"},
            ],
        },
        {
            "number": "5",
            "question": "您使用壮骨止痛胶囊多长时间了？",
            "total": 969,
            "options": [
                {"label": "A", "text": "1个月以内", "count": 156, "pct": "16.10%"},
                {"label": "B", "text": "1-3个月", "count": 289, "pct": "29.82%"},
                {"label": "C", "text": "3-6个月", "count": 312, "pct": "32.20%"},
                {"label": "D", "text": "6个月以上", "count": 212, "pct": "21.88%"},
            ],
        },
        {
            "number": "6",
            "question": "您对壮骨止痛胶囊的疗效满意程度如何？",
            "total": 969,
            "options": [
                {"label": "A", "text": "非常满意", "count": 298, "pct": "30.75%"},
                {"label": "B", "text": "比较满意", "count": 389, "pct": "40.14%"},
                {"label": "C", "text": "一般", "count": 198, "pct": "20.43%"},
                {"label": "D", "text": "不太满意", "count": 84, "pct": "8.67%"},
            ],
        },
        {
            "number": "7",
            "question": "您在使用壮骨止痛胶囊期间是否出现过不良反应？",
            "total": 969,
            "options": [
                {"label": "A", "text": "是", "count": 142, "pct": "14.65%"},
                {"label": "B", "text": "否", "count": 827, "pct": "85.35%"},
            ],
        },
        {
            "number": "8",
            "question": "您获取壮骨止痛胶囊相关信息的主要渠道是什么？",
            "total": 969,
            "options": [
                {"label": "A", "text": "医生/药师", "count": 456, "pct": "47.06%"},
                {"label": "B", "text": "药品说明书", "count": 234, "pct": "24.15%"},
                {"label": "C", "text": "网络搜索", "count": 178, "pct": "18.37%"},
                {"label": "D", "text": "亲友推荐", "count": 101, "pct": "10.42%"},
            ],
        },
        {
            "number": "9",
            "question": "您对壮骨止痛胶囊的价格接受程度如何？",
            "total": 969,
            "options": [
                {"label": "A", "text": "完全能接受", "count": 267, "pct": "27.55%"},
                {"label": "B", "text": "基本能接受", "count": 398, "pct": "41.07%"},
                {"label": "C", "text": "一般", "count": 198, "pct": "20.43%"},
                {"label": "D", "text": "不太能接受", "count": 106, "pct": "10.94%"},
            ],
        },
        {
            "number": "10",
            "question": "您是否愿意继续使用壮骨止痛胶囊？",
            "total": 969,
            "options": [
                {"label": "A", "text": "非常愿意", "count": 356, "pct": "36.74%"},
                {"label": "B", "text": "比较愿意", "count": 389, "pct": "40.14%"},
                {"label": "C", "text": "一般", "count": 156, "pct": "16.10%"},
                {"label": "D", "text": "不太愿意", "count": 68, "pct": "7.02%"},
            ],
        },
    ],
}

ZHUANGGU_METADATA = {
    "product": "壮骨止痛胶囊",
    "region": "北京市",
    "theme": "壮骨止痛胶囊药品认知度调研（患者）",
    "survey_period": "2026/06/01 至 2026/06/30",
    "sample_size": 969,
    "service_unit": "北京玖麟空科技有限公司",
    "key_issue_question_refs": ["q01", "q02"],
}


# ── 禁止出现的程序化固定句式 ────────────────────────────────────────────────

FORBIDDEN_PROGRAMMATIC_PHRASES = [
    "呈现出较明确的反馈集中趋势",
    "该环节已经成为影响",
    "更适合作为后续患者教育和随访沟通的重点切入点",
]

# ── 壮骨止痛胶囊报告中不应出现的词汇（来自其他品种） ──────────────────────

FORBIDDEN_CROSS_PRODUCT_WORDS = [
    "高血压",
    "血压",
    "厄贝沙坦",
    "氢氯噻嗪",
]


@unittest.skipUnless(RUN_REAL_AI_TESTS, "需要 RUN_REAL_AI_TESTS=1 显式启用真实 AI 测试")
class TestAIMarkdownPipeline(unittest.TestCase):
    """测试 AI markdown 两步流程：/generate-markdown → /generate"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)
        cls.markdown: str | None = None
        cls.structured_content: dict | None = None

    def test_01_generate_markdown_endpoint(self) -> None:
        """Step 1: 调用 /generate-markdown 生成 AI markdown"""
        resp = self.client.post(
            "/generate-markdown",
            json={
                "questionnaire": ZHUANGGU_QUESTIONNAIRE,
                **ZHUANGGU_METADATA,
            },
        )
        self.assertEqual(resp.status_code, 200, msg=f"生成失败: {resp.text}")
        body = resp.json()
        self.assertIn("data", body)
        self.assertIn("report_content_md", body["data"])

        markdown = body["data"]["report_content_md"]
        self.__class__.markdown = markdown

        # 验证 front matter 存在
        self.assertTrue(markdown.startswith("---"), "markdown 应以 --- 开头")
        self.assertIn("product: 壮骨止痛胶囊", markdown)
        self.assertIn("region: 北京市", markdown)
        self.assertIn("theme:", markdown)

        # 验证必需章节存在
        required_sections = [
            "## 前言",
            "## 项目背景",
            "## 问卷结果分析",
            "## 调研结果",
            "### 5.1 问卷重点问题分析",
            "### 5.2 调研结果总结",
            "### 5.3 建议",
        ]
        for section in required_sections:
            self.assertIn(section, markdown, f"缺少必需章节: {section}")

        # 验证 4.x 维度章节存在
        self.assertRegex(markdown, r"### 4\.\d+", "应包含 4.x 维度章节")

        # 验证 #### 单题小标题存在
        self.assertRegex(markdown, r"####\s+\S+", "应包含 #### 单题小标题")

        # 验证没有程序化固定句式
        for phrase in FORBIDDEN_PROGRAMMATIC_PHRASES:
            self.assertNotIn(phrase, markdown, f"包含禁止的程序化句式: {phrase}")

        # 验证没有跨品种词汇
        for word in FORBIDDEN_CROSS_PRODUCT_WORDS:
            self.assertNotIn(word, markdown, f"包含不应出现的跨品种词汇: {word}")

    def test_02_generate_structured_content(self) -> None:
        """Step 2: 调用 /generate 用 AI markdown 构建 structured_content"""
        if self.__class__.markdown is None:
            self.skipTest("Step 1 未成功，跳过")

        resp = self.client.post(
            "/generate",
            json={
                "questionnaire": ZHUANGGU_QUESTIONNAIRE,
                "report_content_md": self.__class__.markdown,
                **ZHUANGGU_METADATA,
            },
        )
        self.assertEqual(resp.status_code, 200, msg=f"生成失败: {resp.text}")
        body = resp.json()
        self.assertIn("data", body)

        sc = body["data"]
        self.__class__.structured_content = sc

        # 验证 contract_version
        self.assertEqual(sc["contract_version"], "content-v1")

        # quality 现在位于 body 顶层，不在 data 内部
        quality = body.get("quality", {})
        self.assertIn(quality.get("status"), ("passed", "review_required"),
                       f"质量状态异常: {quality}")

        # 验证没有 PROGRAMMATIC_MODE 警告
        warnings = quality.get("warnings", [])
        programmatic_warnings = [
            w for w in warnings
            if isinstance(w, dict) and w.get("code") == "PROGRAMMATIC_MODE"
        ]
        self.assertEqual(
            len(programmatic_warnings), 0,
            f"不应出现 PROGRAMMATIC_MODE 警告: {programmatic_warnings}",
        )

    def test_03_structured_content_schema(self) -> None:
        """验证 structured_content 符合 v1 schema"""
        if self.__class__.structured_content is None:
            self.skipTest("Step 2 未成功，跳过")

        sc = self.__class__.structured_content
        errors = list(_validator().iter_errors(sc))
        self.assertEqual(
            errors, [],
            msg=f"Schema 校验失败: {[f'{list(e.absolute_path)}: {e.message}' for e in errors[:5]]}",
        )

    def test_04_no_forbidden_content(self) -> None:
        """验证 structured_content 中没有禁止内容"""
        if self.__class__.structured_content is None:
            self.skipTest("Step 2 未成功，跳过")

        sc_str = json.dumps(self.__class__.structured_content, ensure_ascii=False)

        # 没有 PROGRAMMATIC_MODE
        self.assertNotIn("PROGRAMMATIC_MODE", sc_str)

        # 没有跨品种词汇
        for word in FORBIDDEN_CROSS_PRODUCT_WORDS:
            self.assertNotIn(word, sc_str, f"structured_content 中包含禁止词汇: {word}")

        # 没有程序化固定句式
        for phrase in FORBIDDEN_PROGRAMMATIC_PHRASES:
            self.assertNotIn(phrase, sc_str, f"structured_content 中包含程序化句式: {phrase}")

    def test_05_meta_fields(self) -> None:
        """验证 meta 字段正确填充"""
        if self.__class__.structured_content is None:
            self.skipTest("Step 2 未成功，跳过")

        meta = self.__class__.structured_content.get("meta", {})
        self.assertEqual(meta.get("product"), "壮骨止痛胶囊")
        self.assertEqual(meta.get("region"), "北京市")
        self.assertIsNotNone(meta.get("survey_period"))
        self.assertIsNotNone(meta.get("sample_size"))
        self.assertIsNotNone(meta.get("service_unit"))

    def test_06_sections_structure(self) -> None:
        """验证 sections 结构完整"""
        if self.__class__.structured_content is None:
            self.skipTest("Step 2 未成功，跳过")

        sections = self.__class__.structured_content.get("sections", {})

        # 前言
        preface = sections.get("preface", {})
        self.assertIn("content", preface)
        self.assertIsInstance(preface["content"], list)

        # 项目背景
        project_bg = sections.get("project_background", {})
        self.assertIn("content", project_bg)

        # 问卷结果分析
        result_analysis = sections.get("result_analysis", {})
        self.assertIn("dimensions", result_analysis)
        self.assertIsInstance(result_analysis["dimensions"], list)
        self.assertGreater(len(result_analysis["dimensions"]), 0)

        # 调研结果
        summary = sections.get("summary", {})
        self.assertIn("key_issue_items", summary)
        self.assertIn("overall_analysis", summary)
        self.assertIn("recommendations", summary)

    def test_07_recommendations_format(self) -> None:
        """验证 5.3 建议格式：导语 + 3-5 条编号建议（对齐 QUALITY_RANGES[\"recommendations_count\"] = (3, 5)）"""
        if self.__class__.structured_content is None:
            self.skipTest("Step 2 未成功，跳过")

        recommendations = self.__class__.structured_content.get("sections", {}).get(
            "summary", {}
        ).get("recommendations", [])

        self.assertIsInstance(recommendations, list)
        self.assertGreaterEqual(len(recommendations), 3, "建议至少 3 条")
        self.assertLessEqual(len(recommendations), 5, "建议最多 5 条")

        # 每条建议应该有具体内容
        for i, rec in enumerate(recommendations):
            self.assertIsInstance(rec, str, f"建议 {i+1} 应该是字符串")
            self.assertGreater(len(rec), 20, f"建议 {i+1} 内容过短")

    def test_08_dimensions_have_analysis(self) -> None:
        """验证每个维度下的题目都有分析正文"""
        if self.__class__.structured_content is None:
            self.skipTest("Step 2 未成功，跳过")

        dimensions = self.__class__.structured_content.get("sections", {}).get(
            "result_analysis", {}
        ).get("dimensions", [])

        for dim in dimensions:
            dim_title = dim.get("title", "")
            items = dim.get("items", [])
            self.assertGreater(len(items), 0, f"维度 '{dim_title}' 没有题目")

            for item in items:
                subtitle = item.get("subtitle", "")
                analysis = item.get("analysis", "")
                self.assertGreater(
                    len(analysis), 100,
                    f"维度 '{dim_title}' 题目 '{subtitle}' 分析正文过短: {len(analysis)} 字符",
                )

    def test_09_key_issue_items(self) -> None:
        """验证重点问题项目存在且格式正确"""
        if self.__class__.structured_content is None:
            self.skipTest("Step 2 未成功，跳过")

        key_issues = self.__class__.structured_content.get("sections", {}).get(
            "summary", {}
        ).get("key_issue_items", [])

        self.assertGreaterEqual(len(key_issues), 1, "至少有一个重点问题")

        for ki in key_issues:
            self.assertIn("question_ref", ki)
            self.assertIn("heading", ki)
            self.assertIn("chart_title", ki)
            self.assertIn("categories", ki)
            self.assertIn("values", ki)
            self.assertIsInstance(ki["categories"], list)
            self.assertGreater(len(ki["categories"]), 0)
            self.assertIsInstance(ki["values"], list)
            self.assertGreater(len(ki["values"]), 0)


if __name__ == "__main__":
    unittest.main()
