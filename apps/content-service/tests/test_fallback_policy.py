"""B6 contract tests for P3 deterministic fallback rewriter.

Covers the modified v3 design (after B6 review):
  - Error code triage: all paragraph-localizable content errors trigger
    full rewrite (LETTER_OPTION / FORBIDDEN_SUGGESTION_LANGUAGE included).
  - Data sufficiency = builder can produce ≥250 chars without repeating
    facts or using padding phrases. NO fixed coverage threshold.
  - Strict semantic guards: no letter labels, no medical claims, no
    subjective adverbs, no padding phrases.
  - Atomicity: any hard_failure → ok=False, discard all writes.
  - Idempotency: re-running on already-repaired content with the same
    stale errors produces no new fixes (before_sha256 == after_sha256).
  - Interface decoupling: apply_p3 takes no p2_attempts / retry_count /
    previous_stages fields.
  - ok=True does NOT imply final preflight passed.
"""
from __future__ import annotations

import copy
import inspect
import unittest

from scripts.fallback_policy import (
    P3Result,
    FallbackRecord,
    DeferredItem,
    apply_p3,
    CONTENT_TARGET_CODES,
    STRUCTURAL_CODES,
    P3_HARD_BOUNDS,
    P3_TARGET_BAND,
    _build_paragraph_p3,
    _validate_p3_output,
    _is_valid_pid_format,
)
from scripts.error_codes import RepairFailureCode
from scripts.expression_data import count_cleaned_chars


# ──────────────────────────── Fixtures ────────────────────────────


def _q_8opt_single() -> dict:
    """8-option single choice — 实测可产 271 chars 段落（修正 2 真实门槛）。"""
    return {
        "number": 1,
        "question": "您对药物的整体满意度评价（单选）？",
        "total": "1000",
        "options": [
            {"label": "A", "text": "非常满意", "count": 300, "pct": "30.00%"},
            {"label": "B", "text": "比较满意", "count": 250, "pct": "25.00%"},
            {"label": "C", "text": "一般满意", "count": 150, "pct": "15.00%"},
            {"label": "D", "text": "不太满意", "count": 120, "pct": "12.00%"},
            {"label": "E", "text": "不满意", "count": 80, "pct": "8.00%"},
            {"label": "F", "text": "非常不满意", "count": 50, "pct": "5.00%"},
            {"label": "G", "text": "不确定", "count": 30, "pct": "3.00%"},
            {"label": "H", "text": "拒绝回答", "count": 20, "pct": "2.00%"},
        ],
    }


def _q_5opt_single() -> dict:
    """5-option single choice — 实测仅 199 chars，应触发 INSUFFICIENT_DATA。"""
    return {
        "number": 2,
        "question": "您对药物的了解程度（单选）？",
        "total": "1000",
        "options": [
            {"label": "A", "text": "非常了解", "count": 410, "pct": "41.00%"},
            {"label": "B", "text": "比较了解", "count": 360, "pct": "36.00%"},
            {"label": "C", "text": "一般了解", "count": 180, "pct": "18.00%"},
            {"label": "D", "text": "不太了解", "count": 40, "pct": "4.00%"},
            {"label": "E", "text": "不了解", "count": 10, "pct": "1.00%"},
        ],
    }


def _q_10opt_multi() -> dict:
    """10-option multi-choice — 实测可产 260 chars 段落。"""
    return {
        "number": 3,
        "question": "获取药品信息的渠道（多选）？",
        "total": "1000",
        "options": [
            {"label": "A", "text": "医生推荐", "count": 400, "pct": "40.00%"},
            {"label": "B", "text": "药师推荐", "count": 300, "pct": "30.00%"},
            {"label": "C", "text": "广告", "count": 200, "pct": "20.00%"},
            {"label": "D", "text": "家人", "count": 150, "pct": "15.00%"},
            {"label": "E", "text": "朋友", "count": 100, "pct": "10.00%"},
            {"label": "F", "text": "网络", "count": 80, "pct": "8.00%"},
            {"label": "G", "text": "电视", "count": 60, "pct": "6.00%"},
            {"label": "H", "text": "报纸", "count": 40, "pct": "4.00%"},
            {"label": "I", "text": "药店", "count": 30, "pct": "3.00%"},
            {"label": "J", "text": "其他", "count": 20, "pct": "2.00%"},
        ],
    }


