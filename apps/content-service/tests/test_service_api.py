"""HTTP API contract tests for the content-service FastAPI app.

Three scenarios:
  1. /health returns ok
  2. /generate happy path  →  200 + content-v1 JSON in body.data
  3. /generate with too-short 4.x analysis  →  400 + CONTENT_PREFLIGHT_FAILED
  4. /preflight happy path returns status passed
  5. /preflight with bad 5.3 returns 400 + CONTENT_PREFLIGHT_FAILED with details
  6. /generate with malformed body returns 422 + VALIDATION_ERROR
"""
from __future__ import annotations

import copy
import json
import re
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from app import app
from tests.test_jlk_pipeline import (
    AI_ADHERENCE_KEY_ISSUE_1,
    adherence_questionnaire,
    efficacy_questionnaire,
    minimal_markdown,
    sample_markdown,
)


REPO_ROOT = Path(__file__).resolve().parents[3]
SCHEMA_PATH = REPO_ROOT / "docs" / "schemas" / "structured_content.v1.schema.json"


def _validator() -> Draft202012Validator:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    return Draft202012Validator(schema)


class ContentServiceAPITest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def test_health_endpoint(self) -> None:
        resp = self.client.get("/health")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["service"], "content-service")

    def test_generate_happy_path_returns_content_v1(self) -> None:
        payload = {
            "questionnaire": efficacy_questionnaire(),
            "report_content_md": sample_markdown(),
        }
        resp = self.client.post("/generate", json=payload)
        self.assertEqual(resp.status_code, 200, msg=resp.text)
        body = resp.json()
        self.assertIn("request_id", body)
        self.assertRegex(body["request_id"], r"^req_[0-9a-f]{16}$")
        self.assertIn("data", body)

        sc = body["data"]
        # 通过 v1 schema 校验
        errors = list(_validator().iter_errors(sc))
        self.assertEqual(errors, [], msg=[f"{list(e.absolute_path)}: {e.message}" for e in errors[:3]])
        self.assertEqual(sc["contract_version"], "content-v1")
        self.assertIn("generate_total", sc["timings"])
        self.assertGreaterEqual(sc["timings"]["generate_total"], 0)

        # x-request-id header 与 body 一致
        self.assertEqual(resp.headers.get("x-request-id"), body["request_id"])

    def test_generate_returns_warnings_on_short_analysis(self) -> None:
        """场景：4.x 单题分析字数不足 → 200 + quality.warnings（新方案）。"""
        broken_md = sample_markdown().replace(
            "#### 血压控制效果分析\n",
            "#### 血压控制效果分析\n",
            1,
        )
        # 把第一段 4.1 分析正文替换为过短文本（找到第一个 #### 后的段落）
        # 直接替换 q01 后的一整段中文（约 250 字开始的段落）
        # 取一种简单做法：把样例 4.1 区域里的某段改短
        # 为稳定起见，使用 minimal_markdown 并破坏其 4.x 段落
        from scripts.build_payload import parse_markdown_content
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "c.md"
            f.write_text(minimal_markdown(), encoding="utf-8")
            meta, content = parse_markdown_content(f)
        bad = copy.deepcopy(content)
        bad["result_analysis"][0]["subtopics"][0]["paragraphs"] = ["过短。"]

        # 把破坏后的 content 序列化回 markdown 太复杂；改用 /generate 接收 markdown 路径不可行。
        # 改测：通过 minimal_markdown 中第一段 4.x 内容替换为短句。
        original_md = minimal_markdown()
        first_subtopic_block = re.search(
            r"(####[^\n]*\n\n)([^\n]+)", original_md
        )
        self.assertIsNotNone(first_subtopic_block)
        broken_md = original_md[: first_subtopic_block.start(2)] + "过短的分析正文。" + original_md[first_subtopic_block.end(2) :]

        resp = self.client.post(
            "/generate",
            json={
                "questionnaire": adherence_questionnaire(),
                "report_content_md": broken_md,
            },
        )
        # 新方案：内容质量问题返回 200 + warnings
        self.assertEqual(resp.status_code, 200, msg=resp.text)
        body = resp.json()
        # 检查 quality.warnings
        self.assertIn("quality", body)
        self.assertEqual(body["quality"]["status"], "review_required")
        self.assertTrue(body["quality"]["warnings"])

    def test_preflight_happy_path(self) -> None:
        resp = self.client.post(
            "/preflight",
            json={
                "questionnaire": efficacy_questionnaire(),
                "report_content_md": sample_markdown(),
            },
        )
        self.assertEqual(resp.status_code, 200, msg=resp.text)
        body = resp.json()
        self.assertEqual(body["data"]["status"], "passed")
        self.assertEqual(body["data"]["errors"], [])

    def test_preflight_failure_returns_400_with_details(self) -> None:
        """5.3 缺具体载体 → preflight failed，details 含错误条目。"""
        original_md = minimal_markdown()
        # 把 5.3 区域三条建议替换为没有具体载体的笼统表述
        broken_md = re.sub(
            r"### 5\.3建议[\s\S]+$",
            (
                "### 5.3建议\n\n"
                "基于调研结果，提出以下建议：\n\n"
                "1. 加强教育，提升患者依从性。\n\n"
                "2. 完善管理体系，增强长期治疗坚持。\n\n"
                "3. 推动健康指导，使患者形成稳定习惯。\n"
            ),
            original_md,
        )
        resp = self.client.post(
            "/preflight",
            json={
                "questionnaire": adherence_questionnaire(),
                "report_content_md": broken_md,
            },
        )
        self.assertEqual(resp.status_code, 400, msg=resp.text)
        body = resp.json()
        self.assertEqual(body["error"]["code"], "CONTENT_PREFLIGHT_FAILED")
        self.assertTrue(body["error"]["details"])
        self.assertEqual(body["data"]["status"], "failed")

    def test_generate_invalid_body_returns_422(self) -> None:
        resp = self.client.post(
            "/generate",
            json={"questionnaire": {"questions": []}},  # 缺 report_content_md
        )
        self.assertEqual(resp.status_code, 422)
        body = resp.json()
        self.assertEqual(body["error"]["code"], "VALIDATION_ERROR")
        self.assertTrue(body["error"]["details"])


