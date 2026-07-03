"""Dimension library tests for fix-jlk-runtime v2.

The dimension library is a JSON file ``data/dimension_library.json`` that
maps a ``theme_name`` (a free-form string from the front matter) to a
list of dimensions + subtopics with their associated question numbers.

v2 differs from v1 by two specific corrections (commit ``26dc582`` in the
external Fix-JLK Skill):

* Subtitle ``"是否配合理疗、膏药等其他干预方式"`` was renamed to
  ``"联合干预配合情况分析"``.
* Dimension name ``"使用口碑与改进建议"`` was renamed to
  ``"使用口碑与改进方向"``.

This module pins the library to the v2 shape and guarantees the two
corrections are not silently rolled back by an editor.
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

PKG_ROOT = Path(__file__).resolve().parents[1]
SRC = PKG_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from fix_jlk_runtime.dimension_library import (  # noqa: E402
    DIMENSION_LIBRARY_PATH,
    find_theme,
    load_library,
)


class TestLibraryLoadTests(unittest.TestCase):
    def test_library_path_exists(self):
        self.assertTrue(DIMENSION_LIBRARY_PATH.exists())

    def test_library_loads(self):
        lib = load_library()
        self.assertIn("themes", lib)
        self.assertIsInstance(lib["themes"], list)
        self.assertGreater(len(lib["themes"]), 0)

    def test_library_has_version(self):
        lib = load_library()
        self.assertIn("version", lib)
        # The v2 library is version 1 internally (data format version).
        self.assertEqual(lib["version"], 1)


class TestDimensionCorrectionsTests(unittest.TestCase):
    """Pin the two corrections from commit 26dc582."""

    def setUp(self):
        self.lib = load_library()

    def test_26dc582_subtitle_correction(self):
        # Old subtitle must be gone.
        self.assertNotIn(
            "是否配合理疗、膏药等其他干预方式",
            json.dumps(self.lib, ensure_ascii=False),
        )
        # New subtitle must be present.
        self.assertIn(
            "联合干预配合情况分析",
            json.dumps(self.lib, ensure_ascii=False),
        )

    def test_26dc582_dimension_correction(self):
        # Old dimension name must be gone.
        self.assertNotIn(
            "使用口碑与改进建议",
            json.dumps(self.lib, ensure_ascii=False),
        )
        # New dimension name must be present.
        self.assertIn(
            "使用口碑与改进方向",
            json.dumps(self.lib, ensure_ascii=False),
        )

    def test_26dc582_subtitle_in_q11_location(self):
        """The corrected subtitle should be associated with question 11
        in a specific theme (the 壮骨止痛胶囊-用药体验及症状改善效果调研
        主题)."""
        lib_str = json.dumps(self.lib, ensure_ascii=False)
        # Find the substring around the corrected subtitle.
        idx = lib_str.find("联合干预配合情况分析")
        self.assertGreater(idx, -1)
        # Question 11 must appear near the corrected subtitle.
        window = lib_str[max(0, idx - 400) : idx + 400]
        self.assertIn("11", window)


class TestFindThemeTests(unittest.TestCase):
    def test_find_theme_returns_dimensions(self):
        lib = load_library()
        first_theme = lib["themes"][0]
        result = find_theme(lib, first_theme["theme_name"])
        self.assertIsNotNone(result)
        self.assertEqual(result["theme_name"], first_theme["theme_name"])
        self.assertIn("dimensions", result)

    def test_find_theme_unknown_returns_none(self):
        lib = load_library()
        result = find_theme(lib, "不存在的虚构主题名")
        self.assertIsNone(result)


if __name__ == "__main__":
    unittest.main()