def _content_with_pid(pid_to_text: dict[str, str]) -> dict:
    """Build a content dict where every paragraph_id in the dict maps to a
    paragraph at the matching position.

    Convention: pids are ``{sn}#{st}#{p}`` and the input dict's values
    are placed at the corresponding indices.  All sections/subtopics are
    auto-created.
    """
    sections: dict[str, dict] = {}
    for pid, text in pid_to_text.items():
        sn, st_s, p_s = pid.split("#")
        st = int(st_s)
        p = int(p_s)
        sec = sections.setdefault(sn, {"section_number": sn, "subtopics": []})
        while len(sec["subtopics"]) <= st:
            sec["subtopics"].append({"subtitle": f"subtopic-{len(sec['subtopics'])}", "paragraphs": []})
        st_node = sec["subtopics"][st]
        while len(st_node["paragraphs"]) <= p:
            st_node["paragraphs"].append("filler")
        st_node["paragraphs"][p] = text
    return {"result_analysis": list(sections.values())}


def _err(code: str, pid: str, qref: str = "q01", subtitle: str = "sub",
         section_number: str = "4.1") -> dict:
    return {
        "code": code,
        "paragraph_id": pid,
        "question_ref": qref,
        "subtitle": subtitle,
        "section_number": section_number,
    }


# ──────────────────────────── 错误码分流（修正 1） ────────────────────────────


class ErrorTriageTest(unittest.TestCase):

    def test_too_short_triggers_rewrite(self):
        content = _content_with_pid({"4.1#0#0": "过短。"})
        result = apply_p3(content, [_err("TOO_SHORT", "4.1#0#0")],
                          {"questions": [_q_8opt_single()]})
        self.assertTrue(result.ok)
        self.assertEqual(len(result.fixes), 1)

    def test_too_long_triggers_rewrite(self):
        long_text = "这是一段被故意拉长的内容。" * 100  # 远超 400
        content = _content_with_pid({"4.1#0#0": long_text})
        result = apply_p3(content, [_err("TOO_LONG", "4.1#0#0")],
                          {"questions": [_q_8opt_single()]})
        self.assertTrue(result.ok)
        self.assertEqual(len(result.fixes), 1)
        # New paragraph must be in hard bounds
        new_para = result.repaired_content["result_analysis"][0]["subtopics"][0]["paragraphs"][0]
        self.assertGreaterEqual(count_cleaned_chars(new_para), P3_HARD_BOUNDS[0])
        self.assertLessEqual(count_cleaned_chars(new_para), P3_HARD_BOUNDS[1])

    def test_letter_option_triggers_rewrite_not_defer(self):
        """LETTER_OPTION is paragraph-localizable → P3 rewrites (not defers)."""
        content = _content_with_pid({"4.1#0#0": "A.非常了解占比41%。"})
        result = apply_p3(content, [_err("LETTER_OPTION", "4.1#0#0")],
                          {"questions": [_q_8opt_single()]})
        # 8-opt single is data-sufficient
        self.assertTrue(result.ok)
        self.assertEqual(len(result.fixes), 1)
        # New paragraph has NO letter labels
        new_para = result.repaired_content["result_analysis"][0]["subtopics"][0]["paragraphs"][0]
        import re
        self.assertNotRegex(new_para, r"(?:^|[^0-9])[A-D]\.[^0-9]")
        self.assertNotRegex(new_para, r"选项[A-D]")

    def test_forbidden_suggestion_triggers_rewrite_not_defer(self):
        """FORBIDDEN_SUGGESTION_LANGUAGE → P3 rewrites (not defers)."""
        content = _content_with_pid({"4.1#0#0": "建议患者注意休息。"})
        result = apply_p3(content, [_err("FORBIDDEN_SUGGESTION_LANGUAGE", "4.1#0#0")],
                          {"questions": [_q_8opt_single()]})
        self.assertTrue(result.ok)
        new_para = result.repaired_content["result_analysis"][0]["subtopics"][0]["paragraphs"][0]
        self.assertNotIn("建议", new_para)

    def test_multiple_errors_same_paragraph_rewritten_once(self):
        content = _content_with_pid({"4.1#0#0": "短。"})
        result = apply_p3(content, [
            _err("TOO_SHORT", "4.1#0#0"),
            _err("LETTER_OPTION", "4.1#0#0"),
        ], {"questions": [_q_8opt_single()]})
        self.assertTrue(result.ok)
        # Only ONE fix despite two errors
        self.assertEqual(len(result.fixes), 1)

    def test_multiple_errors_recorded_in_triggered_by(self):
        content = _content_with_pid({"4.1#0#0": "短。"})
        result = apply_p3(content, [
            _err("TOO_SHORT", "4.1#0#0"),
            _err("LETTER_OPTION", "4.1#0#0"),
        ], {"questions": [_q_8opt_single()]})
        self.assertTrue(result.ok)
        triggered = result.fixes[0].triggered_by
        self.assertIn("TOO_SHORT", triggered)
        self.assertIn("LETTER_OPTION", triggered)

    def test_structural_error_deferred_not_rewritten(self):
        content = _content_with_pid({"4.1#0#0": "短。"})
        result = apply_p3(content, [_err("SECTION_MISSING", "4.1#0#0")],
                          {"questions": [_q_8opt_single()]})
        self.assertFalse(result.ok)
        self.assertEqual(len(result.fixes), 0)
        self.assertEqual(result.hard_failures[0].code,
                         RepairFailureCode.FALLBACK_STRUCTURAL_ERROR)

    def test_unknown_error_code_deferred_not_rewritten(self):
        content = _content_with_pid({"4.1#0#0": "短。"})
        result = apply_p3(content, [_err("MYSTERIOUS_NEW_CODE", "4.1#0#0")],
                          {"questions": [_q_8opt_single()]})
        self.assertFalse(result.ok)
        self.assertEqual(result.hard_failures[0].code,
                         RepairFailureCode.FALLBACK_STRUCTURAL_ERROR)

    def test_invalid_pid_format_deferred(self):
        content = _content_with_pid({"4.1#0#0": "短。"})
        result = apply_p3(content, [_err("TOO_SHORT", "garbage-pid")],
                          {"questions": [_q_8opt_single()]})
        self.assertFalse(result.ok)
        self.assertEqual(result.hard_failures[0].code,
                         RepairFailureCode.FALLBACK_NOT_TARGETABLE)

    def test_pid_not_in_content_deferred(self):
        content = _content_with_pid({"4.1#0#0": "短。"})
        result = apply_p3(content, [_err("TOO_SHORT", "9.9#5#5")],
                          {"questions": [_q_8opt_single()]})
        self.assertFalse(result.ok)
        self.assertEqual(result.hard_failures[0].code,
                         RepairFailureCode.FALLBACK_NOT_TARGETABLE)