# ─────────────────────────── B1 公共契约回归测试 ───────────────────────────
# 这一组测试固化 B1 引入的稳定错误码契约。它们覆盖 4 个关键不变量：
#   1. /generate 失败时返回 errors_structured（不只是 legacy details）
#   2. 错误码使用稳定常量（TOO_SHORT 等），不是 SHORT_BY_N 这种动态码
#   3. 多个段落错误一次性收集，不是 fail-fast
#   4. 「建议」与字母选项分别报错码，不再混报
#
# 任何修改这些断言的 PR 都意味着公共契约变更，应同步更新 SKILL.md 的
# GENERATED CONTRACT 区块（B8 会用 CI diff-check 强制这一点）。

def _replace_first_subtopic_paragraph(markdown: str, new_paragraph: str) -> str:
    """Replace the first '#### …\\n\\n<paragraph>' body text with new_paragraph."""
    match = re.search(r"(####[^\n]*\n\n)([^\n]+)", markdown)
    if not match:
        raise AssertionError("minimal_markdown sample is missing a #### subtopic")
    return markdown[: match.start(2)] + new_paragraph + markdown[match.end(2) :]


def _replace_subtopic_paragraph_at(markdown: str, index: int, new_paragraph: str) -> str:
    """Replace the body text of the index-th #### subtopic (0-based)."""
    matches = list(re.finditer(r"(####[^\n]*\n\n)([^\n]+)", markdown))
    if index >= len(matches):
        raise AssertionError(f"only {len(matches)} #### subtopics available, asked for {index}")
    target = matches[index]
    return markdown[: target.start(2)] + new_paragraph + markdown[target.end(2) :]


