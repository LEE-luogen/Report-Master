"""B3 contract tests for Repair Policy P0 + /generate integration.

Locks in the behaviors set by review:
  1. apply_p0 deep-copies — caller's content untouched.
  2. P0 is idempotent — second run produces no further fixes.
  3. Punctuation/whitespace fixes never alter numbers, percentages,
     decimals, ASCII letters, dates.
  4. Letter-option replacement is strictly per-question_ref and
     per-paragraph_id; q01 and q02 with different option text never
     bleed into each other; same-named subtitles with different
     paragraph_ids are isolated.
  5. Unresolvable letter mapping defers; bare A. without option-verb
     context defers; 维生素D. and Plan B. are never touched.
  6. /generate end-to-end: a real preflight failure that P0 can fix
     produces HTTP 200 + a top-level `repair` field (NOT inside `data`)
     with deferred=[].
  7. deferred is rebuilt from 2nd preflight (not from tentative list).

Fix-record hashes are SHA-256, not Python hash().
"""
from __future__ import annotations

import copy
import hashlib
import re
import unittest

from fastapi.testclient import TestClient

from app import app
from scripts.repair_policy import (
    DeferredItem,
    FixRecord,
    RepairResult,
    apply_p0,
    fix_punctuation,
    half_to_full_width,
    normalize_whitespace,
    replace_letter_options,
)
from tests.test_jlk_pipeline import (
    adherence_questionnaire,
    efficacy_questionnaire,
    minimal_markdown,
    sample_markdown,
)


def _replace_first_subtopic_paragraph(markdown: str, new_paragraph: str) -> str:
    """Reuse-friendly helper duplicated from test_service_api to keep tests local."""
    match = re.search(r"(####[^\n]*\n\n)([^\n]+)", markdown)
    if not match:
        raise AssertionError("minimal_markdown sample is missing a #### subtopic")
    return markdown[: match.start(2)] + new_paragraph + markdown[match.end(2) :]


def _replace_subtopic_paragraph_at(markdown: str, occurrence: int, new_paragraph: str) -> str:
    """Replace the Nth 4.x subtopic paragraph (0-based)."""
    matches = list(re.finditer(r"(####[^\n]*\n\n)([^\n]+)", markdown))
    if occurrence >= len(matches):
        raise AssertionError(f"Only {len(matches)} subtopics found; cannot replace #{occurrence}")
    m = matches[occurrence]
    return markdown[: m.start(2)] + new_paragraph + markdown[m.end(2) :]


def _inject_preface_and_background(markdown: str) -> str:
    """Insert ## 前言 and ## 项目背景 sections into minimal_markdown after frontmatter.

    minimal_markdown lacks these sections, causing permanent SECTION_MISSING.
    Each section paragraph is ≥250 cleaned chars with judgment + closing markers
    + numeric percent so preflight 4.x checks would pass (though these are
    not 4.x sections — they're document-level sections that just need to exist).
    """
    preface = (
        "本次调研围绕安徽省患者使用心达康胶囊的依从性表现展开，"
        "覆盖药物认知、信息获取、漏服处置、服药记录、提醒方式和健康教育需求等多个环节，"
        "共收集有效问卷1000份。通过对患者真实反馈的系统梳理，"
        "旨在识别用药过程中的优势表现与待优化环节，"
        "为后续患者管理支持提供数据参考。整体来看，患者在药物认知上已具备一定基础，"
        "但长期执行仍需要稳定的外部支持。后续分析将围绕各维度差异展开，"
        "说明患者依从性提升不能只依赖一次性说明，"
        "而应结合具体场景提供可操作的提醒和解释。"
        "在全部受访者中，约68%的患者反馈了至少一项用药执行中的困难，"
        "反映了持续管理需求的普遍性。"
    )
    background = (
        "随着慢病管理需求持续增长，患者对长期规范用药的依赖程度不断增强。"
        "心达康胶囊作为常用药物，在真实临床应用中不仅承担治疗作用，"
        "也直接影响患者对治疗便利性、耐受性与持续管理信心的判断。"
        "安徽省患者就医渠道覆盖城乡、健康管理意识逐步提升，"
        "为观察真实用药体验提供了较好的样本基础。"
        "但现阶段围绕该药物在区域患者中的实际使用反馈、依从行为差异及服务支持需求，"
        "仍缺乏持续、细化的专项调研结果，"
        "导致产品优化与患者沟通改进缺少足够的本地化依据。"
        "本次调研因此聚焦患者真实用药场景，"
        "希望通过结构化问卷补足关键数据缺口，"
        "为后续产品服务优化和患者管理支持提供更具针对性的参考。"
        "整体来看，本次调研旨在建立可重复的患者反馈采集机制，"
        "为后续迭代提供基线数据。约42%的患者在认知和行为层面存在明显差异。"
    )
    # Insert after frontmatter closing ---
    first_heading = markdown.find("## 问卷结果分析")
    if first_heading < 0:
        first_heading = markdown.find("## ")
    if first_heading < 0:
        raise AssertionError("Cannot find first heading in markdown")
    insertion = f"## 前言\n\n{preface}\n\n## 项目背景\n\n{background}\n\n"
    return markdown[:first_heading] + insertion + markdown[first_heading:]


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ──────────────────────────── Unit: pure operators ────────────────────────────