# ──────────────────────────── 数据充分性（修正 2） ────────────────────────────


class DataSufficiencyTest(unittest.TestCase):

    def test_5_opt_typical_question_returns_insufficient_data(self):
        """典型 5-选项医学问卷 → builder 无法达 ≥250 字。"""
        content = _content_with_pid({"4.1#0#0": "短。"})
        result = apply_p3(content, [_err("TOO_SHORT", "4.1#0#0", qref="q02")],
                          {"questions": [_q_5opt_single()]})
        self.assertFalse(result.ok)
        codes = {hf.code for hf in result.hard_failures}
        self.assertIn(RepairFailureCode.FALLBACK_INSUFFICIENT_DATA, codes)

    def test_8_opt_single_succeeds(self):
        content = _content_with_pid({"4.1#0#0": "短。"})
        result = apply_p3(content, [_err("TOO_SHORT", "4.1#0#0")],
                          {"questions": [_q_8opt_single()]})
        self.assertTrue(result.ok)

    def test_10_opt_multi_succeeds(self):
        content = _content_with_pid({"4.1#0#0": "短。"})
        result = apply_p3(content, [_err("TOO_SHORT", "4.1#0#0", qref="q03")],
                          {"questions": [_q_10opt_multi()]})
        self.assertTrue(result.ok)

    def test_question_not_in_questionnaire(self):
        content = _content_with_pid({"4.1#0#0": "短。"})
        result = apply_p3(content, [_err("TOO_SHORT", "4.1#0#0", qref="q99")],
                          {"questions": [_q_8opt_single()]})
        self.assertFalse(result.ok)
        self.assertEqual(result.hard_failures[0].code,
                         RepairFailureCode.FALLBACK_QUESTION_NOT_FOUND)