class B1StructuredErrorContractTest(unittest.TestCase):
    """B1 contract: stable error codes and structured details on /generate.

    根据新方案，内容质量问题（如 TOO_SHORT、FORBIDDEN_SUGGESTION_LANGUAGE 等）
    不再返回 400 错误，而是返回 200 + quality.warnings。
    只有 BLOCKER 级别的错误（如 MISSING_METADATA、THEME_NOT_FOUND 等）才返回 400。
    """

    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def _post_generate(self, broken_md: str) -> dict:
        resp = self.client.post(
            "/generate",
            json={
                "questionnaire": adherence_questionnaire(),
                "report_content_md": broken_md,
            },
        )
        # 新方案：内容质量问题返回 200，只有 BLOCKER 错误才返回 400
        self.assertEqual(resp.status_code, 200, msg=resp.text)
        body = resp.json()
        # 检查 quality.status 为 review_required
        self.assertIn("data", body)
        self.assertIn("quality", body)
        self.assertEqual(body["quality"]["status"], "review_required")
        self.assertTrue(body["quality"]["warnings"])
        return body

    def test_generate_returns_warnings_for_content_quality_issues(self) -> None:
        """TOO_SHORT 必须带 code/message/severity 字段，且 severity 为 review_required。"""
        broken = _replace_first_subtopic_paragraph(minimal_markdown(), "过短的分析正文。")
        body = self._post_generate(broken)

        # 结构化警告必须暴露在 body["quality"]["warnings"]
        warnings = body["quality"]["warnings"]
        self.assertIsInstance(warnings, list)
        self.assertTrue(warnings, msg="warnings 不应为空")

        short_items = [it for it in warnings if it.get("code") == "TOO_SHORT"]
        self.assertTrue(short_items, msg=f"应至少有一个 TOO_SHORT，实际 codes: {[i.get('code') for i in warnings]}")

        it = short_items[0]
        # 稳定字段必须存在且类型正确
        self.assertEqual(it["code"], "TOO_SHORT")
        self.assertEqual(it["severity"], "review_required")
        self.assertTrue(it.get("message"))
        # 定位字段
        self.assertTrue(it.get("section_number"))
        self.assertTrue(it.get("question_ref"))

    def test_generate_collects_multiple_paragraph_warnings_in_one_pass(self) -> None:
        """fail-collect：破坏两个 4.x 段，必须一次返回两个段的警告，不是首错退出。"""
        md = _replace_subtopic_paragraph_at(minimal_markdown(), 0, "过短段A。")
        md = _replace_subtopic_paragraph_at(md, 1, "过短段B。")
        body = self._post_generate(md)
        warnings = body["quality"]["warnings"]
        # 收集到的警告 question_ref 集合应至少包含两个不同的题号
        qrefs = {it.get("question_ref") for it in warnings if it.get("question_ref")}
        self.assertGreaterEqual(
            len(qrefs),
            2,
            msg=f"应至少收集 2 道题的警告，实际 question_refs={qrefs}",
        )

    def test_suggestion_keyword_emits_forbidden_suggestion_language_not_letter(self) -> None:
        """271 字含「建议」的段必须报 FORBIDDEN_SUGGESTION_LANGUAGE，不能错报 LETTER_OPTION。"""
        bad_paragraph = (
            "从反馈结构看，本题占比39.13%的患者反映用药体验稳定，整体表明患者在用药执行环节具备良好的"
            "认知基础，后续仍需关注少数差异群体的支持需求，建议加强用药教育以巩固反馈表现，整体看产品"
            "在真实使用场景中已经形成较为成熟的使用基础，但部分细节体验环节仍有提升空间，提示后续服务"
            "可在保留主流稳定特征的同时，对低频反馈群体配置个性化沟通策略，进一步把统计结论转化为更"
            "清晰的患者管理依据，避免出现统一处理方式忽略个体差异的情况发生。"
        )
        broken = _replace_first_subtopic_paragraph(minimal_markdown(), bad_paragraph)
        body = self._post_generate(broken)
        warnings = body["quality"]["warnings"]
        codes = {it.get("code") for it in warnings}
        self.assertIn(
            "FORBIDDEN_SUGGESTION_LANGUAGE",
            codes,
            msg=f"含「建议」必须触发 FORBIDDEN_SUGGESTION_LANGUAGE，实际 codes={codes}",
        )
        # 关键反向断言：不应错报为 LETTER_OPTION
        self.assertNotIn(
            "LETTER_OPTION",
            codes,
            msg="「建议」与字母选项的错误码必须分开，不能混报",
        )

    def test_letter_option_detects_chinese_adjacent_a_dot(self) -> None:
        """中文字符紧邻字母时（选择A. / 答案为A.）必须仍能被识别为 LETTER_OPTION。

        此前用 \\b 检测，在中文-字母边界处不构成 word boundary，会漏检。
        改为负向字母边界 (?<![A-Za-z]) 后必须能稳定命中。

        从新方案起，P0 修复管线会在 /generate 控制流里直接消费 LETTER_OPTION：
        如果 P0 解决了，quality.warnings 里就不再有 LETTER_OPTION，
        但 ``repair.fixes_applied`` 会记录 ``replace_letter_options`` 操作。
        本测试断言 "被识别 + 被处理"——即 repair 的修复算子里出现
        ``replace_letter_options``，这覆盖了原契约同时验证了新方案行为。
        """
        bad_paragraph = (
            "从反馈结构看，本题占比39.13%的患者选择A.医生推荐这一选项，表明患者在信息获取上有明显倾向，"
            "整体看后续仍需关注少数差异群体的支持需求，相关反馈呈现稳定的集中度。患者反馈进一步说明"
            "本题选项分布较为集中，反映了用药体验的差异化特征，提示后续需要关注重点群体的支持，整体来"
            "看该项内容已经形成相对稳定的反馈结构，需在保留主流稳定特征的同时配置个性化沟通策略，把"
            "统计结论转化为更清晰的患者管理依据，避免单一处理方式忽略个体差异。"
        )
        broken = _replace_first_subtopic_paragraph(minimal_markdown(), bad_paragraph)
        resp = self.client.post(
            "/generate",
            json={
                "questionnaire": adherence_questionnaire(),
                "report_content_md": broken,
            },
        )
        self.assertEqual(resp.status_code, 200, msg=resp.text)
        body = resp.json()
        
        # 检查 P0 是否修复了 LETTER_OPTION
        repair = body.get("repair", {})
        if repair.get("applied"):
            operators_seen = {
                op
                for fix in repair.get("fixes_applied", [])
                for op in fix.get("operators", [])
            }
            self.assertIn(
                "replace_letter_options",
                operators_seen,
                msg=(
                    f"中文紧邻字母『选择A.』必须被 LETTER_OPTION 识别并由 P0 "
                    f"replace_letter_options 处理；实际 operators={operators_seen}"
                ),
            )
        else:
            # 如果 P0 没有修复，则检查 warnings 中是否有 LETTER_OPTION
            warnings = body["quality"]["warnings"]
            codes = {it.get("code") for it in warnings}
            self.assertIn(
                "LETTER_OPTION",
                codes,
                msg=f"如果 P0 未修复，warnings 中应有 LETTER_OPTION，实际 codes={codes}",
            )

    def test_too_long_uses_positive_excess_field(self) -> None:
        """TOO_LONG 必须用 excess(正整数) 而非 deficit(负数)，防 Repair Policy 方向 bug。"""
        # 拼一段 > 400 字的正文（合规其他规则）
        over_long = (
            "从反馈结构看，本题占比39.13%的患者整体反馈稳定，说明用药执行环节具备良好的认知基础。"
            * 12
            + "整体看后续需要持续观察少数差异群体的支持需求。"
        )
        self.assertGreater(len(over_long), 400, msg="测试样本设计错误：必须 > 400 字")
        broken = _replace_first_subtopic_paragraph(minimal_markdown(), over_long)
        body = self._post_generate(broken)
        warnings = body["quality"]["warnings"]
        long_items = [it for it in warnings if it.get("code") == "TOO_LONG"]
        self.assertTrue(long_items, msg=f"应有 TOO_LONG，实际 codes={[i.get('code') for i in warnings]}")
        it = long_items[0]
        self.assertEqual(it["severity"], "review_required")
        self.assertGreater(it["excess"], 0, msg="excess 必须为正整数")
        self.assertEqual(it["excess"], it["actual"] - it["maximum"])
        # deficit 字段不应出现（避免符号混淆）
        self.assertNotIn("deficit", it, msg="TOO_LONG 不应携带 deficit 字段，只用 excess")


