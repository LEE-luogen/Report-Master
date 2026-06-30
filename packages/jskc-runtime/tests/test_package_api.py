"""Phase-1 smoke tests for the package public surface.

These are *new* tests (not migrated from the Skill). They prove that:

  * ``jskc_runtime`` imports without sys.path tricks.
  * Public constants (versions, resource paths) resolve correctly.
  * ``build_envelope()`` produces a v2 envelope that satisfies the
    documented contract identifiers and lets ``render_validated()``
    succeed end-to-end on the master fixture.
  * ``build_payload()`` rejects missing ``category_labels`` instead of
    falling back to ``分类N`` placeholders (the strict guard requested
    in Phase 1).
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import jskc_runtime
from jskc_runtime import (
    INTEGRITY_MANIFEST_PATH,
    PACKAGE_ROOT,
    RUNTIME_VERSION,
    TEMPLATE_PATH,
    THEME_LIBRARY_PATH,
    build_envelope,
    render_validated,
)
from jskc_runtime.api import (
    CONTENT_SCHEMA,
    ENVELOPE_CONTRACT,
    PROFILE_ID,
    PROFILE_VERSION,
    RENDERER_ID,
)
from jskc_runtime.errors import PayloadIntegrityError
from jskc_runtime.payload import build as build_payload
from jskc_runtime.questionnaire import parse_sheet
from jskc_runtime.theme_library import find_theme, load_library

FIX = Path(__file__).resolve().parent / "fixtures"


class PackageImportSmokeTests(unittest.TestCase):
    def test_runtime_version_is_v2(self):
        self.assertEqual(RUNTIME_VERSION, "2.0.0")

    def test_resource_paths_exist(self):
        self.assertTrue(THEME_LIBRARY_PATH.exists())
        self.assertTrue(TEMPLATE_PATH.exists())
        self.assertTrue(INTEGRITY_MANIFEST_PATH.exists())

    def test_package_root_resolves_to_jskc_runtime(self):
        self.assertEqual(PACKAGE_ROOT.name, "jskc_runtime")

    def test_no_sys_path_insert_in_package(self):
        """Phase-1 hard rule: migrated modules use relative imports only."""
        for src in PACKAGE_ROOT.glob("*.py"):
            text = src.read_text(encoding="utf-8")
            self.assertNotIn("sys.path.insert", text,
                             f"{src.name} contains forbidden sys.path.insert")


class ApiContractIdentifiersTests(unittest.TestCase):
    def test_profile_identifiers(self):
        self.assertEqual(PROFILE_ID, "jiangsu-kangcai-patient-questionnaire")
        self.assertEqual(PROFILE_VERSION, "2.0.0")
        self.assertEqual(CONTENT_SCHEMA, "jiangsu-kangcai-content-v2")
        self.assertEqual(RENDERER_ID, "kangcai-docx-v2")
        self.assertEqual(ENVELOPE_CONTRACT, "report-content-envelope-v1")


class BuildEnvelopeMasterFixtureTests(unittest.TestCase):
    def setUp(self) -> None:
        self.content = json.loads((FIX / "master-content.json").read_text(encoding="utf-8"))
        self.quest = parse_sheet(FIX / "master-questionnaire.xlsx")
        self.theme_name = self.content["meta"]["theme"]

    def test_envelope_shape(self):
        env = build_envelope(
            questionnaire=self.quest,
            report_content=self.content,
            theme_name=self.theme_name,
        )
        self.assertEqual(env["contract_version"], ENVELOPE_CONTRACT)
        self.assertEqual(env["profile_id"], PROFILE_ID)
        self.assertEqual(env["profile_version"], PROFILE_VERSION)
        self.assertEqual(env["content_schema"], CONTENT_SCHEMA)
        self.assertEqual(env["renderer_id"], RENDERER_ID)
        self.assertEqual(env["meta"]["theme"], self.theme_name)
        self.assertEqual(env["meta"]["sample_size"], self.content["meta"]["valid_count"])
        self.assertEqual(env["quality"]["status"], "passed")
        self.assertEqual(env["quality"]["errors"], [])

    def test_overrides_beat_ai_meta(self):
        # service_provider is not cross-checked against body text, so this
        # exercises the override hierarchy without tripping the
        # ``meta.region vs body`` P1-1 detector.
        env = build_envelope(
            questionnaire=self.quest,
            report_content=self.content,
            theme_name=self.theme_name,
            overrides={"service_provider": "覆盖后的服务提供方-江苏康彩生物科技有限公司"},
        )
        self.assertEqual(
            env["meta"]["service_provider"],
            "覆盖后的服务提供方-江苏康彩生物科技有限公司",
        )
        # but the AI's brand must always be discarded in favour of theme library
        theme = find_theme(load_library(), self.theme_name)
        self.assertEqual(env["meta"]["brand"], theme["brand"])

    def test_end_to_end_render_validated(self):
        env = build_envelope(
            questionnaire=self.quest,
            report_content=self.content,
            theme_name=self.theme_name,
        )
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "out.docx"
            report = render_validated(envelope=env, output_path=out_path)
            self.assertTrue(report["passed"], report.get("errors"))
            self.assertTrue(out_path.exists())


class PayloadStrictGuardTests(unittest.TestCase):
    def setUp(self) -> None:
        self.content = json.loads((FIX / "master-content.json").read_text(encoding="utf-8"))
        self.quest = parse_sheet(FIX / "master-questionnaire.xlsx")
        self.theme = find_theme(load_library(), self.content["meta"]["theme"])

    def test_missing_category_labels_raise(self):
        """Phase-1 hard rule: no '分类N' fallback may reach production output."""
        # Wipe q01's labels — preflight would catch this, but we call the
        # internal builder directly to prove the strict guard.
        first_ref = self.theme["questions"][0]["question_ref"]
        self.content["question_analysis"][first_ref]["category_labels"] = []
        with self.assertRaises(PayloadIntegrityError) as ctx:
            build_payload(self.content, self.quest, self.theme)
        self.assertIn("category_labels", ctx.exception.location or "")

    def test_payload_contains_no_default_category_placeholder(self):
        """Ensure no rendered row category string starts with '分类'."""
        env = build_envelope(
            questionnaire=self.quest,
            report_content=self.content,
            theme_name=self.theme["theme"],
        )
        for dim in env["content"]["dimensions"]:
            for q in dim["questions"]:
                for row in q["rows"]:
                    self.assertFalse(
                        str(row["category"]).startswith("分类"),
                        f"{q['ref']} row category '{row['category']}' looks like a fallback placeholder",
                    )


if __name__ == "__main__":
    unittest.main()
