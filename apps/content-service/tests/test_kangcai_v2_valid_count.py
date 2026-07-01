"""Regression tests for valid_count, schema length limits, error codes and diagnostics.
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app as app_module  # noqa: E402
from app import app  # noqa: E402

PKG_TESTS_ROOT = Path(__file__).resolve().parents[3] / "packages" / "jskc-runtime" / "tests" / "fixtures"


def _load_master_input() -> dict:
    full = json.loads((PKG_TESTS_ROOT / "master-content.json").read_text(encoding="utf-8"))
    return {
        "meta": full["meta"],
        "overview": full["overview"],
        "background": full["background"],
        "objectives": full["objectives"],
        "question_analysis": full["question_analysis"],
        "summary": full["summary"],
    }


def _load_master_questionnaire() -> dict:
    from jskc_runtime.questionnaire import parse_sheet
    parsed = parse_sheet(PKG_TESTS_ROOT / "master-questionnaire.xlsx")
    out = {"question_count": parsed["question_count"], "questions": []}
    for q in parsed["questions"]:
        out["questions"].append({
            "number": q["number"],
            "question": q["text"],
            "total": q["total"],
            "options": [
                {"label": o["label"], "text": o["text"], "count": o["count"], "pct": o["pct"]}
                for o in q["options"]
            ],
        })
    return out


# ---------------------------------------------------------------------------
# Helpers: produce real schema errors via validate_report_content_input
# ---------------------------------------------------------------------------

def _real_errors_for(content: dict) -> list[dict]:
    """Thin wrapper for readability."""
    from jskc_runtime.schema_validation import validate_report_content_input
    return validate_report_content_input(content)


def _make_length_errors() -> tuple[dict, list[dict]]:
    """Create a dict with empty intro + empty insights → real minLength errors."""
    draft = _load_master_input()
    # Empty intro (< 1 char) → minLength error
    draft["question_analysis"]["q01"]["intro"] = ""
    # Empty insight → minLength error
    draft["question_analysis"]["q01"]["insights"][0] = ""
    errs = _real_errors_for(draft)
    return draft, errs


def _make_mixed_errors() -> tuple[dict, list[dict]]:
    """Create a dict with length errors + non-length errors."""
    draft = _load_master_input()
    draft["question_analysis"]["q01"]["intro"] = ""
    draft["question_analysis"]["q01"]["insights"][0] = ""
    # Non-length: wrong type
    draft["overview"] = 12345  # type: ignore
    errs = _real_errors_for(draft)
    return draft, errs


def _make_non_length_errors() -> list[dict]:
    """Create errors with no minLength failures."""
    draft = _load_master_input()
    draft["overview"] = 123  # type error
    draft["background"] = "string_not_array"  # type error
    return _real_errors_for(draft)


# ---------------------------------------------------------------------------
class ValidCountErrorCodeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)
        self.questionnaire = _load_master_questionnaire()
        self.draft = _load_master_input()
        self.meta = self.draft["meta"]

    def _base_payload(self, **overrides) -> dict:
        payload = {
            "questionnaire": self.questionnaire,
            "profile_id": "jiangsu-kangcai-patient-questionnaire",
            "profile_version": "2.0.0",
            "theme": self.meta["theme"],
            "product": self.meta["product"],
            "region": self.meta["region"],
            "survey_period": self.meta["survey_period"],
            "sample_size": self.meta["valid_count"],
            "service_unit": self.meta["service_provider"],
        }
        payload.update(overrides)
        return payload

    def _fake_stream_factory(self, outputs: list[tuple[str, Any]], final_error: Exception | None = None):
        from scripts.profile_registry import get_profile_versioned
        entry = get_profile_versioned("jiangsu-kangcai-patient-questionnaire", "2.0.0")
        original = entry.draft_stream_generator

        def fake_stream(*args, **kwargs):
            for kind, payload in outputs:
                yield (kind, payload)
            if final_error is not None:
                raise final_error

        entry.draft_stream_generator = fake_stream
        self.addCleanup(lambda: setattr(entry, "draft_stream_generator", original))

    def test_missing_sample_size_returns_authoritative_meta_invalid(self):
        payload = self._base_payload()
        del payload["sample_size"]
        with self.client.stream("POST", "/generate-draft-stream", json=payload) as resp:
            events = [json.loads(line) for line in resp.iter_lines() if line]
        errors = [ev for ev in events if ev.get("type") == "error"]
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]["code"], "AUTHORITATIVE_META_INVALID")

    def test_zero_sample_size_rejected_before_generation(self):
        payload = self._base_payload(sample_size=0)
        resp = self.client.post("/generate-draft-stream", json=payload)
        self.assertEqual(resp.status_code, 422)

    def test_negative_sample_size_rejected_before_generation(self):
        payload = self._base_payload(sample_size=-1)
        resp = self.client.post("/generate-draft-stream", json=payload)
        self.assertEqual(resp.status_code, 422)

    def test_164_char_insight_passes_schema(self):
        from jskc_runtime.schema_validation import validate_report_content_input
        draft = dict(self.draft)
        insight = "x" * 164
        draft["question_analysis"]["q01"]["insights"][0] = insight
        errs = validate_report_content_input(draft)
        insight_errs = [e for e in errs if "insights" in e["path"] and "q01" in e["path"]]
        self.assertEqual(insight_errs, [])

    def test_220_char_insight_passes_schema(self):
        from jskc_runtime.schema_validation import validate_report_content_input
        draft = dict(self.draft)
        insight = "x" * 220
        draft["question_analysis"]["q01"]["insights"][0] = insight
        errs = validate_report_content_input(draft)
        insight_errs = [e for e in errs if "insights" in e["path"] and "q01" in e["path"]]
        self.assertEqual(insight_errs, [])

    def test_221_char_insight_passes_schema(self):
        from jskc_runtime.schema_validation import validate_report_content_input
        draft = dict(self.draft)
        insight = "x" * 221
        draft["question_analysis"]["q01"]["insights"][0] = insight
        errs = validate_report_content_input(draft)
        insight_errs = [e for e in errs if "insights" in e["path"] and "q01" in e["path"]]
        # Schema no longer enforces quality maxLength; long insight passes
        self.assertEqual(insight_errs, [])

    def test_validation_result_events_paired_with_attempts(self):
        outputs = [
            ("unvalidated_delta", '{"intro":"bad"}'),
            ("diagnostic", {"type": "schema_validation_result", "attempt": 0, "error_count": 30, "errors": []}),
            ("unvalidated_delta", '{"intro":"still bad"}'),
            ("diagnostic", {"type": "schema_validation_result", "attempt": 1, "error_count": 30, "errors": []}),
            ("unvalidated_delta", '{"intro":"final bad"}'),
            ("diagnostic", {"type": "schema_validation_result", "attempt": 2, "error_count": 30, "errors": []}),
        ]
        self._fake_stream_factory(outputs)
        with self.client.stream("POST", "/generate-draft-stream", json=self._base_payload()) as resp:
            events = [json.loads(line) for line in resp.iter_lines() if line]
        diagnostics = [ev for ev in events if ev.get("type") == "content.diagnostic"]
        results = [ev for ev in diagnostics if ev.get("payload", {}).get("type") == "schema_validation_result"]
        self.assertEqual(len(results), 3, events)
        attempts = [ev["payload"]["attempt"] for ev in results]
        self.assertEqual(attempts, [0, 1, 2])

    def test_exhausted_repair_returns_ai_output_repair_exhausted(self):
        from profiles.kangcai.producer_v2 import DraftGenerationError, AI_OUTPUT_REPAIR_EXHAUSTED
        outputs = [
            ("unvalidated_delta", '{"intro":"bad"}'),
            ("diagnostic", {"type": "schema_validation_result", "attempt": 0, "error_count": 30, "errors": []}),
            ("unvalidated_delta", '{"intro":"still bad"}'),
            ("diagnostic", {"type": "schema_validation_result", "attempt": 1, "error_count": 30, "errors": []}),
            ("unvalidated_delta", '{"intro":"final bad"}'),
            ("diagnostic", {"type": "schema_validation_result", "attempt": 2, "error_count": 30, "errors": []}),
        ]
        self._fake_stream_factory(
            outputs,
            final_error=DraftGenerationError(AI_OUTPUT_REPAIR_EXHAUSTED, "AI repair exhausted"),
        )
        with self.client.stream("POST", "/generate-draft-stream", json=self._base_payload()) as resp:
            events = [json.loads(line) for line in resp.iter_lines() if line]
        errors = [ev for ev in events if ev.get("type") == "error"]
        self.assertEqual(len(errors), 1, events)
        self.assertEqual(errors[0]["code"], "AI_OUTPUT_REPAIR_EXHAUSTED")

    def test_repaired_json_string_is_validated_without_reextracting_as_response(self):
        from profiles.kangcai import producer_v2 as kc

        class Message:
            content = '{"intro":"bad"}'

        class Choice:
            message = Message()

        class Response:
            choices = [Choice()]

        response = Response()
        setattr(response, "__kangcai_response_format__", "json_schema")
        repaired = json.dumps(self.draft, ensure_ascii=False)

        with (
            patch.object(kc, "_create_chat_completion", return_value=response),
            patch.object(kc, "_repair_json_draft", return_value=repaired),
        ):
            events = list(kc.kangcai_v2_stream_draft(
                self.questionnaire,
                product=self.meta["product"],
                region=self.meta["region"],
                survey_period=self.meta["survey_period"],
                sample_size=self.meta["valid_count"],
                service_unit=self.meta["service_provider"],
                theme=self.meta["theme"],
            ))

        completed = [payload for kind, payload in events if kind == "completed"]
        self.assertEqual(len(completed), 1)
        self.assertEqual(completed[0]["meta"]["valid_count"], self.meta["valid_count"])


# ---------------------------------------------------------------------------
# Schema-driven repair prompt tests (using real validate_report_content_input)
# ---------------------------------------------------------------------------

class RepairPromptLengthTests(unittest.TestCase):
    """Verify repair prompt uses validator/validator_value from real schema errors."""

    def test_repair_prompt_highlights_minLength_errors(self):
        from profiles.kangcai.producer_v2 import _build_repair_prompt
        _, errors = _make_length_errors()
        self.assertTrue(errors, "expected at least one real error")

        system, _user = _build_repair_prompt(
            invalid_json='{"meta":{}}',
            errors=errors,
            original_system_prompt="sys",
            original_user_prompt='{"instructions":"test"}',
        )
        # Must mention the actual minLength value from the schema (1 for intro)
        self.assertIn("1", system, "should mention actual minLength value")
        # Must reference reaching minimum length
        self.assertIn("扩充", system)

    def test_repair_prompt_handles_mixed_errors(self):
        from profiles.kangcai.producer_v2 import _build_repair_prompt
        _, errors = _make_mixed_errors()
        self.assertTrue(len(errors) >= 2, f"expected at least 2 errors, got {len(errors)}")

        system, _user = _build_repair_prompt(
            invalid_json='{"overview":123}',
            errors=errors,
            original_system_prompt="sys",
            original_user_prompt='{"instructions":"test"}',
        )
        # Should have length section for minLength errors
        self.assertIn("扩充", system)
        # Should also contain non-length error messages (type errors)
        self.assertTrue("is not of type" in system.lower() or "type" in system.lower())

    def test_repair_prompt_no_length_section_when_no_minLength_errors(self):
        from profiles.kangcai.producer_v2 import _build_repair_prompt
        errors = _make_non_length_errors()
        self.assertTrue(errors, "expected at least one real error")

        system, _user = _build_repair_prompt(
            invalid_json='{"overview":123}',
            errors=errors,
            original_system_prompt="sys",
            original_user_prompt='{"instructions":"test"}',
        )
        self.assertNotIn("扩充", system)

    def test_repair_prompt_handles_missing_validator_value(self):
        """Errors without validator_value should fall back to original message, not '0 字'."""
        from profiles.kangcai.producer_v2 import _build_repair_prompt
        errors = [
            {
                "path": "question_analysis/q01/intro",
                "message": "some error",
                "validator": "minLength",
                # validator_value intentionally missing
            },
        ]
        system, _user = _build_repair_prompt(
            invalid_json='{}',
            errors=errors,
            original_system_prompt="sys",
            original_user_prompt='{"instructions":"test"}',
        )
        # Must NOT generate "至少 0 字"
        self.assertNotIn("至少 0", system)
        self.assertNotIn("≥0", system)

    def test_repair_prompt_handles_empty_errors(self):
        from profiles.kangcai.producer_v2 import _build_repair_prompt
        system, _user = _build_repair_prompt(
            invalid_json='{}',
            errors=[],
            original_system_prompt="sys",
            original_user_prompt='{"instructions":"test"}',
        )
        # Should not crash; should produce valid text
        self.assertIn("错误列表", system.strip())

    def test_repair_prompt_each_error_once(self):
        """Each error should appear exactly once in the prompt."""
        from profiles.kangcai.producer_v2 import _build_repair_prompt
        _, errors = _make_length_errors()
        system, _user = _build_repair_prompt(
            invalid_json='{}',
            errors=errors,
            original_system_prompt="sys",
            original_user_prompt='{"instructions":"test"}',
        )
        for e in errors:
            path = e.get("path", "")
            count = system.count(path)
            self.assertEqual(count, 1, f"path '{path}' appeared {count} times, expected once")


# ---------------------------------------------------------------------------
# Schema-driven system prompt tests
# ---------------------------------------------------------------------------

class SystemPromptSchemaDrivenTests(unittest.TestCase):
    """System prompt length numbers must derive from canonical Schema."""

    def _system_prompt(self) -> str:
        from profiles.kangcai.producer_v2 import _build_kangcai_json_prompt
        questionnaire = {"question_count": 1, "questions": [
            {"number": 1, "question": "test", "total": 100,
             "options": [{"label": "A", "text": "opt", "count": 50, "pct": 50}]}
        ]}
        system, _user = _build_kangcai_json_prompt(
            questionnaire,
            theme="厄贝沙坦氢氯噻嗪片依从性与用药习惯的调研问卷-患者",
            product="测试产品",
            region="江苏",
            survey_period="2024",
            valid_count=100,
            service_provider="测试机构",
        )
        return system

    def test_system_prompt_contains_schema_derived_lengths(self):
        """Prompt numbers must match the live schema, not hand-written constants."""
        from jskc_runtime.schema_validation import load_report_content_input_schema
        schema = load_report_content_input_schema()
        # Read minLength from schema
        ov_len = schema["properties"]["overview"]["minLength"]
        intro_len = schema["properties"]["question_analysis"]["patternProperties"]["^q\\d{2}$"] \
            ["properties"]["intro"]["minLength"]
        ins_len = schema["properties"]["question_analysis"]["patternProperties"]["^q\\d{2}$"] \
            ["properties"]["insights"]["items"]["minLength"]

        system = self._system_prompt()
        self.assertIn(str(ov_len), system, f"overview minLength {ov_len} should appear in prompt")
        self.assertIn(str(intro_len), system, f"intro minLength {intro_len} should appear in prompt")
        self.assertIn(str(ins_len), system, f"insights minLength {ins_len} should appear in prompt")

    def test_system_prompt_uses_reach_minimum_language(self):
        """Use '达到最小字数' semantics, not '超过'."""
        system = self._system_prompt()
        self.assertIn("达到最小字数", system)

    def test_system_prompt_has_length_section(self):
        system = self._system_prompt()
        self.assertIn("字段长度硬性约束", system)
        self.assertIn("Schema 强制校验", system)

    def test_system_prompt_covers_all_required_fields(self):
        """Must mention: overview, background, objectives, intro, category_labels, insights."""
        system = self._system_prompt()
        for field in ("overview", "background", "objectives", "intro", "category_labels", "insights"):
            self.assertIn(field, system, f"system prompt should mention '{field}'")


# ---------------------------------------------------------------------------
# Behavior tests for retry strategy (not just constant assertions)
# ---------------------------------------------------------------------------

class RetryBehaviorTests(unittest.TestCase):
    """Test the actual retry behavior, not just the constant value."""

    def setUp(self):
        full = json.loads((PKG_TESTS_ROOT / "master-content.json").read_text(encoding="utf-8"))
        self.master = _load_master_input()
        self.master_meta = full["meta"]
        self.master_theme = self.master_meta["theme"]
        self.master_valid_count = self.master_meta["valid_count"]
        self.master_region = self.master_meta["region"]
        self.master_survey_period = self.master_meta["survey_period"]
        self.questionnaire = _load_master_questionnaire()

    def _make_response(self, text: str):
        class Msg:
            content = text
        class Ch:
            message = Msg()
        class Resp:
            choices = [Ch()]
        return Resp()

    def test_third_repair_succeeds_and_emits_completed(self):
        """When repair on attempt 2 (third call) produces valid JSON, completed is emitted."""
        from profiles.kangcai import producer_v2 as kc

        valid_json = json.dumps(self.master, ensure_ascii=False)

        repair_calls = [0]

        def fake_create_chat(*args, **kwargs):
            return self._make_response('{"overview":"too short"}')

        def fake_repair(client, *, model, invalid_json, errors,
                        original_system_prompt, original_user_prompt):
            repair_calls[0] += 1
            if repair_calls[0] < 3:
                return '{"overview":"still too short"}'
            return valid_json

        with (
            patch.object(kc, "_create_chat_completion", side_effect=fake_create_chat),
            patch.object(kc, "_repair_json_draft", side_effect=fake_repair),
        ):
            events = list(kc.kangcai_v2_stream_draft(
                self.questionnaire,
                product="厄贝沙坦氢氯噻嗪片",
                region=self.master_region,
                survey_period=self.master_survey_period,
                sample_size=self.master_valid_count,
                service_unit="江苏康彩生物科技有限公司",
                theme=self.master_theme,
            ))

        # 3rd repair succeeded (repair_calls = 3 = _MAX_SCHEMA_REPAIR_ATTEMPTS)
        self.assertEqual(repair_calls[0], kc._MAX_SCHEMA_REPAIR_ATTEMPTS,
                         f"expected {kc._MAX_SCHEMA_REPAIR_ATTEMPTS} repair calls, got {repair_calls[0]}")
        # Should emit completed
        completed = [p for k, p in events if k == "completed"]
        self.assertEqual(len(completed), 1, "should emit one completed event")
        # Should have diagnostic events for each attempt
        diagnostics = [p for k, p in events if k == "diagnostic" and p.get("type") == "schema_validation_result"]
        self.assertGreaterEqual(len(diagnostics), 1)

    def test_exhausted_all_repairs_raises(self):
        """When all MAX_REPAIR_ATTEMPTS repairs fail, AI_OUTPUT_REPAIR_EXHAUSTED is raised."""
        from profiles.kangcai import producer_v2 as kc
        from profiles.kangcai.producer_v2 import DraftGenerationError, AI_OUTPUT_REPAIR_EXHAUSTED

        repair_calls = [0]

        def fake_repair(client, *, model, invalid_json, errors,
                        original_system_prompt, original_user_prompt):
            repair_calls[0] += 1
            return '{"overview":"still too short"}'  # Always invalid

        with (
            patch.object(kc, "_create_chat_completion", return_value=self._make_response('{"overview":"bad"}')),
            patch.object(kc, "_repair_json_draft", side_effect=fake_repair),
        ):
            with self.assertRaises(DraftGenerationError) as ctx:
                list(kc.kangcai_v2_stream_draft(
                    self.questionnaire,
                    product="厄贝沙坦氢氯噻嗪片",
                    region=self.master_region,
                    survey_period=self.master_survey_period,
                    sample_size=self.master_valid_count,
                    service_unit="江苏康彩生物科技有限公司",
                    theme=self.master_theme,
                ))
            self.assertEqual(ctx.exception.code, AI_OUTPUT_REPAIR_EXHAUSTED)

        # _MAX_SCHEMA_REPAIR_ATTEMPTS repairs should have been attempted
        self.assertEqual(repair_calls[0], kc._MAX_SCHEMA_REPAIR_ATTEMPTS)

    def test_completed_only_after_schema_and_preflight_pass(self):
        """completed is emitted only after schema validation AND envelope build both pass."""
        from profiles.kangcai import producer_v2 as kc

        valid_json = json.dumps(self.master, ensure_ascii=False)

        with (
            patch.object(kc, "_create_chat_completion", return_value=self._make_response(valid_json)),
        ):
            events = list(kc.kangcai_v2_stream_draft(
                self.questionnaire,
                product="厄贝沙坦氢氯噻嗪片",
                region=self.master_region,
                survey_period=self.master_survey_period,
                sample_size=self.master_valid_count,
                service_unit="江苏康彩生物科技有限公司",
                theme=self.master_theme,
            ))

        completed = [p for k, p in events if k == "completed"]
        self.assertEqual(len(completed), 1, "should emit completed when both schema and preflight pass")

        # Verify completed content includes authoritative meta injection
        self.assertEqual(completed[0]["meta"]["valid_count"], self.master_valid_count)

    def test_repair_attempts_never_exceed_max(self):
        """Repair loop must stop at _MAX_SCHEMA_REPAIR_ATTEMPTS."""
        from profiles.kangcai import producer_v2 as kc
        from profiles.kangcai.producer_v2 import DraftGenerationError

        repair_calls = [0]

        def fake_repair(client, *, model, invalid_json, errors,
                        original_system_prompt, original_user_prompt):
            repair_calls[0] += 1
            return '{"overview":"still bad"}'

        with (
            patch.object(kc, "_create_chat_completion", return_value=self._make_response('{"overview":"bad"}')),
            patch.object(kc, "_repair_json_draft", side_effect=fake_repair),
        ):
            try:
                list(kc.kangcai_v2_stream_draft(
                    self.questionnaire,
                    product="厄贝沙坦氢氯噻嗪片",
                    region=self.master_region,
                    survey_period=self.master_survey_period,
                    sample_size=self.master_valid_count,
                    service_unit="江苏康彩生物科技有限公司",
                    theme=self.master_theme,
                ))
            except DraftGenerationError:
                pass

        self.assertLessEqual(repair_calls[0], kc._MAX_SCHEMA_REPAIR_ATTEMPTS)


if __name__ == "__main__":
    unittest.main()