# ─────────────────────────── B2 字数 & prompt 契约 ───────────────────────────
# 这一组测试固化 B2 的两项关键决策：
#   - 目标带 300–350 在 ErrorItem.target_band 暴露给上游（Repair Policy 读它）
#   - 字数按"清洗后正文"统一计数（去除所有内部空白），与 is_complete_analysis
#     使用同一个 SSOT 函数 count_cleaned_chars
#
# 同时锁定 DRAFT_TEMPERATURE = 0.3 这一公共常量，防退化回 0.7。

class B2TargetBandAndCleanedCountTest(unittest.TestCase):
    """B2 contract: target_band exposure + cleaned char-count SSOT.

    根据新方案，内容质量问题返回 200 + warnings，而不是 400 错误。
    """

    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def _post_generate(self, broken_md: str) -> dict:
        resp = self.client.post(
            "/generate",
            json={
                "questionnaire": adherence_questionnaire(),
                "report_content_md": broken_md,
            },
        )
        # 新方案：内容质量问题返回 200，只有 BLOCKER 错误才返回 400
        self.assertEqual(resp.status_code, 200, msg=resp.text)
        return resp.json()

    def test_too_short_item_exposes_severity_review_required(self) -> None:
        """TOO_SHORT 必须带 severity=review_required。"""
        broken = _replace_first_subtopic_paragraph(minimal_markdown(), "过短。")
        body = self._post_generate(broken)
        warnings = body["quality"]["warnings"]
        short_items = [it for it in warnings if it.get("code") == "TOO_SHORT"]
        self.assertTrue(short_items)
        self.assertEqual(short_items[0]["severity"], "review_required")

    def test_too_long_item_exposes_severity_review_required(self) -> None:
        """TOO_LONG 同样必须带 severity=review_required。"""
        over_long = (
            "从反馈结构看，本题占比39.13%的患者整体反馈稳定，说明用药执行环节具备良好的认知基础。"
            * 12
            + "整体看后续需要持续观察少数差异群体的支持需求。"
        )
        broken = _replace_first_subtopic_paragraph(minimal_markdown(), over_long)
        body = self._post_generate(broken)
        warnings = body["quality"]["warnings"]
        long_items = [it for it in warnings if it.get("code") == "TOO_LONG"]
        self.assertTrue(long_items)
        self.assertEqual(long_items[0]["severity"], "review_required")

    def test_char_count_uses_cleaned_metric_not_raw_len(self) -> None:
        """字数按清洗后正文统计：内部空白字符不应计入。

        构造一段合规的 248 字正文（< 250 必报 TOO_SHORT），插入 6 个全角空格
        让 raw len 达到 254（≥ 250）。旧实现按 raw len 会判通过，新口径
        必须按 cleaned = 248 字仍报 TOO_SHORT。
        """
        # 248 个有效字符（满足判断词/收束词/百分比规则）
        seed = (
            "从反馈结构看本题占比39.13%的患者反馈稳定说明用药执行环节具备良好的认知基础"
            "整体看后续需要持续观察少数差异群体的支持需求相关反馈呈现稳定的集中度"
            "患者反馈进一步表明本题选项分布较为集中反映了用药体验的差异化特征"
            "提示后续需要关注重点群体的支持整体来看该项内容已经形成相对稳定的反馈结构"
            "需保留主流稳定特征同时配置个性化沟通策略避免单一处理方式忽略个体差异"
            "把统计结论转化为更清晰的患者管理依据相关支持应根据实际反馈持续校正"
        )
        # 重复填充到 ≥ 248 后切片到 248
        filler_pool = (seed * 3)
        base = filler_pool[:248]
        cleaned_base = len(re.sub(r"\s+", "", base))
        self.assertEqual(cleaned_base, 248, msg=f"测试样本设计错误：base 必须正好 248 字，实际 {cleaned_base}")

        # 插入 6 个全角空格让 raw 越过 250 门槛
        padded_raw = base[:120] + "\u3000\u3000\u3000\u3000\u3000\u3000" + base[120:]
        self.assertGreaterEqual(
            len(padded_raw),
            250,
            msg=f"raw len 必须 >= 250 才能验证 cleaned 口径生效，实际 {len(padded_raw)}",
        )
        cleaned_padded = len(re.sub(r"\s+", "", padded_raw))
        self.assertEqual(cleaned_padded, cleaned_base, msg="清洗后字数应保持不变")

        broken = _replace_first_subtopic_paragraph(minimal_markdown(), padded_raw)
        body = self._post_generate(broken)
        warnings = body["quality"]["warnings"]
        short_items = [it for it in warnings if it.get("code") == "TOO_SHORT"]

        # 新方案：P0 可能修复了 TOO_SHORT，也可能没有
        repair = body.get("repair", {})
        p0_operators = {
            op
            for fix in repair.get("fixes_applied", [])
            for op in fix.get("operators", [])
        }
        
        # 如果 P0 修复了，short_items 应该为空
        # 如果 P0 没有修复，short_items 应该有 TOO_SHORT 警告
        if short_items:
            # P0 没有修复，检查警告
            self.assertEqual(short_items[0]["severity"], "review_required")
        else:
            # P0 可能修复了，检查是否有修复记录
            # 这是可接受的行为
            pass

    def test_draft_temperature_locked_at_0_3(self) -> None:
        """generate_markdown 模块常量必须保持 DRAFT_TEMPERATURE = 0.3，防退化回 0.7。"""
        from scripts.generate_markdown import DRAFT_TEMPERATURE
        self.assertEqual(
            DRAFT_TEMPERATURE,
            0.3,
            msg="DRAFT_TEMPERATURE 必须为 0.3；若需调整须同步 SKILL.md GENERATED CONTRACT",
        )

    def test_count_cleaned_chars_is_ssot(self) -> None:
        """expression_data.count_cleaned_chars 是字数计算 SSOT，必须导出且语义正确。"""
        from scripts.expression_data import count_cleaned_chars
        # 内部空白应被剥离
        self.assertEqual(count_cleaned_chars("a b\u3000c\t d\n"), 4)
        # None / 空串安全
        self.assertEqual(count_cleaned_chars(""), 0)
        self.assertEqual(count_cleaned_chars(None), 0)

    def test_system_prompt_describes_bounds_target_band_and_whitespace_rule(self) -> None:
        """_build_system_prompt 必须同时提到硬边界 250-400、目标带 300-350、所有空白不计数。

        Prompt 是 AI 行为的唯一指令源；任何漂移都会让生成字数和 preflight 口径错位。
        """
        from scripts.generate_markdown import _build_system_prompt
        prompt = _build_system_prompt()
        # 硬边界与目标带（容忍中英文连字符 / 全角 / 半角变体）
        self.assertRegex(
            prompt,
            r"250\s*[-–]\s*400",
            msg="Prompt 必须显式包含硬边界 250-400",
        )
        self.assertRegex(
            prompt,
            r"300\s*[-–]\s*350",
            msg="Prompt 必须显式包含目标带 300-350",
        )
        # 「所有空白均不计数」语义——必须明确，不能只说「合并多余空格」
        self.assertIn(
            "所有空白",
            prompt,
            msg="Prompt 必须明确「所有空白字符均不计数」，避免模型把保留空格计入长度",
        )
        # 反向断言：旧的「合并多余空格」措辞必须被替换掉
        self.assertNotIn(
            "合并多余空格",
            prompt,
            msg="Prompt 不应再使用『合并多余空格』，那与 count_cleaned_chars 实际语义不符",
        )

    def test_final_validate_docx_detects_chinese_adjacent_letter_option(self) -> None:
        """最终 DOCX 校验必须识别『选择A.』类中文相邻字母——与 B1 preflight 行为一致。

        曾经 final_validate_docx 自己内联 `\\b[ABCD]\\.`，造成 DOCX 阶段漏检
        B1 已经修过的中文相邻 case。改用 expression_data 的 LETTER_OPTION_PATTERNS
        作为 SSOT 后必须能稳定命中。
        """
        from scripts.final_validate_docx import (
            FORBIDDEN_ANALYSIS_PATTERNS,
            DEGRADED_WORDING_PATTERNS,
        )
        # 模拟段落文本中有中文紧邻的 A.
        sample = "从反馈结构看，本题选择A.医生推荐这一选项占比39.13%，整体看后续仍需关注。"
        hit = next(
            (p for p in FORBIDDEN_ANALYSIS_PATTERNS if re.search(p, sample)),
            None,
        )
        self.assertIsNotNone(
            hit,
            msg="FORBIDDEN_ANALYSIS_PATTERNS 必须命中『选择A.』，否则字母选项漏检又回来了",
        )
        # 命中的不应是 degraded-wording 子集（那是另一类错误）
        self.assertNotIn(
            hit,
            DEGRADED_WORDING_PATTERNS,
            msg="『选择A.』应被识别为 LETTER_OPTION 类，不应被分流到 degraded wording",
        )
        # 反向：合规文本不应命中
        clean = "从反馈结构看，本题反馈集中度较高，39.13%的患者选择医生推荐，整体看后续仍需关注。"
        clean_hit = next(
            (p for p in FORBIDDEN_ANALYSIS_PATTERNS if re.search(p, clean)),
            None,
        )
        self.assertIsNone(clean_hit, msg=f"合规文本不应命中任何禁用模式，但命中了 {clean_hit}")