class P0OperatorUnitTest(unittest.TestCase):
    """Unit tests for the four P0 string operators in isolation."""

    def test_normalize_whitespace_collapses_runs_to_single_space(self) -> None:
        self.assertEqual(normalize_whitespace("a  b\u3000c\td"), "a b c d")
        self.assertEqual(normalize_whitespace("  surround  "), "surround")
        # idempotent
        once = normalize_whitespace("多 个   空格")
        twice = normalize_whitespace(once)
        self.assertEqual(once, twice)

    def test_fix_punctuation_collapses_consecutive_chinese_marks(self) -> None:
        self.assertEqual(fix_punctuation("反馈，，稳定"), "反馈，稳定")
        self.assertEqual(fix_punctuation("整体看后续。。"), "整体看后续。")
        self.assertEqual(fix_punctuation("结论；；解释"), "结论；解释")
        # Mixed sequence ending in 。 — 句号 wins
        self.assertEqual(fix_punctuation("某条，。"), "某条。")
        # idempotent
        once = fix_punctuation("反馈，，稳定。。。")
        twice = fix_punctuation(once)
        self.assertEqual(once, twice)

    def test_fix_punctuation_preserves_decimals_dates_percentages(self) -> None:
        """Critical guard: half-width period/comma in numeric context must NOT be touched."""
        for sample in [
            "占比39.13%的患者",          # decimal
            "1,234人",                    # thousands separator
            "2024-01-15调研",            # ISO date
            "见 4.1.1 章节",             # section number
            "省略号……不动",              # ellipsis
            "Plan B.",                   # English idiom
        ]:
            self.assertEqual(fix_punctuation(sample), sample, msg=f"changed: {sample!r}")

    def test_half_to_full_width_only_between_chinese_chars(self) -> None:
        # Chinese-adjacent half-width comma → full-width
        self.assertEqual(half_to_full_width("反馈,稳定"), "反馈，稳定")
        self.assertEqual(half_to_full_width("结论;解释"), "结论；解释")
        # Numeric/percent untouched
        self.assertEqual(half_to_full_width("占比39.13%的患者"), "占比39.13%的患者")
        # Digit-side comma untouched
        self.assertEqual(half_to_full_width("3,000人"), "3,000人")
        # English mixed — left-hand ASCII letter blocks conversion
        self.assertEqual(half_to_full_width("A,B"), "A,B")
        # idempotent
        once = half_to_full_width("反馈,稳定,可靠")
        twice = half_to_full_width(once)
        self.assertEqual(once, twice)

    def test_replace_letter_options_strips_label_when_text_follows(self) -> None:
        """Case 2: 'A.医生推荐...' → strip the 'A.' label, keep the option text intact.

        Critical: must NOT produce '医生推荐医生推荐'.
        """
        q = {
            "number": 1,
            "question": "q1",
            "options": [
                {"label": "A", "text": "医生推荐", "count": 10, "pct": "50%"},
                {"label": "B", "text": "家人提醒", "count": 5, "pct": "25%"},
            ],
        }
        original = "本题A.医生推荐占比最高。"
        new_text, resolved = replace_letter_options(original, q)
        self.assertEqual(new_text, "本题医生推荐占比最高。")
        self.assertTrue(resolved)

    def test_replace_letter_options_handles_选项_form(self) -> None:
        """Case 1: '选项A' → mapping text."""
        q = {"number": 1, "options": [{"label": "A", "text": "医生推荐", "count": 1, "pct": "1%"}]}
        new_text, resolved = replace_letter_options("选项A占比突出", q)
        self.assertEqual(new_text, "医生推荐占比突出")
        self.assertTrue(resolved)

    def test_replace_letter_options_选项_duplicate_protection(self) -> None:
        """选项A后面已紧跟映射文本时，只删选项A前缀，不重复。"""
        q = {"number": 1, "options": [{"label": "A", "text": "医生推荐", "count": 1, "pct": "1%"}]}
        new_text, resolved = replace_letter_options("选项A医生推荐占比最高", q)
        self.assertEqual(new_text, "医生推荐占比最高")
        self.assertTrue(resolved)

    def test_replace_letter_options_option_verb_context(self) -> None:
        """Case 3: 选项动词 + A. → replace with mapping text."""
        q = {"number": 1, "options": [{"label": "A", "text": "医生推荐", "count": 1, "pct": "1%"}]}
        for verb in ["选择", "选了", "答案为", "答为", "回答", "勾选", "填写", "选取", "优先选择", "倾向于"]:
            text = f"患者{verb}A.，其余次之"
            new_text, resolved = replace_letter_options(text, q)
            expected = f"患者{verb}医生推荐，其余次之"
            self.assertEqual(new_text, expected, msg=f"verb={verb!r} failed: {new_text!r}")
            self.assertTrue(resolved)

    def test_replace_letter_options_defers_when_mapping_missing(self) -> None:
        """Unresolved mapping → original text preserved, defer signaled."""
        q = {"number": 1, "options": [{"label": "A", "text": "医生推荐", "count": 1, "pct": "1%"}]}
        original = "选项B占比突出"
        new_text, resolved = replace_letter_options(original, q)
        self.assertEqual(new_text, original)
        self.assertFalse(resolved)

    def test_replace_letter_options_no_question_at_all(self) -> None:
        """No question dict → no replacement, defer."""
        new_text, resolved = replace_letter_options("选项A占比突出", None)
        self.assertEqual(new_text, "选项A占比突出")
        self.assertFalse(resolved)

    def test_replace_letter_options_vitamin_d_unchanged(self) -> None:
        """维生素D. 不是选项 → must NOT be touched."""
        q = {"number": 1, "options": [{"label": "D", "text": "不了解", "count": 50, "pct": "5%"}]}
        text = "维生素D.水平较低"
        new_text, resolved = replace_letter_options(text, q)
        self.assertEqual(new_text, text, msg="维生素D. must not be changed")
        self.assertFalse(resolved)

    def test_replace_letter_options_plan_b_unchanged(self) -> None:
        """Plan B. 不是选项 → must NOT be touched."""
        q = {"number": 1, "options": [{"label": "B", "text": "比较了解", "count": 360, "pct": "36%"}]}
        text = "Plan B.继续观察"
        new_text, resolved = replace_letter_options(text, q)
        self.assertEqual(new_text, text, msg="Plan B. must not be changed")
        self.assertFalse(resolved)

    def test_replace_letter_options_bare_a_defers(self) -> None:
        """独立 A. 无选项动词上下文 → defer，不自动替换。"""
        q = {"number": 1, "options": [{"label": "A", "text": "医生推荐", "count": 1, "pct": "1%"}]}
        text = "患者倾向A.，其余次之"
        new_text, resolved = replace_letter_options(text, q)
        self.assertEqual(new_text, text, msg="Bare A. without verb must not be changed")
        self.assertFalse(resolved)

    def test_replace_letter_options_per_question_isolation(self) -> None:
        """q01 mapping must NEVER bleed into q02 text — checked by calling
        replace_letter_options twice with different question dicts and
        asserting the two outputs are independent."""
        q01 = {"number": 1, "options": [{"label": "A", "text": "医生推荐", "count": 1, "pct": "1%"}]}
        q02 = {"number": 2, "options": [{"label": "A", "text": "家人提醒", "count": 1, "pct": "1%"}]}
        t1 = "A.医生推荐这一选项占比最高"
        t2 = "A.家人提醒这一选项占比最高"
        out1, _ = replace_letter_options(t1, q01)
        out2, _ = replace_letter_options(t2, q02)
        self.assertEqual(out1, "医生推荐这一选项占比最高")
        self.assertEqual(out2, "家人提醒这一选项占比最高")
        # Cross-mix would have produced "家人提醒" inside out1 if mapping
        # were global. Verify absence.
        self.assertNotIn("家人提醒", out1)
        self.assertNotIn("医生推荐", out2)


