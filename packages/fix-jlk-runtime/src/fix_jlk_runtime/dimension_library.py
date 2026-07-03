"""Dimension library for fix-jlk-runtime v2.

Loads the static ``data/dimension_library.json`` resource and provides a
strict ``find_theme`` helper used by ``content.py`` to resolve a front
matter ``theme`` string to a structured dimension configuration.

The library is **v2** — it embeds the two corrections from commit
``26dc582`` in the external Fix-JLK Skill:

* Subtitle ``"是否配合理疗、膏药等其他干预方式"`` → ``"联合干预配合情况分析"``
* Dimension ``"使用口碑与改进建议"`` → ``"使用口碑与改进方向"``

Tests pin those two corrections to make silent rollback impossible.

The module is dependency-free: only the standard library and the
package-internal ``data/dimension_library.json`` file.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

PKG_ROOT = Path(__file__).resolve().parents[1]
DIMENSION_LIBRARY_PATH = PKG_ROOT / "fix_jlk_runtime" / "data" / "dimension_library.json"


def load_library() -> dict[str, Any]:
    """Load the dimension library from disk.

    Returns the parsed JSON dict. Re-reads on every call so tests that
    inject drift get a fresh view.
    """
    return json.loads(DIMENSION_LIBRARY_PATH.read_text(encoding="utf-8"))


def find_theme(library: dict[str, Any], theme_name: str) -> dict[str, Any] | None:
    """Return the theme entry matching ``theme_name`` exactly, or None.

    ``theme_name`` is matched by full string equality against each
    ``themes[].theme_name``. A non-match returns ``None`` — the caller
    is responsible for raising a structured error if needed. We
    intentionally do NOT fall back to AI-provided dimensions, hard-coded
    templates, or any fuzzy match: a missing theme is a hard failure
    that the content-service surfaces as a diagnostic.
    """
    if not theme_name:
        return None
    for theme in library.get("themes", []):
        if theme.get("theme_name") == theme_name:
            return theme
    return None


__all__ = [
    "DIMENSION_LIBRARY_PATH",
    "load_library",
    "find_theme",
]
