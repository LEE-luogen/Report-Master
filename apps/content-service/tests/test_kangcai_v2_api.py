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

    def test_kangcai_default_remains_v1(self):
        from scripts.profile_registry import get_profile
        entry = get_profile("jiangsu-kangcai-patient-questionnaire")
        # v1 producer is still default; v2 is only reachable by version
        self.assertEqual(entry.content_schema, "jiangsu-kangcai-content-v1")


if __name__ == "__main__":
    unittest.main()