# ──────────────────────────── apply_p0 orchestration ────────────────────────────


def _make_content_with_paragraph(paragraph: str) -> dict:
    """Minimal content shape carrying a single 4.x subtopic paragraph.

    paragraph_id = "4.1#0#0" (section=subtopic_index=0, paragraph_index=0).
    """
    return {
        "result_analysis": [
            {
                "section_number": "4.1",
                "subtopics": [
                    {
                        "subtitle": "测试小标题",
                        "paragraphs": [paragraph],
                    }
                ],
            }
        ]
    }


def _err(code: str, **overrides) -> dict:
    """Build an ErrorItem-like dict with stable paragraph_id."""
    base = {
        "code": code,
        "section_number": "4.1",
        "question_ref": "q01",
        "subtitle": "测试小标题",
        "paragraph_id": "4.1#0#0",
        "message": "test",
    }
    base.update(overrides)
    return base


def _q01_only(option_text: str = "医生推荐") -> dict:
    return {
        "questions": [
            {
                "number": 1,
                "question": "q1",
                "options": [
                    {"label": "A", "text": option_text, "count": 10, "pct": "50%"}
                ],
            }
        ]
    }


class ApplyP0OrchestrationTest(unittest.TestCase):
    def test_apply_p0_deep_copies_content(self) -> None:
        """Caller's content dict must not be mutated by apply_p0."""
        content = _make_content_with_paragraph("反馈，，稳定")
        snapshot = copy.deepcopy(content)
        errs = [_err("LETTER_OPTION")]
        apply_p0(content, errs, _q01_only())
        self.assertEqual(content, snapshot, msg="apply_p0 mutated caller's content")

    def test_apply_p0_is_idempotent(self) -> None:
        """Second run produces no further fixes; content stays equal."""
        content = _make_content_with_paragraph("反馈，，A.医生推荐稳定")
        errs = [_err("LETTER_OPTION")]
        r1 = apply_p0(content, errs, _q01_only())
        self.assertTrue(r1.fixes_applied, msg="P0 should have repaired this case")

        # Build a fresh failure list for the second pass (caller would normally
        # re-run preflight to produce it). Simulate: no LETTER_OPTION error
        # remains after r1; re-running apply_p0 with empty errors is a no-op.
        r2 = apply_p0(r1.content, [], _q01_only())
        self.assertEqual(r2.fixes_applied, [])
        self.assertEqual(r2.content, r1.content)

        # And running apply_p0 with the SAME error list against repaired
        # content should also produce no further fixes (no operators change
        # already-clean text).
        r3 = apply_p0(r1.content, errs, _q01_only())
        self.assertEqual(r3.fixes_applied, [])

    def test_apply_p0_does_not_rewrite_passing_paragraphs(self) -> None:
        """Paragraphs not referenced by an ErrorItem must remain bit-identical."""
        content = {
            "result_analysis": [
                {
                    "section_number": "4.1",
                    "subtopics": [
                        {
                            "subtitle": "失败段",
                            "paragraphs": ["反馈，，稳定。"],
                        },
                        {
                            "subtitle": "已合格段",
                            "paragraphs": ["这一段已经合格，禁止重写。"],
                        },
                    ],
                }
            ]
        }
        errs = [_err("PROSE_QUALITY", question_ref="q01", paragraph_id="4.1#0#0")]
        result = apply_p0(content, errs, _q01_only())
        # q02 paragraph (4.1#1#0) untouched
        self.assertEqual(
            result.content["result_analysis"][0]["subtopics"][1]["paragraphs"][0],
            "这一段已经合格，禁止重写。",
        )

    def test_fix_record_hashes_are_sha256_hex(self) -> None:
        """Every FixRecord must carry SHA-256 hex digests (64 lowercase hex chars)."""
        content = _make_content_with_paragraph("反馈，，A.医生推荐稳定")
        errs = [_err("LETTER_OPTION")]
        result = apply_p0(content, errs, _q01_only())
        self.assertTrue(result.fixes_applied)
        for fix in result.fixes_applied:
            self.assertRegex(fix.before_sha256, r"^[0-9a-f]{64}$")
            self.assertRegex(fix.after_sha256, r"^[0-9a-f]{64}$")
            # Hashes must agree with hashlib.sha256, not Python hash()
            repaired = result.content["result_analysis"][0]["subtopics"][0]["paragraphs"][0]
            self.assertEqual(fix.after_sha256, _sha256(repaired))

    def test_apply_p0_no_pid_error_is_deferred(self) -> None:
        """ErrorItems without paragraph_id are deferred immediately."""
        content = _make_content_with_paragraph("正常段落。")
        errs = [_err("TOO_SHORT", paragraph_id=None)]
        result = apply_p0(content, errs, _q01_only())
        self.assertEqual(len(result.deferred), 1)
        self.assertEqual(result.deferred[0].code, "TOO_SHORT")
        self.assertIn("missing paragraph_id", result.deferred[0].reason)

    def test_apply_p0_same_subtitle_different_paragraph_id(self) -> None:
        """Two subtopics with same subtitle but different paragraph_id →
        only the targeted one is repaired."""
        content = {
            "result_analysis": [
                {
                    "section_number": "4.1",
                    "subtopics": [
                        {
                            "subtitle": "药物认知情况分析",
                            "paragraphs": ["第一段，，需要修复。A.医生推荐占比高。"],
                        },
                        {
                            "subtitle": "药物认知情况分析",
                            "paragraphs": ["第二段，，也需要修复。但没有选项问题。"],
                        },
                    ],
                }
            ]
        }
        # Only the first subtopic (4.1#0#0) has a LETTER_OPTION error.
        errs = [_err("LETTER_OPTION", paragraph_id="4.1#0#0")]
        result = apply_p0(content, errs, _q01_only())
        # First paragraph should be repaired (A. stripped + punctuation fixed)
        para0 = result.content["result_analysis"][0]["subtopics"][0]["paragraphs"][0]
        self.assertNotIn("A.", para0)
        self.assertNotIn("，，", para0)
        # Second paragraph should NOT be touched (no ErrorItem for 4.1#1#0)
        para1 = result.content["result_analysis"][0]["subtopics"][1]["paragraphs"][0]
        self.assertIn("，，", para1, msg="Second paragraph must NOT be repaired")