# ──────────────────────────── 输出语义 ────────────────────────────


class OutputSemanticsTest(unittest.TestCase):

    def test_no_letter_labels_in_output(self):
        para, _ = _build_paragraph_p3(_q_8opt_single())
        import re
        self.assertNotRegex(para, r"(?:^|[^0-9])[A-D]\.[^0-9]")
        self.assertNotRegex(para, r"选项[A-D]|[A-D]选项")

    def test_no_medical_claims_in_output(self):
        para, _ = _build_paragraph_p3(_q_8opt_single())
        for forbidden in ("建议", "应当", "应该", "须", "需注意", "应注意"):
            self.assertNotIn(forbidden, para, msg=f"forbidden term {forbidden!r} in output")

    def test_no_efficacy_terms(self):
        para, _ = _build_paragraph_p3(_q_8opt_single())
        for forbidden in ("疗效", "起效", "显著改善", "有效控制"):
            self.assertNotIn(forbidden, para, msg=f"efficacy term {forbidden!r} in output")

    def test_no_subjective_adverbs(self):
        para, _ = _build_paragraph_p3(_q_8opt_single())
        # 「仅」followed by digit/Chinese is forbidden; 「仅」alone is fine
        import re
        self.assertNotRegex(para, r"仅[有]?(?=[\d\u4e00-\u9fff])")
        for s in ("竟然", "令人意外", "出人意料"):
            self.assertNotIn(s, para)

    def test_output_within_hard_bounds(self):
        para, audit = _build_paragraph_p3(_q_8opt_single())
        n = count_cleaned_chars(para)
        self.assertGreaterEqual(n, P3_HARD_BOUNDS[0])
        self.assertLessEqual(n, P3_HARD_BOUNDS[1])

    def test_output_traceable_to_question_only(self):
        """Every option text mentioned in output must come from question.options."""
        q = _q_8opt_single()
        para, audit = _build_paragraph_p3(q)
        option_texts = {opt["text"] for opt in q["options"]}
        # All used_facts must reference text from question.options
        for fact in audit.used_facts:
            # fact contains either an option text or a percentage
            found_text = any(t in fact for t in option_texts)
            # rank/aggregate facts contain text plus pct; pure pct-only is also OK
            # but we require ANY option text to appear in any fact that mentions text
            self.assertTrue(
                found_text or "%" in fact,
                msg=f"fact {fact!r} has no traceable option text",
            )

    def test_no_padding_phrases_used(self):
        """修正 3: 不得使用「整体看本题分布特征已形成可追溯的反馈结构」等套话。"""
        para, _ = _build_paragraph_p3(_q_8opt_single())
        for phrase in (
            "整体看本题分布特征",
            "形成可追溯的反馈结构",
            "已形成相对稳定的反馈",
            "需保留主流稳定特征",
            "把统计结论转化为",
        ):
            self.assertNotIn(phrase, para, msg=f"padding phrase {phrase!r} leaked")

    def test_unknown_qtype_no_aggregate(self):
        """No 单选/多选 annotation → no top-2 aggregate fact.

        We use the 10-option multi-choice fixture but strip its annotation.
        Even without the aggregate fact, 10 options provide enough text to
        reach hard bounds.  Assertion: output must not contain "合计占比".
        """
        q = copy.deepcopy(_q_10opt_multi())
        q["question"] = "无标注题干？"  # strip （多选） annotation
        result = _build_paragraph_p3(q)
        self.assertIsNotNone(result, msg=f"10-opt without annotation should still build; got None")
        para, _audit = result
        self.assertNotIn("合计占比", para)


# ──────────────────────────── 原子性 + 幂等 ────────────────────────────


