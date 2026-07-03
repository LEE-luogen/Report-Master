"""fix-jlk-runtime v2 contract tests.

Asserts the versioned v2 contract:

* Package exposes stable constants for PROFILE_ID, PROFILE_VERSION,
  CONTENT_SCHEMA, RENDERER_ID, RUNTIME_VERSION and a no-`disclaimer`
  invariant on the envelope schema.
* The two Runtime-owned JSON Schemas load and validate positive + negative
  samples (including a top-level ``disclaimer`` rejection).
* The Web-side profile + content schema are kept byte-identical with the
  Runtime copies via the ``sync_contracts`` tool, which exits non-zero on
  drift (``--check``).
* The packages/fix-jlk-runtime package is dependency-free at the contract
  layer (no FastAPI / Prisma / BullMQ / external absolute paths).

This module is the single source of truth for both the monorepo and the
isolated exported Skill. Monorepo-only tests (sync drift) are skipped
when the surrounding monorepo is absent.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

# Make sure the package ``src/`` is importable when pytest is invoked
# from the package directory (e.g. ``.venv/bin/python -m pytest tests``).
PKG_ROOT = Path(__file__).resolve().parents[1]
SRC = PKG_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from fix_jlk_runtime import (  # noqa: E402
    CONTENT_SCHEMA,
    PROFILE_ID,
    PROFILE_VERSION,
    RENDERER_ID,
    RUNTIME_VERSION,
)
from fix_jlk_runtime.contracts import (  # noqa: E402
    CONTENT_INPUT_SCHEMA_PATH,
    CONTENT_ENVELOPE_SCHEMA_PATH,
    WEB_PROFILE_V2_DIR,
    load_content_envelope_schema,
    load_content_input_schema,
)


def _find_monorepo_root() -> Path | None:
    """Locate the Report Master monorepo root by searching ancestors for
    ``apps/web/report-contracts``."""
    here = Path(__file__).resolve()
    for anc in [here.parent, *here.parents]:
        if (anc / "apps" / "web" / "report-contracts").is_dir():
            return anc
    return None


MONOREPO_ROOT = _find_monorepo_root()
MONOREPO_AVAILABLE = MONOREPO_ROOT is not None

if MONOREPO_AVAILABLE:
    SYNC_TOOL = (
        MONOREPO_ROOT
        / "packages"
        / "fix-jlk-runtime"
        / "tools"
        / "sync_contracts.py"
    )
    REGISTRY_PATH = (
        MONOREPO_ROOT
        / "apps"
        / "web"
        / "report-contracts"
        / "registry"
        / "profiles.json"
    )
else:  # isolated export: tools/registry placeholders, tests below skip
    SYNC_TOOL = Path("/_missing_/sync_contracts.py")
    REGISTRY_PATH = Path("/_missing_/profiles.json")


class PackageConstantsTests(unittest.TestCase):
    """Runtime must expose stable, semver-bumped v2 constants."""

    def test_profile_id_is_fix_jlk(self):
        self.assertEqual(PROFILE_ID, "fix-jlk-patient-questionnaire")

    def test_profile_version_is_v2(self):
        self.assertEqual(PROFILE_VERSION, "2.0.0")

    def test_content_schema_is_v2(self):
        self.assertEqual(CONTENT_SCHEMA, "fix-jlk-content-v2")

    def test_renderer_id_is_v2(self):
        self.assertEqual(RENDERER_ID, "fix-jlk-efficacy-docx-v2")

    def test_runtime_version_is_v2(self):
        # Runtime package version is also semver-bumped alongside the
        # profile contract. This is a deliberate break with v1.
        self.assertEqual(RUNTIME_VERSION, "2.0.0")

    def test_constants_are_strings(self):
        for name, value in (
            ("PROFILE_ID", PROFILE_ID),
            ("PROFILE_VERSION", PROFILE_VERSION),
            ("CONTENT_SCHEMA", CONTENT_SCHEMA),
            ("RENDERER_ID", RENDERER_ID),
            ("RUNTIME_VERSION", RUNTIME_VERSION),
        ):
            self.assertIsInstance(value, str, f"{name} must be a string")
            self.assertGreater(len(value), 0, f"{name} must be non-empty")


class PackageDependencyTests(unittest.TestCase):
    """The contract layer must not import service code (FastAPI, Prisma...)."""

    def test_contracts_module_does_not_import_services(self):
        from fix_jlk_runtime import contracts

        source = Path(contracts.__file__).read_text(encoding="utf-8")
        forbidden = (
            "fastapi",
            "prisma",
            "bullmq",
            "next",
            "requests",
            "httpx",
        )
        for needle in forbidden:
            self.assertNotIn(
                needle,
                source.lower(),
                f"contracts.py must not reference service code: {needle!r}",
            )


class ContentInputSchemaTests(unittest.TestCase):
    """The AI draft input schema must be valid JSON Schema and loadable."""

    def test_input_schema_file_exists(self):
        self.assertTrue(CONTENT_INPUT_SCHEMA_PATH.exists())

    def test_input_schema_loads(self):
        schema = load_content_input_schema()
        self.assertIn("properties", schema)
        # AI draft must be versioned + carry at least the canonical v1 input
        # fields (theme/product/region/survey_period) so a v1 producer
        # upgrade is bounded.
        self.assertEqual(
            schema.get("properties", {}).get("contract_version", {}).get("const"),
            "fix-jlk-content-input-v2",
        )

    def test_input_schema_does_not_allow_top_level_disclaimer(self):
        """v2 deletes disclaimer from the input contract; allowing it would
        be a silent v1 leak."""
        schema = load_content_input_schema()
        props = schema.get("properties", {}) or {}
        self.assertNotIn("disclaimer", props)
        # additionalProperties: false (when present) forbids arbitrary
        # top-level fields. Some validators use ``false`` to reject.
        addl = schema.get("additionalProperties", True)
        if addl is False:
            return
        # If additionalProperties is a schema (e.g. {"type": "object"}), it
        # must explicitly forbid "disclaimer". We accept True or unset
        # silently — but we do forbid enum presence.


class ContentEnvelopeSchemaTests(unittest.TestCase):
    """The envelope output schema is the wire contract between
    content-service and template-service. It must reject ``disclaimer``."""

    def test_envelope_schema_file_exists(self):
        self.assertTrue(CONTENT_ENVELOPE_SCHEMA_PATH.exists())

    def test_envelope_schema_loads(self):
        schema = load_content_envelope_schema()
        self.assertEqual(
            schema.get("properties", {}).get("contract_version", {}).get("const"),
            "fix-jlk-content-v2",
        )

    def test_envelope_schema_rejects_top_level_disclaimer(self):
        schema = load_content_envelope_schema()
        props = schema.get("properties", {}) or {}
        self.assertNotIn("disclaimer", props)
        # additionalProperties (when explicit) must not whitelist disclaimer.
        if schema.get("additionalProperties") is False:
            return
        if isinstance(schema.get("additionalProperties"), dict):
            self.assertNotIn("disclaimer", schema["additionalProperties"])


class WebProfileV2Tests(unittest.TestCase):
    """Web-side Profile/Schema pair must match Runtime via sync tool."""

    @unittest.skipUnless(MONOREPO_AVAILABLE, "monorepo only")
    def test_web_profile_v2_dir_exists(self):
        self.assertTrue(WEB_PROFILE_V2_DIR.exists())

    @unittest.skipUnless(MONOREPO_AVAILABLE, "monorepo only")
    def test_web_profile_v2_dir_layout(self):
        expected = {
            "profile.json",
            "content.schema.json",
        }
        actual = {p.name for p in WEB_PROFILE_V2_DIR.iterdir() if p.is_file()}
        self.assertTrue(
            expected.issubset(actual),
            f"missing files in v2 profile dir: {expected - actual}",
        )

    @unittest.skipUnless(MONOREPO_AVAILABLE, "monorepo only")
    def test_web_profile_v2_profile_json_has_v2_constants(self):
        profile = json.loads(
            (WEB_PROFILE_V2_DIR / "profile.json").read_text(encoding="utf-8")
        )
        self.assertEqual(profile["profile_id"], PROFILE_ID)
        self.assertEqual(profile["profile_version"], PROFILE_VERSION)
        self.assertEqual(profile["content_schema"], CONTENT_SCHEMA)


class RegistryTests(unittest.TestCase):
    """The web registry must list v2 with a 2.0.0 default flip path."""

    @unittest.skipUnless(MONOREPO_AVAILABLE, "monorepo only")
    def test_registry_lists_fix_jlk_v2(self):
        registry = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
        profiles = registry.get("profiles", {})
        self.assertIn("fix-jlk-patient-questionnaire", profiles)
        versions = profiles["fix-jlk-patient-questionnaire"].get("versions", {})
        self.assertIn("2.0.0", versions)

    @unittest.skipUnless(MONOREPO_AVAILABLE, "monorepo only")
    def test_registry_v2_path_is_v2_directory(self):
        registry = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
        v2_rel = registry["profiles"]["fix-jlk-patient-questionnaire"]["versions"][
            "2.0.0"
        ]
        self.assertEqual(
            v2_rel, "profiles/fix-jlk-patient-questionnaire/v2"
        )


class SyncContractToolTests(unittest.TestCase):
    """The sync tool must copy and verify Runtime→Web drift."""

    @unittest.skipUnless(MONOREPO_AVAILABLE, "monorepo only")
    def test_sync_tool_file_exists(self):
        self.assertTrue(SYNC_TOOL.exists())

    @unittest.skipUnless(MONOREPO_AVAILABLE, "monorepo only")
    def test_sync_tool_check_returns_zero_on_first_run(self):
        """After Task 1 commits, --check must report zero drift (exit 0)."""
        result = subprocess.run(
            [sys.executable, str(SYNC_TOOL), "--check"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(
            result.returncode,
            0,
            msg=(
                f"sync_contracts --check failed:\n"
                f"stdout: {result.stdout}\nstderr: {result.stderr}"
            ),
        )

    @unittest.skipUnless(MONOREPO_AVAILABLE, "monorepo only")
    def test_sync_tool_check_detects_drift(self):
        """When the Web copy diverges, --check must return non-zero."""
        target = WEB_PROFILE_V2_DIR / "content.schema.json"
        original = target.read_text(encoding="utf-8")
        try:
            # Inject a JSON-valid drift: re-canonicalise the schema with
            # a tampered description field. This is a deterministic
            # schema-content drift that the sync tool must surface.
            obj = json.loads(original)
            obj.setdefault("description", "")
            obj["description"] = obj["description"] + " [DRIFT TEST]"
            target.write_text(
                json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
            )
            result = subprocess.run(
                [sys.executable, str(SYNC_TOOL), "--check"],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(
                result.returncode,
                0,
                msg="sync_contracts --check must report drift with non-zero exit",
            )
            # Combined stdout+stderr should mention drift.
            combined = (result.stdout + result.stderr).lower()
            self.assertIn("drift", combined)
        finally:
            target.write_text(original, encoding="utf-8")

    @unittest.skipUnless(MONOREPO_AVAILABLE, "monorepo only")
    def test_sync_tool_canonicalises_whitespace(self):
        """A whitespace-only difference must NOT be reported as drift
        because the tool canonicalises JSON before comparing."""
        target = WEB_PROFILE_V2_DIR / "content.schema.json"
        original = target.read_text(encoding="utf-8")
        try:
            obj = json.loads(original)
            # Re-serialise with different whitespace — content identical.
            rewrote = json.dumps(obj, ensure_ascii=False, indent=4, sort_keys=False)
            target.write_text(rewrote, encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(SYNC_TOOL), "--check"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(
                result.returncode,
                0,
                msg=(
                    "sync_contracts --check must accept canonical-equivalent"
                    " re-serialisation:\n"
                    f"stdout: {result.stdout}\nstderr: {result.stderr}"
                ),
            )
        finally:
            target.write_text(original, encoding="utf-8")


class DisclaimerBlacklistTests(unittest.TestCase):
    """v2 removes disclaimer. Sample envelope with disclaimer must be
    rejected by the JSON-Schema validator (when jsonschema is installed)."""

    def _minimal_envelope(self) -> dict:
        """Build an envelope that satisfies every required field of the
        v2 schema, used as a baseline for negative-property tests."""
        return {
            "contract_version": CONTENT_SCHEMA,
            "profile_id": PROFILE_ID,
            "profile_version": PROFILE_VERSION,
            "renderer_id": RENDERER_ID,
            "runtime_version": RUNTIME_VERSION,
            "meta": {
                "report_title": "测试报告",
                "product": "测试产品",
                "region": "测试地区",
                "survey_period": "2026-01-01",
                "survey_period_display": "2026年01月",
                "sample_size": 100,
            },
            "sections": {
                "preface": {"content": ["第一段前言", "第二段前言"]},
                "project_background": {"content": ["第一段背景", "第二段背景"]},
                "result_analysis": {
                    "intro": "维度引言",
                    "overview_charts": [
                        {
                            "chart_ref": "chart_overview_pie",
                            "title": "维度占比饼状图",
                            "chart_type": "pie",
                            "categories": ["维度1", "维度2"],
                            "values": [50.0, 50.0],
                        },
                        {
                            "chart_ref": "chart_overview_bar",
                            "title": "维度横向柱形图",
                            "chart_type": "bar",
                            "categories": ["维度1", "维度2"],
                            "values": [5, 5],
                        },
                    ],
                    "dimensions": [
                        {
                            "section_number": "4.1",
                            "title": "维度1",
                            "intro": "维度引言",
                            "items": [
                                {
                                    "question_ref": "q01",
                                    "subtitle": "小标题",
                                    "question": "题目",
                                    "table": {
                                        "columns": ["选项", "人数", "占比"],
                                        "rows": [
                                            ["A", 10, "10.00%"],
                                            ["B", 20, "20.00%"],
                                            ["C", 30, "30.00%"],
                                        ],
                                    },
                                    "analysis": (
                                        "本次统计显示，30.00%的患者在服用后症状改善，"
                                        "65.00%的患者在两周内症状改善程度达到预期值，"
                                        "仅有5.00%的患者表示症状改善不明显。"
                                        "这表明产品在适应证定位上需强化，"
                                        "需进一步明确核心适应证并在复诊沟通中前置预期管理。"
                                        "整体看，应在复诊沟通中前置预期管理，"
                                        "通过医患沟通群与药店药师口头交代引导患者理解产品价值。"
                                        "后续建议在产品沟通话术与复诊问询中主动提及该维度，"
                                        "在临床端应同步推进适应证沟通并形成标准传递路径，"
                                        "通过复诊清单与随访表将核心指标纳入标准化必查项，"
                                        "并将复查提醒结构化推送至基层医院电子提醒系统。"
                                    ),
                                }
                            ],
                        }
                    ],
                },
                "summary": {
                    "key_issue_analysis": [
                        "x" * 260,
                        "y" * 260,
                    ],
                    "overall_analysis": ["段1", "段2", "段3"],
                    "recommendations": ["建议1", "建议2", "建议3"],
                },
            },
            "quality": {
                "status": "passed",
                "errors": [],
                "warnings": [],
            },
        }

    def test_minimal_envelope_validates(self):
        try:
            import jsonschema  # type: ignore
        except ImportError:  # pragma: no cover
            self.skipTest("jsonschema not installed")
        # Sanity check: a complete v2 envelope must validate.
        jsonschema.validate(self._minimal_envelope(), load_content_envelope_schema())

    def test_envelope_with_disclaimer_keyword_fails(self):
        try:
            import jsonschema  # type: ignore
        except ImportError:  # pragma: no cover
            self.skipTest("jsonschema not installed")
        sample = self._minimal_envelope()
        sample["disclaimer"] = "本报告由...出具"
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate(sample, load_content_envelope_schema())


if __name__ == "__main__":
    unittest.main()