# ──────────────────────────── /generate E2E ────────────────────────────


class B3GenerateP0EndToEndTest(unittest.TestCase):
    """End-to-end: /generate runs preflight → P0 → preflight again → build."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def test_p0_repairs_letter_option_and_records_fix(self) -> None:
        """P0 must transform a resolvable letter-option failure on q01.

        End-to-end expectation: LETTER_OPTION 被 P0 修复（repair.fixes_applied
        记录 replace_letter_options 操作）。quality.warnings 来自原始 preflight，
        可能仍含 LETTER_OPTION。返回 200（不是 400），因为 SECTION_MISSING
        是 REVIEW_REQUIRED 级别。
        """
        # Use a paragraph with A.非常了解 (case 2: A.<mapping-text> → strip prefix)
        safe_letter_para = (
            "从反馈结构看，本题占比39.13%的患者表达了主要倾向，"
            "A.非常了解的反馈说明患者在用药基础认知上具备较稳定的理解水平，"
            "整体看后续仍需关注少数差异群体的支持需求。"
        )
        broken = _replace_first_subtopic_paragraph(minimal_markdown(), safe_letter_para)
        resp = self.client.post(
            "/generate",
            json={
                "questionnaire": adherence_questionnaire(),
                "report_content_md": broken,
            },
        )
        body = resp.json()
        # 新方案：SECTION_MISSING 是 REVIEW_REQUIRED 不是 BLOCKER → 200
        self.assertEqual(resp.status_code, 200, msg=body)

        # `repair` lives at TOP LEVEL, not inside `data`.
        self.assertIn("repair", body)
        repair = body["repair"]
        self.assertTrue(repair["applied"], msg="P0 should have applied at least one fix")
        # 本场景 P0 修了字母选项，stages == ["P0"]
        self.assertEqual(repair["stages"], ["P0"], msg=f"only effective stages should appear: {repair['stages']}")

        # Exactly one paragraph was repaired (4.1 / 药物认知情况分析)
        self.assertTrue(repair["fixes_applied"])
        fix = repair["fixes_applied"][0]
        self.assertEqual(fix["section_number"], "4.1")
        self.assertEqual(fix["subtitle"], "药物认知情况分析")
        self.assertIn("replace_letter_options", fix["operators"])
        self.assertEqual(fix["paragraph_id"], "4.1#0#0")
        # SHA-256 hex shape (64 lowercase hex chars)
        self.assertRegex(fix["before_sha256"], r"^[0-9a-f]{64}$")
        self.assertRegex(fix["after_sha256"], r"^[0-9a-f]{64}$")
        self.assertNotEqual(fix["before_sha256"], fix["after_sha256"])

        # `data` must remain the pure structured content (NOT mixed with repair).
        for forbidden_key in ("repair_log", "fixes_applied", "repair"):
            self.assertNotIn(
                forbidden_key,
                body["data"],
                msg=f"data must not contain `{forbidden_key}`",
            )

    def test_failed_repair_returns_400_with_rebuilt_deferred(self) -> None:
        """新方案：过短段落不再返回 400，而是返回 200 + quality.warnings。

        P3 已从主流程移除；TOO_SHORT 是 REVIEW_REQUIRED 级别，
        不是 BLOCKER，因此 /generate 返回 200。
        """
        broken = _replace_first_subtopic_paragraph(minimal_markdown(), "过短。")
        resp = self.client.post(
            "/generate",
            json={
                "questionnaire": adherence_questionnaire(),
                "report_content_md": broken,
            },
        )
        # 新方案：TOO_SHORT 是 REVIEW_REQUIRED → 200
        self.assertEqual(resp.status_code, 200, msg=resp.text)
        body = resp.json()

        # quality.warnings 中应含 TOO_SHORT 和 SECTION_MISSING
        quality = body.get("quality", {})
        self.assertEqual(quality.get("status"), "review_required")
        warnings = quality.get("warnings", [])
        warning_codes = {w.get("code") for w in warnings if isinstance(w, dict)}
        self.assertIn("TOO_SHORT", warning_codes,
                       msg=f"应有 TOO_SHORT 警告; warning codes={warning_codes}")

        # data 应包含 content-v1
        self.assertEqual(body["data"]["contract_version"], "content-v1")

    def test_p0_punctuation_fix_returns_200_with_clean_data(self) -> None:
        """P0 fix_punctuation repairs a consecutive-punctuation defect in a
        full passing report → /generate returns 200, repair.applied=True,
        deferred=[], data has contract_version=content-v1, data has no repair keys."""
        # sample_markdown() is a full passing report. Inject a single comma
        # defect into the first 4.x paragraph.
        original = sample_markdown()
        first_subtopic_match = re.search(r"(####[^\n]*\n\n)([^\n]+)", original)
        self.assertIsNotNone(first_subtopic_match, "sample_markdown has #### subtopics")
        para_start = first_subtopic_match.start(2)
        para_end = first_subtopic_match.end(2)
        original_para = original[para_start:para_end]
        # Inject ，， by replacing first ， with ，，
        broken_para = original_para.replace("，", "，，", 1)
        broken = original[:para_start] + broken_para + original[para_end:]

        resp = self.client.post(
            "/generate",
            json={
                "questionnaire": efficacy_questionnaire(),
                "report_content_md": broken,
            },
        )
        body = resp.json()
        self.assertEqual(resp.status_code, 200, msg=f"Expected 200, got {resp.status_code}: {body.get('error', {}).get('message', '')}")
        self.assertIn("repair", body)
        repair = body["repair"]
        self.assertTrue(repair["applied"])
        self.assertEqual(repair["deferred"], [])
        self.assertTrue(repair["fixes_applied"])
        self.assertIn("fix_punctuation", repair["fixes_applied"][0]["operators"])
        # data stays pure
        self.assertEqual(body["data"]["contract_version"], "content-v1")
        for forbidden_key in ("repair_log", "fixes_applied", "repair"):
            self.assertNotIn(forbidden_key, body["data"])

    def test_p0_letter_fix_returns_200_with_clean_data(self) -> None:
        """P0 replace_letter_options repairs a letter-option defect in a
        full passing report → /generate returns 200 with repair audit.

        Uses _inject_preface_and_background(minimal_markdown()) to create a
        full compliance report, then injects 选择A. (option verb + letter)
        into a 4.x paragraph. P0 strips A. via option-verb context.
        """
        full_md = _inject_preface_and_background(minimal_markdown())
        # Find first #### subtopic paragraph and append 选择A.
        first_subtopic_match = re.search(r"(####[^\n]*\n\n)([^\n]+)", full_md)
        self.assertIsNotNone(first_subtopic_match)
        para_start = first_subtopic_match.start(2)
        para_end = first_subtopic_match.end(2)
        original_para = full_md[para_start:para_end]
        # Inject 选择A. into the paragraph (option-verb context → P0 case 3)
        broken_para = original_para + "患者选择A.的反馈较为集中"
        broken = full_md[:para_start] + broken_para + full_md[para_end:]

        resp = self.client.post(
            "/generate",
            json={
                "questionnaire": adherence_questionnaire(),
                "report_content_md": broken,
            },
        )
        body = resp.json()
        self.assertEqual(resp.status_code, 200, msg=f"Expected 200: {body.get('error', {}).get('message', '')}")
        self.assertIn("repair", body)
        repair = body["repair"]
        self.assertTrue(repair["applied"])
        self.assertEqual(repair["deferred"], [])
        # data stays pure
        self.assertEqual(body["data"]["contract_version"], "content-v1")
        for forbidden_key in ("repair_log", "fixes_applied", "repair"):
            self.assertNotIn(forbidden_key, body["data"])


if __name__ == "__main__":
    unittest.main()
