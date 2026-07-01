from __future__ import annotations

import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from docx import Document

from jskc_runtime import INTEGRITY_MANIFEST_PATH, PRESENTATION_CONTRACT, TEMPLATE_PATH
from jskc_runtime.api import build_envelope, render_validated
from jskc_runtime.questionnaire import parse_sheet

FIX = Path(__file__).resolve().parent / "fixtures"


class PresentationContractConsistencyTests(unittest.TestCase):
    def test_template_manifest_runtime_contract_and_docx_sections_are_consistent(self):
        expected = ["报告概述", "调研基本信息", "样本统计与关键分析", "总结"]
        self.assertEqual(PRESENTATION_CONTRACT["top_level_sections"], expected)

        manifest = json.loads(INTEGRITY_MANIFEST_PATH.read_text(encoding="utf-8"))
        fixed = "\n".join(manifest["fixed_keep_substrings"])
        for title in expected:
            self.assertIn(title, fixed)

        with zipfile.ZipFile(TEMPLATE_PATH) as zf:
            xml = zf.read("word/document.xml").decode("utf-8")
        for title in expected:
            self.assertIn(title, xml)

        content = json.loads((FIX / "master-content.json").read_text(encoding="utf-8"))
        quest = parse_sheet(FIX / "master-questionnaire.xlsx")
        env = build_envelope(
            questionnaire=quest,
            report_content=content,
            theme_name=content["meta"]["theme"],
            overrides=content["meta"],
        )
        self.assertEqual(env["presentation_contract"]["top_level_sections"], expected)

        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "report.docx"
            render_validated(envelope=env, output_path=out)
            doc = Document(out)
            paragraphs = [p.text.strip() for p in doc.paragraphs]
        actual_top = [p for p in paragraphs if p in expected]
        self.assertEqual(actual_top, expected)
        for forbidden in ["项目背景", "调研目标", "问卷结果分析", "调研结果"]:
            self.assertNotIn(forbidden, actual_top)


if __name__ == "__main__":
    unittest.main()
