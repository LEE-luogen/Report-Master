"""Load the bundled theme_library.json and look up a theme.

Migrated from the standalone Skill's ``scripts/load_theme_library.py``.
Behaviour is preserved verbatim; only the resource path resolution and
imports have been adapted to the package layout. The library is a
frozen artifact produced from ``Sheet1!A1:G83`` of
``【江苏康彩模板】固定主题-维度-分析表.xlsx``.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from . import THEME_LIBRARY_PATH
from .errors import ThemeNotFoundError

ZERO_WIDTH = ("\u200b", "\u200c", "\u200d", "\ufeff")


def normalize_theme(value: Any) -> str:
    if value is None:
        return ""
    s = str(value)
    for z in ZERO_WIDTH:
        s = s.replace(z, "")
    s = re.sub(r"\s+", " ", s).strip()
    return s


def load_library(path: Path | None = None) -> dict:
    p = Path(path) if path is not None else THEME_LIBRARY_PATH
    if not p.exists():
        raise FileNotFoundError(f"theme_library.json missing at {p}")
    return json.loads(p.read_text(encoding="utf-8"))


def list_themes(library: dict) -> list[str]:
    return [t["theme"] for t in library["themes"]]


def _closest(name: str, candidates: list[str], top: int = 5) -> list[str]:
    """Cheap suggestion: rank by shared character count then length diff."""
    name_chars = set(name)

    def score(c: str) -> tuple:
        return (-len(name_chars & set(c)), abs(len(c) - len(name)))

    return sorted(candidates, key=score)[:top]


def find_theme(library: dict, raw_name: str) -> dict:
    name = normalize_theme(raw_name)
    if not name:
        raise ThemeNotFoundError("theme name is empty after normalization")
    for theme in library["themes"]:
        if theme["theme"] == name:
            return theme
    candidates = list_themes(library)
    suggestions = _closest(name, candidates, top=5)
    raise ThemeNotFoundError(
        "theme not found: "
        + name
        + "\nclosest known themes:\n  - "
        + "\n  - ".join(suggestions),
        details=[{"requested": name, "suggestions": suggestions}],
    )
