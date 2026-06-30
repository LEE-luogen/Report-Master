"""Regression tests for standalone Skill export integrity."""

from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


PACKAGE_ROOT = Path(__file__).resolve().parents[1]
TOOL_PATH = PACKAGE_ROOT / "tools" / "export_standalone_skill.py"


def _load_export_tool():
    spec = importlib.util.spec_from_file_location("export_standalone_skill", TOOL_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class StandaloneExportIntegrityTests(unittest.TestCase):
    def test_manifest_covers_generated_scaffolding_and_detects_tampering(self) -> None:
        tool = _load_export_tool()
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "skill"
            self.assertTrue(tool.export(output))

            manifest = json.loads((output / "MANIFEST.json").read_text(encoding="utf-8"))
            for generated in ("cli.py", "conftest.py", "pyproject.toml"):
                self.assertIn(generated, manifest["files"])

            (output / "cli.py").write_text("# tampered\n", encoding="utf-8")
            self.assertFalse(tool.export(output, check=True))

    def test_missing_required_input_aborts_export(self) -> None:
        tool = _load_export_tool()
        original = tool._INCLUDES
        try:
            tool._INCLUDES = ["missing-required-file.txt"]
            with self.assertRaises(FileNotFoundError):
                tool._collect_files()
        finally:
            tool._INCLUDES = original


if __name__ == "__main__":
    unittest.main()
