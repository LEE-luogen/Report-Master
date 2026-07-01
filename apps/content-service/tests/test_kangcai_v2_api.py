"""Phase 4-5 tests: kangcai v2 producer, generic draft API, format mismatch.

These tests exercise the content-service against the new v2 surface
without leaving v1 / Fix-JLK behaviour observable to the user.
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

# Ensure ``jskc_runtime`` resolves via PYTHONPATH (the test runner sets
# PYTHONPATH=packages/jskc-runtime/src when invoked from the worktree).
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app as app_module  # noqa: E402
from app import app  # noqa: E402

PKG_TESTS_ROOT = Path(__file__).resolve().parents[3] / "packages" / "jskc-runtime" / "tests" / "fixtures"


def _load_master_input() -> dict:
    """Strip platform-only fields from master-content.json to get an AI input."""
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
    """Parse master xlsx via jskc_runtime so the schema matches the API."""
    from jskc_runtime.questionnaire import parse_sheet
    parsed = parse_sheet(PKG_TESTS_ROOT / "master-questionnaire.xlsx")
    # Convert to the API's wire format (numbers + nested options).
    out = {"question_count": parsed["question_count"], "questions": []}
    for q in parsed["questions"]:
        out["questions"].append({
            "number": q["number"],
            "question": q["text"],
            "total": q["total"],
            "options": [
                {
                    "label": o["label"],
                    "text": o["text"],
                    "count": o["count"],
                    "pct": o["pct"],
                }
                for o in q["options"]
            ],
        })
    return out


class KangcaiV2GenerateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)
        self.questionnaire = _load_master_questionnaire()
        self.draft = _load_master_input()
        self.meta = self.draft["meta"]

    def test_generate_v2_json_success(self):
        resp = self.client.post(
            "/generate",
            json={
                "questionnaire": self.questionnaire,
                "profile_id": "jiangsu-kangcai-patient-questionnaire",
                "profile_version": "2.0.0",
                "draft": {"format": "json", "content": self.draft},
                "theme": self.meta["theme"],
                "product": self.meta["product"],
                "region": self.meta["region"],
                "survey_period": self.meta["survey_period"],
                "sample_size": self.meta["valid_count"],
                "service_unit": self.meta["service_provider"],
            },
        )
        self.assertEqual(resp.status_code, 200, resp.text)
        env = resp.json()["data"]
        self.assertEqual(env["profile_version"], "2.0.0")
        self.assertEqual(env["content_schema"], "jiangsu-kangcai-content-v2")
        self.assertEqual(env["renderer_id"], "kangcai-docx-v2")
        self.assertEqual(env["meta"]["theme"], self.meta["theme"])
        self.assertEqual(env["meta"]["sample_size"], self.meta["valid_count"])

    def test_generate_rejects_markdown_for_v2(self):
        resp = self.client.post(
            "/generate",
            json={
                "questionnaire": self.questionnaire,
                "profile_id": "jiangsu-kangcai-patient-questionnaire",
                "profile_version": "2.0.0",
                "draft": {"format": "markdown", "content": "# stub markdown body"},
            },
        )
        self.assertEqual(resp.status_code, 400, resp.text)
        self.assertEqual(resp.json()["error"]["code"], "DRAFT_FORMAT_MISMATCH")

    def test_generate_rejects_extra_field_in_input(self):
        bad = dict(self.draft)
        bad["unknown_field"] = "not allowed"
        resp = self.client.post(
            "/generate",
            json={
                "questionnaire": self.questionnaire,
                "profile_id": "jiangsu-kangcai-patient-questionnaire",
                "profile_version": "2.0.0",
                "draft": {"format": "json", "content": bad},
                "theme": self.meta["theme"],
                "product": self.meta["product"],
                "region": self.meta["region"],
                "survey_period": self.meta["survey_period"],
                "sample_size": self.meta["valid_count"],
                "service_unit": self.meta["service_provider"],
            },
        )
        self.assertEqual(resp.status_code, 400, resp.text)
        self.assertEqual(resp.json()["error"]["code"], "CONTENT_PREFLIGHT_FAILED")

    def test_generate_accepts_json_string_draft(self):
        resp = self.client.post(
            "/generate",
            json={
                "questionnaire": self.questionnaire,
                "profile_id": "jiangsu-kangcai-patient-questionnaire",
                "profile_version": "2.0.0",
                "draft": {
                    "format": "json",
                    "content": "```json\n" + json.dumps(self.draft, ensure_ascii=False) + "\n```",
                },
                "theme": self.meta["theme"],
                "product": self.meta["product"],
                "region": self.meta["region"],
                "survey_period": self.meta["survey_period"],
                "sample_size": self.meta["valid_count"],
                "service_unit": self.meta["service_provider"],
            },
        )
        self.assertEqual(resp.status_code, 200, resp.text)


class KangcaiV2ContractControlTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)
        self.questionnaire = _load_master_questionnaire()
        self.draft = _load_master_input()
        self.meta = self.draft["meta"]

    def test_prompt_contains_full_json_skeleton_and_constraints(self):
        from profiles.kangcai import producer_v2 as kc

        system, user = kc._build_kangcai_json_prompt(
            self.questionnaire,
            theme=self.meta["theme"],
            product=self.meta["product"],
            region=self.meta["region"],
            survey_period=self.meta["survey_period"],
            valid_count=self.meta["valid_count"],
            service_provider=self.meta["service_provider"],
        )
        self.assertIn('"meta"', system)
        self.assertIn('"question_analysis"', system)
        self.assertIn('"strengths"', system)
        self.assertIn('"title": "string"', system)
        self.assertIn('"body": "string"', system)
        self.assertIn("禁止顶层 intro", system)
        self.assertIn("都是对象数组，不是字符串", system)
        self.assertIn("question_ref 精确一致", system)
        self.assertIn("server_controlled_meta", user)

    def test_generate_overrides_ai_meta_deterministically(self):
        bad_meta = json.loads(json.dumps(self.draft, ensure_ascii=False))
        bad_meta["meta"] = {
            "theme": "AI伪造主题",
            "product": "AI伪造产品",
            "region": "AI伪造地区",
            "survey_period": "AI伪造周期",
            "valid_count": 999999,
            "service_provider": "AI伪造服务商",
        }
        resp = self.client.post(
            "/generate",
            json={
                "questionnaire": self.questionnaire,
                "profile_id": "jiangsu-kangcai-patient-questionnaire",
                "profile_version": "2.0.0",
                "draft": {"format": "json", "content": bad_meta},
                "theme": self.meta["theme"],
                "product": self.meta["product"],
                "region": self.meta["region"],
                "survey_period": self.meta["survey_period"],
                "sample_size": self.meta["valid_count"],
                "service_unit": self.meta["service_provider"],
            },
        )
        self.assertEqual(resp.status_code, 200, resp.text)
        env = resp.json()["data"]
        self.assertEqual(env["meta"]["theme"], self.meta["theme"])
        self.assertEqual(env["meta"]["product"], self.meta["product"])
        self.assertEqual(env["meta"]["region"], self.meta["region"])
        self.assertEqual(env["meta"]["sample_size"], self.meta["valid_count"])
        self.assertEqual(env["meta"]["service_provider"], self.meta["service_provider"])

    def test_invalid_fixture_reports_all_key_paths(self):
        bad = json.loads((ROOT / "tests" / "fixtures" / "kangcai_v2_invalid_real_failure_shape.json").read_text(encoding="utf-8"))
        resp = self.client.post(
            "/generate",
            json={
                "questionnaire": self.questionnaire,
                "profile_id": "jiangsu-kangcai-patient-questionnaire",
                "profile_version": "2.0.0",
                "draft": {"format": "json", "content": bad},
                "theme": self.meta["theme"],
                "product": self.meta["product"],
                "region": self.meta["region"],
                "survey_period": self.meta["survey_period"],
                "sample_size": self.meta["valid_count"],
                "service_unit": self.meta["service_provider"],
            },
        )
        self.assertEqual(resp.status_code, 400, resp.text)
        details = resp.json()["error"]["details"]
        joined = json.dumps(details, ensure_ascii=False)
        self.assertIn("intro", joined)
        self.assertIn("question_analysis/q01", joined)
        self.assertIn("summary/strengths", joined)
        self.assertIn("summary/gaps", joined)
        self.assertIn("summary/recommendations", joined)
        self.assertIn("summary/outlook", joined)
        self.assertGreaterEqual(len(details), 6)

    def test_stream_schema_failure_triggers_repair_then_success(self):
        from scripts.profile_registry import get_profile_versioned
        entry = get_profile_versioned("jiangsu-kangcai-patient-questionnaire", "2.0.0")
        calls = {"count": 0}

        def fake_stream(*args, **kwargs):
            calls["count"] += 1
            yield ("unvalidated_delta", '{"intro":"bad"}')
            yield ("diagnostic", {"type": "schema_repair_attempted", "attempt": 1, "error_count": 30})
            yield ("completed", self.draft)

        original = entry.draft_stream_generator
        entry.draft_stream_generator = fake_stream
        try:
            with self.client.stream(
                "POST",
                "/generate-draft-stream",
                json={
                    "questionnaire": self.questionnaire,
                    "profile_id": "jiangsu-kangcai-patient-questionnaire",
                    "profile_version": "2.0.0",
                    "theme": self.meta["theme"],
                    "product": self.meta["product"],
                    "region": self.meta["region"],
                    "survey_period": self.meta["survey_period"],
                    "sample_size": self.meta["valid_count"],
                    "service_unit": self.meta["service_provider"],
                },
            ) as resp:
                events = [json.loads(line) for line in resp.iter_lines() if line]
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(calls["count"], 1)
            self.assertEqual(events[0]["type"], "content.unvalidated_delta")
            self.assertEqual(events[1]["type"], "content.diagnostic")
            self.assertEqual(events[-1]["type"], "content.completed")
        finally:
            entry.draft_stream_generator = original

    def test_stream_schema_failure_never_emits_completed(self):
        from scripts.profile_registry import get_profile_versioned
        entry = get_profile_versioned("jiangsu-kangcai-patient-questionnaire", "2.0.0")

        def fake_stream(*args, **kwargs):
            yield ("unvalidated_delta", '{"intro":"bad"}')
            raise ValueError("AI returned JSON failed schema validation: 30 error(s); all: $: Additional properties are not allowed")

        original = entry.draft_stream_generator
        entry.draft_stream_generator = fake_stream
        try:
            with self.client.stream(
                "POST",
                "/generate-draft-stream",
                json={
                    "questionnaire": self.questionnaire,
                    "profile_id": "jiangsu-kangcai-patient-questionnaire",
                    "profile_version": "2.0.0",
                    "theme": self.meta["theme"],
                    "product": self.meta["product"],
                    "region": self.meta["region"],
                    "survey_period": self.meta["survey_period"],
                },
            ) as resp:
                events = [json.loads(line) for line in resp.iter_lines() if line]
            self.assertEqual(resp.status_code, 200)
            self.assertTrue(any(ev["type"] == "error" for ev in events))
            self.assertFalse(any(ev["type"] == "content.completed" for ev in events))
        finally:
            entry.draft_stream_generator = original

    def test_valid_json_passes_schema_preflight_and_build_envelope(self):
        from jskc_runtime.schema_validation import validate_report_content_input
        from profiles.kangcai.producer_v2 import generate_kangcai_v2_envelope

        self.assertEqual(validate_report_content_input(self.draft), [])
        env = generate_kangcai_v2_envelope(
            self.questionnaire,
            {},
            self.draft,
            theme=self.meta["theme"],
            product=self.meta["product"],
            region=self.meta["region"],
            survey_period=self.meta["survey_period"],
            sample_size=self.meta["valid_count"],
            service_unit=self.meta["service_provider"],
        )
        self.assertEqual(env["contract_version"], "report-content-envelope-v1")
        self.assertEqual(env["quality"]["status"], "passed")


class GenerateDraftEndpointTests(unittest.TestCase):
    """Phase 4: /generate-draft works for both profiles' draft_format
    discriminators. We don't hit the live OpenAI here — we monkeypatch
    the kangcai v2 stream generator and verify routing only.
    """

    def setUp(self) -> None:
        self.client = TestClient(app)
        self.questionnaire = _load_master_questionnaire()
        self.draft = _load_master_input()
        self.meta = self.draft["meta"]

    def test_kangcai_v2_draft_routes_to_json_generator(self):
        from profiles.kangcai import producer_v2 as kc

        fake_called = {"count": 0}

        def fake_generator(*args, **kwargs):
            fake_called["count"] += 1
            return self.draft

        original = kc.kangcai_v2_generate_draft
        # Replace the generator slot on the registered profile entry.
        from scripts.profile_registry import get_profile_versioned
        entry = get_profile_versioned("jiangsu-kangcai-patient-questionnaire", "2.0.0")
        entry.draft_generator = fake_generator
        try:
            resp = self.client.post(
                "/generate-draft",
                json={
                    "questionnaire": self.questionnaire,
                    "profile_id": "jiangsu-kangcai-patient-questionnaire",
                    "profile_version": "2.0.0",
                    "theme": self.meta["theme"],
                    "product": self.meta["product"],
                    "region": self.meta["region"],
                    "survey_period": self.meta["survey_period"],
                    "sample_size": self.meta["valid_count"],
                    "service_unit": self.meta["service_provider"],
                },
            )
            self.assertEqual(resp.status_code, 200, resp.text)
            data = resp.json()["data"]
            self.assertEqual(data["format"], "json")
            self.assertEqual(data["profile_version"], "2.0.0")
            self.assertEqual(fake_called["count"], 1)
        finally:
            entry.draft_generator = original

    def test_unknown_profile_returns_400(self):
        resp = self.client.post(
            "/generate-draft",
            json={
                "questionnaire": self.questionnaire,
                "profile_id": "not-a-real-profile",
            },
        )
        self.assertEqual(resp.status_code, 400, resp.text)


class GenerateDraftStreamFormatDiscriminatorTests(unittest.TestCase):
    """Phase 4: streaming events MUST carry a ``format`` field."""

    def setUp(self) -> None:
        self.client = TestClient(app)
        self.questionnaire = _load_master_questionnaire()
        self.draft = _load_master_input()
        self.meta = self.draft["meta"]

    def test_kangcai_v2_stream_events_carry_json_format(self):
        # Replace the stream generator with a deterministic iterator.
        from scripts.profile_registry import get_profile_versioned
        entry = get_profile_versioned("jiangsu-kangcai-patient-questionnaire", "2.0.0")

        def fake_stream(*args, **kwargs):
            yield ("delta", '{"meta": ')
            yield ("delta", '{}}')
            yield ("completed", self.draft)

        original = entry.draft_stream_generator
        entry.draft_stream_generator = fake_stream
        try:
            with self.client.stream(
                "POST",
                "/generate-draft-stream",
                json={
                    "questionnaire": self.questionnaire,
                    "profile_id": "jiangsu-kangcai-patient-questionnaire",
                    "profile_version": "2.0.0",
                    "theme": self.meta["theme"],
                    "product": self.meta["product"],
                    "region": self.meta["region"],
                    "survey_period": self.meta["survey_period"],
                },
            ) as resp:
                self.assertEqual(resp.status_code, 200)
                events = []
                for line in resp.iter_lines():
                    if line:
                        events.append(json.loads(line))
            self.assertTrue(events)
            for ev in events:
                self.assertEqual(ev["format"], "json")
            # Last event must be completed
            self.assertEqual(events[-1]["type"], "content.completed")
        finally:
            entry.draft_stream_generator = original


class FixJlkRegressionTests(unittest.TestCase):
    """Phase 4 must not regress Fix-JLK Markdown profile behaviour.

    We register the profile and confirm routing still selects
    ``draft_format='markdown'`` for it.
    """

    def test_fix_jlk_profile_still_registered_as_markdown(self):
        from scripts.profile_registry import get_profile
        entry = get_profile("fix-jlk-patient-questionnaire")
        self.assertEqual(entry.draft_format, "markdown")

    def test_kangcai_default_is_v2(self):
        from scripts.profile_registry import get_profile
        entry = get_profile("jiangsu-kangcai-patient-questionnaire")
        # Phase 10: v2 is now the default
        self.assertEqual(entry.content_schema, "jiangsu-kangcai-content-v2")


if __name__ == "__main__":
    unittest.main()