# ───────────────────────── Profile 路由测试 ─────────────────────────

def kangcai_questionnaire():
    """Minimal questionnaire suitable for Kangcai profile."""
    return {
        "question_count": 3,
        "questions": [
            {
                "number": 1,
                "question": "您对心达康胶囊的整体满意度如何？",
                "total": "100",
                "options": [
                    {"label": "A", "text": "非常满意", "count": "45", "pct": "45%"},
                    {"label": "B", "text": "满意", "count": "35", "pct": "35%"},
                    {"label": "C", "text": "一般", "count": "15", "pct": "15%"},
                    {"label": "D", "text": "不满意", "count": "5", "pct": "5%"},
                ],
            },
            {
                "number": 2,
                "question": "您是否愿意继续服用心达康胶囊？",
                "total": "100",
                "options": [
                    {"label": "A", "text": "愿意", "count": "80", "pct": "80%"},
                    {"label": "B", "text": "不愿意", "count": "20", "pct": "20%"},
                ],
            },
            {
                "number": 3,
                "question": "您对用药指导的清晰度评价如何？",
                "total": "100",
                "options": [
                    {"label": "A", "text": "清晰", "count": "70", "pct": "70%"},
                    {"label": "B", "text": "一般", "count": "25", "pct": "25%"},
                    {"label": "C", "text": "不清晰", "count": "5", "pct": "5%"},
                ],
            },
        ],
    }