class AtomicAndIdempotentTest(unittest.TestCase):

    def test_atomic_failure_discards_all_pending_writes(self):
        """One segment fails → all writes discarded; other segments unchanged."""
        content = _content_with_pid({
            "4.1#0#0": "短。",            # would succeed (q01 / 8-opt)
            "4.1#0#1": "也短。",          # would fail (q99 not in questionnaire)
        })
        snapshot = copy.deepcopy(content)
        result = apply_p3(content, [
            _err("TOO_SHORT", "4.1#0#0", qref="q01"),
            _err("TOO_SHORT", "4.1#0#1", qref="q99"),
        ], {"questions": [_q_8opt_single()]})
        self.assertFalse(result.ok)
        self.assertEqual(result.fixes, [])
        # Input not mutated
        self.assertEqual(content, snapshot, msg="caller's content was mutated")

    def test_input_never_mutated(self):
        content = _content_with_pid({"4.1#0#0": "短。"})
        snapshot = copy.deepcopy(content)
        apply_p3(content, [_err("TOO_SHORT", "4.1#0#0")],
                 {"questions": [_q_8opt_single()]})
        self.assertEqual(content, snapshot)

    def test_idempotent_with_same_stale_errors(self):
        """修正 5: 用同一份 stale errs 重跑 → builder 决定性，第二次不记 fix。"""
        content = _content_with_pid({"4.1#0#0": "短。"})
        errs = [_err("TOO_SHORT", "4.1#0#0")]
        q_data = {"questions": [_q_8opt_single()]}

        r1 = apply_p3(content, errs, q_data)
        self.assertTrue(r1.ok)
        self.assertEqual(len(r1.fixes), 1)
        new_para_1 = r1.repaired_content["result_analysis"][0]["subtopics"][0]["paragraphs"][0]

        # 2nd call: pass r1's output + SAME stale errors
        r2 = apply_p3(r1.repaired_content, errs, q_data)
        new_para_2 = r2.repaired_content["result_analysis"][0]["subtopics"][0]["paragraphs"][0]

        # Builder is deterministic — output strings identical
        self.assertEqual(new_para_1, new_para_2,
                         msg="builder non-deterministic across runs")
        # 2nd call recorded NO new fix (before == after sha256)
        self.assertEqual(len(r2.fixes), 0,
                         msg="idempotent: same content should produce no fix")
        self.assertTrue(r2.ok)

    def test_non_target_paragraphs_byte_identical(self):
        """Paragraphs not in errors_structured stay byte-identical."""
        content = _content_with_pid({
            "4.1#0#0": "短。",
            "4.1#0#1": "这是一段不会被 P3 触碰的完整段落，保持不变。",
            "4.2#0#0": "另一节的内容，也不动。",
        })
        original_untouched = content["result_analysis"][0]["subtopics"][0]["paragraphs"][1]
        original_other_section = content["result_analysis"][1]["subtopics"][0]["paragraphs"][0]
        result = apply_p3(content, [_err("TOO_SHORT", "4.1#0#0")],
                          {"questions": [_q_8opt_single()]})
        self.assertTrue(result.ok)
        # Byte identity check
        new_untouched = result.repaired_content["result_analysis"][0]["subtopics"][0]["paragraphs"][1]
        new_other = result.repaired_content["result_analysis"][1]["subtopics"][0]["paragraphs"][0]
        self.assertEqual(original_untouched, new_untouched)
        self.assertEqual(original_other_section, new_other)


# ──────────────────────────── 接口纯净 ────────────────────────────


class InterfacePurityTest(unittest.TestCase):

    def test_signature_has_no_upstream_attempt_fields(self):
        """apply_p3 must NOT accept p2_attempts / retry_count / previous_stages."""
        sig = inspect.signature(apply_p3)
        params = set(sig.parameters.keys())
        forbidden = {"p2_attempts", "retry_count", "previous_stages",
                     "preflight_pass_number", "attempt_count"}
        leaked = params & forbidden
        self.assertEqual(leaked, set(), msg=f"forbidden params in signature: {leaked}")
        self.assertEqual(params, {"content", "errors_structured", "questionnaire"})

    def test_ok_does_not_imply_final_preflight_passed(self):
        """修正 4: ok=True only means construction+local validation succeeded."""
        # Build a context where P3 produces a paragraph that locally validates
        # but may or may not pass an external preflight.  We don't run any
        # preflight here — just confirm ok is independent of one.
        content = _content_with_pid({"4.1#0#0": "短。"})
        result = apply_p3(content, [_err("TOO_SHORT", "4.1#0#0")],
                          {"questions": [_q_8opt_single()]})
        # Document semantics in test name + assertion:
        self.assertTrue(result.ok, msg="ok reflects local construction success only")
        # The fact that no preflight was called and yet ok=True proves
        # apply_p3 does not run its own preflight (修正 4).


if __name__ == "__main__":
    unittest.main()
