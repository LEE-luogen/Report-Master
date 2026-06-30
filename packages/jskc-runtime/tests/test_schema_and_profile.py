"""Phase-3 tests: dual schemas, registry, sync tool, profile v2."""
from __future__ import annotations

import copy
import json
import subprocess
import sys
import unittest
from pathlib import Path

from jskc_runtime import PACKAGE_ROOT, build_envelope
from jskc_runtime.api import (
    CONTENT_SCHEMA,
    PROFILE_ID,
    PROFILE_VERSION,
    RENDERER_ID,
)
from jskc_runtime.questionnaire import parse_sheet
from jskc_runtime.schema_validation import (
    CONTENT_SCHEMA_PATH,
    INPUT_SCHEMA_PATH,
    validate_envelope_content,
    validate_report_content_input,
)

WORKTREE_ROOT = PACKAGE_ROOT.parents[3]


def _find_monorepo_root() -> Path | None:
    """Locate the Report Master monorepo root by searching ancestors for
    ``apps/web/report-contracts``.

    Returns ``None`` when this test runs from an isolated, exported
    standalone Skill (no surrounding monorepo). Tests that depend on
    monorepo-only artifacts are skipped in that case, so the very same
    test file is the single source of truth for both environments.
    """
    here = Path(__file__).resolve()
    for anc in [here.parent, *here.parents]:
        if (anc / "apps" / "web" / "report-contracts").is_dir():
            return anc
    return None


MONOREPO_ROOT = _find_monorepo_root()
MONOREPO_AVAILABLE = MONOREPO_ROOT is not None
_REASON = "requires the Report Master monorepo (skipped in isolated Skill export)"

if MONOREPO_AVAILABLE:
    PROFILE_V2_DIR = (
        MONOREPO_ROOT
        / "apps"
        / "web"
        / "report-contracts"
        / "profiles"
        / "jiangsu-kangcai-patient-questionnaire"
        / "v2"
    )
    REGISTRY_PATH = (
        MONOREPO_ROOT
        / "apps"
        / "web"
        / "report-contracts"
        / "registry"
        / "profiles.json"
    )
    SYNC_TOOL = MONOREPO_ROOT / "packages" / "jskc-runtime" / "tools" / "sync_jskc_contracts.py"
else:  # isolated export: placeholders never read (classes are skipped)
    PROFILE_V2_DIR = WORKTREE_ROOT / "_missing_"
    REGISTRY_PATH = WORKTREE_ROOT / "_missing_"
    SYNC_TOOL = WORKTREE_ROOT / "_missing_"

FIX = Path(__file__).resolve().parent / "fixtures"


class SchemaFilesPresenceTests(unittest.TestCase):
    def test_package_schemas_exist(self):
        self.assertTrue(INPUT_SCHEMA_PATH.exists())
        self.assertTrue(CONTENT_SCHEMA_PATH.exists())

    @unittest.skipUnless(MONOREPO_AVAILABLE, _REASON)
    def test_profile_v2_files_exist(self):
        self.assertTrue((PROFILE_V2_DIR / "profile.json").exists())
        self.assertTrue((PROFILE_V2_DIR / "report-content-input.schema.json").exists())
        self.assertTrue((PROFILE_V2_DIR / "content.schema.json").exists())


