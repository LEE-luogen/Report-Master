"""fix-jlk-runtime v2 contract definitions.

Two Runtime-owned JSON Schemas act as the wire contract:

* ``content-input.v2.schema.json`` — AI draft input (what the LLM is
  expected to produce). Versioned as ``fix-jlk-content-input-v2``.

* ``content-envelope.v2.schema.json`` — runtime envelope output (what
  content-service emits and template-service consumes). Versioned as
  ``fix-jlk-content-v2``.

Both schemas explicitly forbid a top-level ``disclaimer`` field. v1
allowed ad-hoc disclaimer injection at runtime; v2 deletes it as a
breaking change (commit ``e943398`` in the external Skill).

This module is dependency-free by design: no service code, no HTTP
client, no template path. It only loads JSON files via the standard
library.
"""

from __future__ import annotations

import json
from pathlib import Path

# --- Paths ----------------------------------------------------------------

# This file lives at:  <repo>/packages/fix-jlk-runtime/src/fix_jlk_runtime/contracts.py
# So:
#   parents[0] = fix_jlk_runtime/  (the actual Python package directory)
#   parents[1] = src/
#   parents[2] = packages/fix-jlk-runtime/  ← PKG_ROOT
#   parents[3] = packages/
#   parents[4] = worktree / monorepo root
# Therefore PKG_ROOT.parents[2] == parents[4] of __file__ == worktree root.
PKG_ROOT = Path(__file__).resolve().parents[2]
SCHEMAS_DIR = PKG_ROOT / "src" / "fix_jlk_runtime" / "schemas"
CONTENT_INPUT_SCHEMA_PATH = SCHEMAS_DIR / "content-input.v2.schema.json"
CONTENT_ENVELOPE_SCHEMA_PATH = SCHEMAS_DIR / "content-envelope.v2.schema.json"

# Web side: ``apps/web/report-contracts/profiles/fix-jlk-patient-questionnaire/v2``
# PKG_ROOT.parents[2] is the worktree / monorepo root.
WEB_PROFILE_V2_DIR = (
    PKG_ROOT.parents[1]
    / "apps"
    / "web"
    / "report-contracts"
    / "profiles"
    / "fix-jlk-patient-questionnaire"
    / "v2"
)

# --- Loaders --------------------------------------------------------------


def load_content_input_schema() -> dict:
    """Load the AI draft input contract schema as a plain dict.

    Returns the parsed JSON Schema. Re-loads from disk on every call so
    tests that drift a copy get fresh content.
    """
    return json.loads(CONTENT_INPUT_SCHEMA_PATH.read_text(encoding="utf-8"))


def load_content_envelope_schema() -> dict:
    """Load the runtime envelope output contract schema as a plain dict."""
    return json.loads(CONTENT_ENVELOPE_SCHEMA_PATH.read_text(encoding="utf-8"))


__all__ = [
    "PKG_ROOT",
    "SCHEMAS_DIR",
    "CONTENT_INPUT_SCHEMA_PATH",
    "CONTENT_ENVELOPE_SCHEMA_PATH",
    "WEB_PROFILE_V2_DIR",
    "load_content_input_schema",
    "load_content_envelope_schema",
]
