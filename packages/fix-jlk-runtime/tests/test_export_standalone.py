"""Standalone Skill export + drift tests for fix-jlk-runtime.

Asserts that ``tools/export_standalone_skill.py``:

1. Produces a complete, self-contained export directory in
   ``/private/tmp/fix-jlk-skill-export``.
2. The export contains MANIFEST.json with runtime_version,
   profile_id, profile_version, git_head and per-file SHA-256.
3. Every included file in MANIFEST.json exists with the correct SHA.
4. The exported ``pytest`` suite runs green inside the isolated
   directory WITHOUT importing any monorepo module (``profiles.*``,
   ``scripts.*``).
5. After a manual tamper, ``--check`` returns non-zero (drift test).

The test runs the actual export tool as a subprocess and then
verifies the output inside the isolated directory. It does NOT
require pip install or editable install.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PKG_ROOT = Path(__file__).resolve().parents[1]
TOOL = PKG_ROOT / "tools" / "export_standalone_skill.py"


class ExportFilePresenceTests(unittest.TestCase):
    """Verify the export tool itself exists."""

    def test_tool_exists(self):
        self.assertTrue(
            TOOL.exists(),
            f"export tool missing: {TOOL}",
        )

    def test_tool_is_executable(self):
        # The tool is a python script; it must be runnable by the
        # interpreter.
        self.assertTrue(
            TOOL.stat().st_size > 0,
            f"export tool is empty: {TOOL}",
        )


class ExportDryRunTests(unittest.TestCase):
    """Run the real export to /private/tmp and verify the result."""

    EXPORT_DIR = Path("/tmp/fix-jlk-skill-export")

    @classmethod
    def setUpClass(cls) -> None:
        """Export once for the whole test class."""
        import shutil

        if cls.EXPORT_DIR.exists():
            shutil.rmtree(cls.EXPORT_DIR)
        result = subprocess.run(
            [sys.executable, str(TOOL), "--output", str(cls.EXPORT_DIR)],
            capture_output=True,
            text=True,
        )
        assert (
            result.returncode == 0
        ), f"export failed:\nstdout: {result.stdout}\nstderr: {result.stderr}"

    def test_manifest_file_exists(self):
        self.assertTrue(
            (self.EXPORT_DIR / "MANIFEST.json").exists(),
        )

    def test_manifest_has_runtime_version(self):
        manifest = json.loads(
            (self.EXPORT_DIR / "MANIFEST.json").read_text(encoding="utf-8")
        )
        self.assertEqual(manifest["runtime_version"], "2.0.0")
        self.assertEqual(manifest["profile_id"], "fix-jlk-patient-questionnaire")
        self.assertEqual(manifest["profile_version"], "2.0.0")
        self.assertEqual(manifest["package"], "fix-jlk-runtime")

    def test_manifest_git_head_is_non_empty(self):
        manifest = json.loads(
            (self.EXPORT_DIR / "MANIFEST.json").read_text(encoding="utf-8")
        )
        self.assertIsNotNone(manifest.get("git_head"))
        self.assertNotEqual(manifest.get("git_head"), "")
        self.assertNotEqual(manifest.get("git_head"), "unknown")

    def test_every_listed_file_exists_with_correct_sha(self):
        import hashlib

        manifest = json.loads(
            (self.EXPORT_DIR / "MANIFEST.json").read_text(encoding="utf-8")
        )
        for rel, info in manifest.get("files", {}).items():
            path = self.EXPORT_DIR / rel
            self.assertTrue(
                path.exists(),
                f"MANIFEST.json lists {rel!r} but file is missing at {path}",
            )
            actual_sha = hashlib.sha256(path.read_bytes()).hexdigest()
            self.assertEqual(
                actual_sha,
                info["sha256"],
                f"SHA mismatch for {rel}: manifest={info['sha256'][:12]} "
                f"actual={actual_sha[:12]}",
            )

    def test_cli_py_exists(self):
        self.assertTrue(
            (self.EXPORT_DIR / "cli.py").exists(),
        )

    def test_conftest_py_exists(self):
        self.assertTrue(
            (self.EXPORT_DIR / "conftest.py").exists(),
        )

    def test_dimension_library_included(self):
        path = (
            self.EXPORT_DIR
            / "src"
            / "fix_jlk_runtime"
            / "data"
            / "dimension_library.json"
        )
        self.assertTrue(
            path.exists(),
            f"dimension_library.json missing from export: {path}",
        )
        lib = json.loads(path.read_text(encoding="utf-8"))
        self.assertIn("themes", lib)
        self.assertGreater(len(lib["themes"]), 0)

    def test_content_schemas_included(self):
        for name in ("content-input.v2.schema.json", "content-envelope.v2.schema.json"):
            path = (
                self.EXPORT_DIR
                / "src"
                / "fix_jlk_runtime"
                / "schemas"
                / name
            )
            self.assertTrue(
                path.exists(),
                f"{name} missing from export: {path}",
            )

    def test_pyproject_toml_included(self):
        self.assertTrue(
            (self.EXPORT_DIR / "pyproject.toml").exists(),
        )

    def test_readme_included(self):
        self.assertTrue(
            (self.EXPORT_DIR / "README.md").exists(),
        )


class ExportPytestSuiteTests(unittest.TestCase):
    """Run the exported test suite inside the isolated export directory.

    The tests must pass WITHOUT importing any monorepo module. We run
    pytest from the export directory with the conftest.py that adds
    ``src/`` to sys.path.
    """

    EXPORT_DIR = Path("/tmp/fix-jlk-skill-export")

    def test_pytest_suite_isolated(self):
        if not self.EXPORT_DIR.exists():
            self.fail("Export directory not found; run ExportDryRunTests first")
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "tests",
                "-q",
                "--tb=short",
            ],
            cwd=str(self.EXPORT_DIR),
            capture_output=True,
            text=True,
            env={**dict(__import__("os").environ), "PYTHONDONTWRITEBYTECODE": "1"},
        )
        # The tests must pass. We accept the output regardless of
        # warnings.
        combined = result.stdout + result.stderr
        # Count passed / failed / skipped / errors from the pytest
        # summary line.
        self.assertFalse(
            "ModuleNotFoundError" in combined and "No module named" in combined,
            msg=f"Exported tests import a missing module:\n{combined[-2000:]}",
        )
        self.assertEqual(
            result.returncode,
            0,
            msg=(
                f"Exported tests failed (exit {result.returncode}):\n"
                f"{combined[-3000:]}"
            ),
        )


class ExportCheckDriftTests(unittest.TestCase):
    """After a manual tamper, --check must report non-zero."""

    EXPORT_DIR = Path("/tmp/fix-jlk-skill-export")

    def test_check_returns_zero_on_fresh_export(self):
        result = subprocess.run(
            [sys.executable, str(TOOL), "--check", "--output", str(self.EXPORT_DIR)],
            capture_output=True,
            text=True,
        )
        self.assertEqual(
            result.returncode,
            0,
            msg=f"check failed after fresh export:\nstdout: {result.stdout}\nstderr: {result.stderr}",
        )

    def test_check_detects_file_drift(self):
        """Tamper with one file, run --check, assert non-zero."""
        target = self.EXPORT_DIR / "README.md"
        original = target.read_text(encoding="utf-8")
        try:
            # Append a tamper line.
            target.write_text(
                original + "\n/* DRIFT TEST TAMPER */\n",
                encoding="utf-8",
            )
            result = subprocess.run(
                [
                    sys.executable,
                    str(TOOL),
                    "--check",
                    "--output",
                    str(self.EXPORT_DIR),
                ],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(
                result.returncode,
                0,
                msg="--check must report non-zero on file drift",
            )
            combined = (result.stdout + result.stderr).lower()
            self.assertIn(
                "drift",
                combined,
                msg="--check output must mention 'drift'",
            )
        finally:
            target.write_text(original, encoding="utf-8")


if __name__ == "__main__":
    unittest.main()