@unittest.skipUnless(MONOREPO_AVAILABLE, _REASON)
class ProfileV2RegistrationTests(unittest.TestCase):
    def setUp(self):
        self.registry = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
        self.profile = json.loads((PROFILE_V2_DIR / "profile.json").read_text(encoding="utf-8"))

    def test_registry_lists_both_versions(self):
        kc = self.registry["profiles"][PROFILE_ID]
        self.assertIn("1.0.0", kc["versions"])
        self.assertIn("2.0.0", kc["versions"])

    def test_registry_default_is_v2(self):
        kc = self.registry["profiles"][PROFILE_ID]
        # Phase 10 flip: v1 runtime implementation deleted, v2 is the sole
        # production path, so the registry default must point at 2.0.0.
        self.assertEqual(kc["default_version"], PROFILE_VERSION)
        self.assertEqual(kc["default_version"], "2.0.0")

    def test_registry_default_matches_api_constants(self):
        """Cross-layer drift guard: registry default must equal the
        package's authoritative PROFILE_VERSION."""
        kc = self.registry["profiles"][PROFILE_ID]
        default_rel = kc["versions"][kc["default_version"]]
        default_profile = json.loads(
            (REGISTRY_PATH.parents[1] / default_rel / "profile.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(default_profile["profile_id"], PROFILE_ID)
        self.assertEqual(default_profile["profile_version"], PROFILE_VERSION)
        self.assertEqual(default_profile["content_schema"], CONTENT_SCHEMA)
        self.assertEqual(default_profile["renderer_id"], RENDERER_ID)

    def test_profile_v2_identifiers(self):
        self.assertEqual(self.profile["profile_id"], PROFILE_ID)
        self.assertEqual(self.profile["profile_version"], PROFILE_VERSION)
        self.assertEqual(self.profile["content_schema"], CONTENT_SCHEMA)
        self.assertEqual(self.profile["renderer_id"], RENDERER_ID)
        self.assertEqual(self.profile["draft_format"], "json")


@unittest.skipUnless(MONOREPO_AVAILABLE, _REASON)
class SyncToolTests(unittest.TestCase):
    def test_check_passes_after_initial_write(self):
        # Re-run the writer (idempotent) then --check
        write = subprocess.run(
            [sys.executable, str(SYNC_TOOL)],
            cwd=str(WORKTREE_ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(write.returncode, 0, write.stderr)
        check = subprocess.run(
            [sys.executable, str(SYNC_TOOL), "--check"],
            cwd=str(WORKTREE_ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(check.returncode, 0, check.stdout + check.stderr)
        self.assertIn("OK", check.stdout)

    def test_check_detects_drift(self):
        target = PROFILE_V2_DIR / "report-content-input.schema.json"
        original = target.read_text(encoding="utf-8")
        try:
            tampered = json.loads(original)
            tampered["title"] = "TAMPERED — must fail --check"
            target.write_text(json.dumps(tampered, ensure_ascii=False, indent=2), encoding="utf-8")
            check = subprocess.run(
                [sys.executable, str(SYNC_TOOL), "--check"],
                cwd=str(WORKTREE_ROOT),
                capture_output=True,
                text=True,
            )
            self.assertEqual(check.returncode, 2)
            self.assertIn("drift", check.stdout.lower())
        finally:
            target.write_text(original, encoding="utf-8")


class InputSchemaValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        # Master fixture's full content.json contains everything; strip the
        # platform-controlled fields to derive a valid AI input.
        self.full = json.loads((FIX / "master-content.json").read_text(encoding="utf-8"))
        self.input_only = {
            "meta": self.full["meta"],
            "overview": self.full["overview"],
            "background": self.full["background"],
            "objectives": self.full["objectives"],
            "question_analysis": self.full["question_analysis"],
            "summary": self.full["summary"],
        }

    def test_master_input_passes(self):
        errs = validate_report_content_input(self.input_only)
        self.assertEqual(errs, [])

    def test_extra_property_rejected(self):
        data = copy.deepcopy(self.input_only)
        data["unknown_field"] = "should not be allowed"
        errs = validate_report_content_input(data)
        self.assertTrue(any("unknown_field" in e["message"] for e in errs))

    def test_short_overview_rejected(self):
        data = copy.deepcopy(self.input_only)
        data["overview"] = "短文。"
        errs = validate_report_content_input(data)
        self.assertTrue(any("overview" in e["path"] for e in errs))

    def test_non_qNN_key_rejected(self):
        data = copy.deepcopy(self.input_only)
        any_key = next(iter(data["question_analysis"]))
        data["question_analysis"]["bad_key"] = data["question_analysis"][any_key]
        errs = validate_report_content_input(data)
        self.assertTrue(any("question_analysis" in e["path"] for e in errs))

    def test_category_label_too_long_rejected(self):
        data = copy.deepcopy(self.input_only)
        ref = next(iter(data["question_analysis"]))
        labels = list(data["question_analysis"][ref]["category_labels"])
        labels[0] = "标签过长" * 5  # > 12 chars
        data["question_analysis"][ref]["category_labels"] = labels
        errs = validate_report_content_input(data)
        self.assertTrue(any("category_labels" in e["path"] for e in errs))

    def test_duplicate_category_labels_rejected(self):
        data = copy.deepcopy(self.input_only)
        ref = next(iter(data["question_analysis"]))
        labels = list(data["question_analysis"][ref]["category_labels"])
        if len(labels) >= 2:
            labels[1] = labels[0]
            data["question_analysis"][ref]["category_labels"] = labels
            errs = validate_report_content_input(data)
            self.assertTrue(any("uniqueItems" in e["validator"] for e in errs))


@unittest.skipUnless(MONOREPO_AVAILABLE, _REASON)
class CrossLayerConsistencyTests(unittest.TestCase):
    """Guards that the package-level API constants stay in sync with the
    profile v2 contract files and the registry default version."""

    def setUp(self) -> None:
        self.registry = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
        self.profile = json.loads(
            (PROFILE_V2_DIR / "profile.json").read_text(encoding="utf-8")
        )

    def test_api_constants_match_profile_v2(self):
        self.assertEqual(self.profile["profile_id"], PROFILE_ID)
        self.assertEqual(self.profile["profile_version"], PROFILE_VERSION)
        self.assertEqual(self.profile["content_schema"], CONTENT_SCHEMA)
        self.assertEqual(self.profile["renderer_id"], RENDERER_ID)

    def test_registry_default_matches_api_version(self):
        kc = self.registry["profiles"][PROFILE_ID]
        self.assertEqual(kc["default_version"], PROFILE_VERSION)


class EnvelopeContentSchemaTests(unittest.TestCase):
    def test_real_envelope_passes(self):
        content = json.loads((FIX / "master-content.json").read_text(encoding="utf-8"))
        quest = parse_sheet(FIX / "master-questionnaire.xlsx")
        env = build_envelope(
            questionnaire=quest,
            report_content=content,
            theme_name=content["meta"]["theme"],
        )
        errs = validate_envelope_content(env["content"])
        self.assertEqual(errs, [], errs[:3] if errs else None)


if __name__ == "__main__":
    unittest.main()
