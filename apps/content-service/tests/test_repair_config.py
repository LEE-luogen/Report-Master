"""SSOT lock-down tests for scripts.repair_config.

These tests prevent the B4-era "two temperatures" drift (0.25 vs 0.3)
from re-emerging by:
  1. Asserting both constants are exactly 0.3
  2. Asserting REPAIR_TEMPERATURE === DRAFT_TEMPERATURE (object alias)
  3. Asserting generate_markdown imports from repair_config (not duplicates)
"""
from __future__ import annotations

import inspect
import unittest


class RepairConfigSSOT(unittest.TestCase):

    def test_draft_temperature_is_0_3(self) -> None:
        from scripts.repair_config import DRAFT_TEMPERATURE
        self.assertEqual(DRAFT_TEMPERATURE, 0.3)

    def test_repair_temperature_is_0_3(self) -> None:
        """B5 user directive 2026-06-28: do NOT introduce a second
        temperature (no 0.25).  Repair must use the same temperature
        as the draft.
        """
        from scripts.repair_config import REPAIR_TEMPERATURE
        self.assertEqual(REPAIR_TEMPERATURE, 0.3)

    def test_repair_temperature_aliases_draft_temperature(self) -> None:
        """Aliased so future tuning happens in ONE place."""
        from scripts.repair_config import DRAFT_TEMPERATURE, REPAIR_TEMPERATURE
        self.assertEqual(REPAIR_TEMPERATURE, DRAFT_TEMPERATURE)

    def test_generate_markdown_reexports_from_repair_config(self) -> None:
        """generate_markdown.DRAFT_TEMPERATURE must come from repair_config,
        not be a duplicate literal.  Existing
        ``test_draft_temperature_locked_at_0_3`` keeps passing because
        the re-export preserves the public name.
        """
        from scripts import generate_markdown
        src = inspect.getsource(generate_markdown)
        # The import line (either relative or absolute form) must exist.
        self.assertTrue(
            "from .repair_config import DRAFT_TEMPERATURE" in src
            or "from repair_config import DRAFT_TEMPERATURE" in src,
            msg="generate_markdown must import temperature from repair_config",
        )
        # And there must be NO local literal definition of either constant.
        self.assertNotIn(
            "DRAFT_TEMPERATURE = 0",
            src,
            msg="generate_markdown must NOT redefine DRAFT_TEMPERATURE as a literal",
        )
        self.assertNotIn(
            "REPAIR_TEMPERATURE = 0",
            src,
            msg="generate_markdown must NOT redefine REPAIR_TEMPERATURE as a literal",
        )


if __name__ == "__main__":
    unittest.main()