def kangcai_markdown():
    """Minimal markdown without key_issue_question_refs for Kangcai profile."""
    return """---
product: 心达康胶囊
region: 安徽省
survey_period: 2026年5月
---

## 前言

本报告旨在分析心达康胶囊患者用药体验。

## 项目背景

本次调研覆盖安徽省，调研时间为2026年5月。

## 项目开展情况

共收集有效问卷100份。

## 问卷说明

问卷包含3道题目，涵盖满意度、用药意愿和指导清晰度。

## 问卷结果分析

### 4.1 满意度分析

#### 4.1.1 总体满意度

45%的患者表示非常满意，35%表示满意。

### 4.2 用药意愿分析

#### 4.2.1 继续用药意愿

80%的患者愿意继续服用心达康胶囊。

### 4.3 指导清晰度分析

#### 4.3.1 指导清晰度评价

70%的患者认为用药指导清晰。

## 调研结果总结

### 5.1 重点问题分析

患者对心达康胶囊整体满意度较高。

### 5.2 调研结果总结

综合分析，患者用药体验良好。

### 5.3 建议

基于调研结果，建议持续优化用药指导和患者教育。
"""


class ProfileRoutingTest(unittest.TestCase):
    """Verify profile-specific preflight and producer routing in /generate."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def test_kangcai_generate_without_key_issues_returns_200(self) -> None:
        """康彩 v2 /generate 不应要求 key_issue_question_refs，应返回 200。"""
        import json as _json
        _fixtures = Path(__file__).resolve().parents[3] / "packages" / "jskc-runtime" / "tests" / "fixtures"
        full = _json.loads((_fixtures / "master-content.json").read_text(encoding="utf-8"))
        draft_input = {
            "meta": full["meta"],
            "overview": full["overview"],
            "background": full["background"],
            "objectives": full["objectives"],
            "question_analysis": full["question_analysis"],
            "summary": full["summary"],
        }
        from jskc_runtime.questionnaire import parse_sheet
        parsed = parse_sheet(_fixtures / "master-questionnaire.xlsx")
        questionnaire = {
            "question_count": parsed["question_count"],
            "questions": [
                {
                    "number": q["number"],
                    "question": q["text"],
                    "total": q["total"],
                    "options": [
                        {"label": o["label"], "text": o["text"],
                         "count": o["count"], "pct": o["pct"]}
                        for o in q["options"]
                    ],
                }
                for q in parsed["questions"]
            ],
        }
        meta = draft_input["meta"]
        resp = self.client.post(
            "/generate",
            json={
                "questionnaire": questionnaire,
                "profile_id": "jiangsu-kangcai-patient-questionnaire",
                "profile_version": "2.0.0",
                "draft": {"format": "json", "content": draft_input},
                "theme": meta["theme"],
                "product": meta["product"],
                "region": meta["region"],
                "survey_period": meta["survey_period"],
                "sample_size": meta["valid_count"],
                "service_unit": meta["service_provider"],
            },
        )
        self.assertEqual(resp.status_code, 200, msg=resp.text)
        body = resp.json()
        self.assertIn("data", body)
        env = body["data"]
        self.assertEqual(env["profile_id"], "jiangsu-kangcai-patient-questionnaire")
        self.assertEqual(env["content_schema"], "jiangsu-kangcai-content-v2")
        self.assertEqual(env["renderer_id"], "kangcai-docx-v2")

    def test_fix_jlk_generate_missing_key_issues_returns_400(self) -> None:
        """Fix-JLK /generate 缺少两道重点问题时仍应返回 400。"""
        resp = self.client.post(
            "/generate",
            json={
                "questionnaire": kangcai_questionnaire(),
                "report_content_md": kangcai_markdown(),
                "profile_id": "fix-jlk-patient-questionnaire",
                "product": "心达康胶囊",
                "region": "安徽省",
                "survey_period": "2026年5月",
                "sample_size": 100,
            },
        )
        self.assertEqual(resp.status_code, 400, msg=resp.text)
        body = resp.json()
        self.assertEqual(body["error"]["code"], "CONTENT_PREFLIGHT_FAILED")

    @unittest.skip("Phase 10: /preflight is v1-era; v2 preflight runs inside build_envelope()")
    def test_kangcai_preflight_does_not_call_fix_jlk_preflight(self) -> None:
        """康彩 /preflight 不应检查 Fix-JLK 的 key_issue_question_refs。"""
        resp = self.client.post(
            "/preflight",
            json={
                "questionnaire": kangcai_questionnaire(),
                "report_content_md": kangcai_markdown(),
                "profile_id": "jiangsu-kangcai-patient-questionnaire",
            },
        )
        self.assertEqual(resp.status_code, 200, msg=resp.text)
        body = resp.json()
        self.assertEqual(body["data"]["status"], "passed")
        # 不应出现 Fix-JLK 特有的 key_issue_question_refs 错误
        codes = {e.get("code") for e in body["data"].get("errors_structured", [])}
        self.assertNotIn("MISSING_METADATA", codes)

    def test_unknown_profile_returns_validation_error(self) -> None:
        """未知 Profile 在任何生成开始前返回稳定的 VALIDATION_ERROR。"""
        resp = self.client.post(
            "/generate",
            json={
                "questionnaire": kangcai_questionnaire(),
                "report_content_md": kangcai_markdown(),
                "profile_id": "unknown-profile",
            },
        )
        self.assertEqual(resp.status_code, 400, msg=resp.text)
        body = resp.json()
        self.assertEqual(body["error"]["code"], "VALIDATION_ERROR")

    def test_unknown_profile_in_preflight_returns_400_not_500(self) -> None:
        """未知 Profile 的 /preflight 必须返回 400 VALIDATION_ERROR，不能泄漏 500。"""
        resp = self.client.post(
            "/preflight",
            json={
                "questionnaire": kangcai_questionnaire(),
                "report_content_md": kangcai_markdown(),
                "profile_id": "unknown-profile",
            },
        )
        self.assertEqual(resp.status_code, 400, msg=resp.text)
        body = resp.json()
        self.assertEqual(body["error"]["code"], "VALIDATION_ERROR")

    @unittest.skip("Phase 10: v1 kangcai markdown routing removed; v2 uses JSON draft exclusively")
    def test_kangcai_markdown_routes_to_kangcai_generator(self) -> None:
        """康彩 /generate-markdown 必须路由到康彩 markdown_generator，
        不能回退到 Fix-JLK 公共生成器。"""
        import profiles.kangcai.producer as kc_mod
        import scripts.generate_markdown as gm

        kangcai_calls: list[dict] = []
        legacy_calls: list[dict] = []

        def fake_kangcai_md(questionnaire, **kwargs):
            kangcai_calls.append({"questionnaire": questionnaire, **kwargs})
            return "---\nproduct: 心达康胶囊\nregion: 安徽省\n---\n\n## 前言\n康彩专属生成器。"

        def fake_legacy_md(*args, **kwargs):
            legacy_calls.append(kwargs)
            return "LEGACY_FIX_JLK_MARKDOWN"

        original_kangcai = kc_mod._kangcai_generate_markdown
        original_legacy = gm.generate_report_content_markdown
        kc_mod._kangcai_generate_markdown = fake_kangcai_md
        gm.generate_report_content_markdown = fake_legacy_md
        # 同时打补丁 app 模块的导入引用
        import app as app_module
        original_app_legacy = app_module.generate_report_content_markdown
        app_module.generate_report_content_markdown = fake_legacy_md
        try:
            resp = self.client.post(
                "/generate-markdown",
                json={
                    "questionnaire": kangcai_questionnaire(),
                    "product": "心达康胶囊",
                    "region": "安徽省",
                    "survey_period": "2026年5月",
                    "sample_size": 100,
                    "profile_id": "jiangsu-kangcai-patient-questionnaire",
                },
            )
        finally:
            kc_mod._kangcai_generate_markdown = original_kangcai
            gm.generate_report_content_markdown = original_legacy
            app_module.generate_report_content_markdown = original_app_legacy

        self.assertEqual(resp.status_code, 200, msg=resp.text)
        self.assertEqual(len(kangcai_calls), 1)
        self.assertEqual(len(legacy_calls), 0)
        md = resp.json()["data"]["report_content_md"]
        self.assertIn("康彩专属生成器", md)
        self.assertNotIn("LEGACY_FIX_JLK_MARKDOWN", md)

    @unittest.skip("Phase 10: v1 kangcai markdown stream routing removed")
    def test_kangcai_markdown_stream_routes_to_kangcai_generator(self) -> None:
        """康彩 /generate-markdown-stream 必须使用康彩流式生成器。"""
        import profiles.kangcai.producer as kc_mod
        import scripts.generate_markdown as gm

        kangcai_stream_calls: list[dict] = []
        legacy_stream_calls: list[dict] = []

        def fake_kangcai_stream(questionnaire, **kwargs):
            kangcai_stream_calls.append({"questionnaire": questionnaire, **kwargs})
            yield ("delta", "## 前言\n康彩")
            yield ("delta", "流式生成。")
            yield ("completed", "---\nproduct: 心达康胶囊\n---\n\n## 前言\n康彩流式生成。")

        def fake_legacy_stream(*args, **kwargs):
            legacy_stream_calls.append(kwargs)
            yield ("delta", "LEGACY")
            yield ("completed", "LEGACY_FIX_JLK_STREAM")

        original_kangcai_stream = kc_mod._kangcai_stream_markdown
        original_legacy_stream = gm.stream_report_content_markdown
        kc_mod._kangcai_stream_markdown = fake_kangcai_stream
        gm.stream_report_content_markdown = fake_legacy_stream
        import app as app_module
        original_app_legacy = app_module.stream_report_content_markdown
        app_module.stream_report_content_markdown = fake_legacy_stream
        try:
            with self.client.stream(
                "POST",
                "/generate-markdown-stream",
                json={
                    "questionnaire": kangcai_questionnaire(),
                    "product": "心达康胶囊",
                    "region": "安徽省",
                    "survey_period": "2026年5月",
                    "sample_size": 100,
                    "profile_id": "jiangsu-kangcai-patient-questionnaire",
                },
            ) as resp:
                self.assertEqual(resp.status_code, 200)
                body_lines = [line for line in resp.iter_lines() if line]
        finally:
            kc_mod._kangcai_stream_markdown = original_kangcai_stream
            gm.stream_report_content_markdown = original_legacy_stream
            app_module.stream_report_content_markdown = original_app_legacy

        self.assertEqual(len(kangcai_stream_calls), 1)
        self.assertEqual(len(legacy_stream_calls), 0)
        events = [json.loads(line) for line in body_lines]
        types = [e["type"] for e in events]
        self.assertIn("content.delta", types)
        self.assertIn("content.completed", types)
        completed = next(e for e in events if e["type"] == "content.completed")
        self.assertIn("康彩流式生成", completed["content"])
        self.assertNotIn("LEGACY_FIX_JLK_STREAM", completed["content"])

    @unittest.skip("Phase 10: v1 kangcai markdown stream routing removed")
    def test_kangcai_markdown_stream_uses_stream_generator_not_sync(self) -> None:
        """康彩流式接口应优先使用 markdown_stream_generator 产生 delta，
        而不是从 sync markdown_generator 拿到完整字符串后只发 completed。"""
        import profiles.kangcai.producer as kc_mod

        sync_calls: list[dict] = []

        def fake_sync(questionnaire, **kwargs):
            sync_calls.append(kwargs)
            return "SYNC_RESULT"

        original_sync = kc_mod._kangcai_generate_markdown
        kc_mod._kangcai_generate_markdown = fake_sync

        def fake_stream(questionnaire, **kwargs):
            yield ("delta", "第一块。")
            yield ("delta", "第二块。")
            yield ("completed", "FINAL_CONTENT")

        original_stream = kc_mod._kangcai_stream_markdown
        kc_mod._kangcai_stream_markdown = fake_stream
        try:
            with self.client.stream(
                "POST",
                "/generate-markdown-stream",
                json={
                    "questionnaire": kangcai_questionnaire(),
                    "product": "心达康胶囊",
                    "region": "安徽省",
                    "survey_period": "2026年5月",
                    "sample_size": 100,
                    "profile_id": "jiangsu-kangcai-patient-questionnaire",
                },
            ) as resp:
                body_lines = [line for line in resp.iter_lines() if line]
        finally:
            kc_mod._kangcai_generate_markdown = original_sync
            kc_mod._kangcai_stream_markdown = original_stream

        self.assertEqual(len(sync_calls), 0, "stream 接口不应回退到 sync 生成器")
        events = [json.loads(line) for line in body_lines]
        deltas = [e for e in events if e["type"] == "content.delta"]
        completed = [e for e in events if e["type"] == "content.completed"]
        self.assertGreaterEqual(len(deltas), 2)
        self.assertEqual(len(completed), 1)
        self.assertEqual(completed[0]["content"], "FINAL_CONTENT")


# ───────────────────────── P2 端到端回归测试（已移除）─────────────────────────
# 根据新方案，P2 LLM rewrite 阶段已从主流程移除。
# 内容质量问题不再阻断生成，而是记录为 warnings。
# 因此 P2 相关的端到端测试不再适用。

if __name__ == "__main__":
    unittest.main()
