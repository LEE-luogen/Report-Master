from __future__ import annotations

import unittest
from pathlib import Path

from scripts.output_validator import validate_docx_output


ROOT = Path(__file__).resolve().parents[1]


class OutputValidatorTest(unittest.TestCase):
    def test_template_docx_contains_placeholders_and_should_fail_validation(self) -> None:
        template_docx = ROOT / "templates" / "efficacy-report-template.docx"
        result = validate_docx_output(template_docx)
        self.assertEqual(result["status"], "error")
        self.assertTrue(
            any(err.get("code") == "PLACEHOLDER_REMAINING" for err in result.get("errors", [])),
            msg=result,
        )


if __name__ == "__main__":
    unittest.main()
