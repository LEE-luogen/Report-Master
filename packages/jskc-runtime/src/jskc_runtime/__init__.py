"""江苏康彩共享运行时 (jskc_runtime).

SSOT for all Jiangsu Kangcai business rules used by 报告大师 platform
and the published standalone Skill. See ``api`` for the documented
public surface.
"""
from __future__ import annotations

from pathlib import Path

__all__ = [
    "PACKAGE_ROOT",
    "THEME_LIBRARY_PATH",
    "TEMPLATE_PATH",
    "INTEGRITY_MANIFEST_PATH",
    "RUNTIME_VERSION",
    "PRESENTATION_CONTRACT",
    "build_envelope",
    "render_validated",
]

PACKAGE_ROOT = Path(__file__).resolve().parent
THEME_LIBRARY_PATH = PACKAGE_ROOT / "data" / "theme_library.json"
TEMPLATE_PATH = PACKAGE_ROOT / "assets" / "kangcai-report-template.docx"
INTEGRITY_MANIFEST_PATH = PACKAGE_ROOT / "assets" / "integrity-manifest.json"

RUNTIME_VERSION = "2.0.0"

# Public API re-exports kept lazy-free so callers can do
# ``from jskc_runtime import build_envelope`` without paying the import
# cost of python-docx unless they actually render.
from .api import PRESENTATION_CONTRACT, build_envelope, render_validated  # noqa: E402
