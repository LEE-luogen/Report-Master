"""Regression tests for valid_count, schema length limits, error codes and diagnostics.
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from typing import Any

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

    def test_221_char_insight_fails_schema(self):
        from jskc_runtime.schema_validation import validate_report_content_input
        draft = dict(self.draft)
        insight = "x" * 221
        draft["question_analysis"]["q01"]["insights"][0] = insight
        errs = validate_report_content_input(draft)
        insight_errs = [e for e in errs if "insights" in e["path"] and "q01" in e["path"]]
        self.assertTrue(insight_errs)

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


if __name__ == "__main__":
    unittest.main()
