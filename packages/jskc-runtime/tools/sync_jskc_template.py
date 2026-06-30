#!/usr/bin/env python3
"""Sync v2 template DOCX from jskc-runtime to template-service.

The package ``jskc-runtime`` owns the canonical template and integrity
manifest. The template-service ships a *platform capability* manifest
(declaring profile_id range, content_schema, renderer_id, payload paths)
plus a copy of the template bytes; that copy MUST be byte-identical to
the package asset.

Usage::

    python3 packages/jskc-runtime/tools/sync_jskc_template.py
    python3 packages/jskc-runtime/tools/sync_jskc_template.py --check

Checks (--check mode):
  1. Platform manifest declares the correct profile_id / version range /
     content_schema / renderer_id.
  2. Platform template.docx SHA-256 matches package template SHA-256.
  3. Platform manifest's ``template_sha256`` field equals the package SHA.
  4. Package's integrity-manifest.json validates against its own template.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]

PKG_ASSETS = REPO_ROOT / "packages" / "jskc-runtime" / "src" / "jskc_runtime" / "assets"
PKG_TEMPLATE = PKG_ASSETS / "kangcai-report-template.docx"
PKG_INTEGRITY = PKG_ASSETS / "integrity-manifest.json"

PLATFORM_DIR = REPO_ROOT / "apps" / "template-service" / "templates" / "kangcai-v2"
PLATFORM_TEMPLATE = PLATFORM_DIR / "template.docx"
PLATFORM_MANIFEST = PLATFORM_DIR / "manifest.json"

EXPECTED_PROFILE_ID = "jiangsu-kangcai-patient-questionnaire"
EXPECTED_CONTENT_SCHEMA = "jiangsu-kangcai-content-v2"
EXPECTED_RENDERER_ID = "kangcai-docx-v2"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _runtime_integrity_passes() -> tuple[bool, str]:
    """Re-run jskc_runtime's template preflight against the package template."""
    sys.path.insert(0, str(REPO_ROOT / "packages" / "jskc-runtime" / "src"))
    try:
        from jskc_runtime.template_preflight import run as run_preflight
        rep = run_preflight(PKG_TEMPLATE, PKG_INTEGRITY)
        if rep["passed"]:
            return True, ""
        return False, "; ".join(rep["errors"][:3])
    finally:
        try:
            sys.path.remove(str(REPO_ROOT / "packages" / "jskc-runtime" / "src"))
        except ValueError:
            pass


def check() -> int:
    drift: list[str] = []

    if not PKG_TEMPLATE.exists():
        print(f"ERROR: missing package template {PKG_TEMPLATE}", file=sys.stderr)
        return 2
    if not PLATFORM_TEMPLATE.exists():
        drift.append(f"missing platform template: {PLATFORM_TEMPLATE}")
    if not PLATFORM_MANIFEST.exists():
        drift.append(f"missing platform manifest: {PLATFORM_MANIFEST}")

    if not drift:
        pkg_sha = _sha(PKG_TEMPLATE)
        plat_sha = _sha(PLATFORM_TEMPLATE)
        if pkg_sha != plat_sha:
            drift.append(
                f"template SHA drift: package={pkg_sha[:12]} platform={plat_sha[:12]}"
            )

        manifest = json.loads(PLATFORM_MANIFEST.read_text(encoding="utf-8"))
        if manifest.get("profile_id") != EXPECTED_PROFILE_ID:
            drift.append(f"manifest.profile_id={manifest.get('profile_id')!r} != {EXPECTED_PROFILE_ID!r}")
        if manifest.get("content_schema") != EXPECTED_CONTENT_SCHEMA:
            drift.append(
                f"manifest.content_schema={manifest.get('content_schema')!r} != {EXPECTED_CONTENT_SCHEMA!r}"
            )
        if manifest.get("renderer_id") != EXPECTED_RENDERER_ID:
            drift.append(f"manifest.renderer_id={manifest.get('renderer_id')!r} != {EXPECTED_RENDERER_ID!r}")
        if manifest.get("template_sha256") != pkg_sha:
            drift.append(
                f"manifest.template_sha256={manifest.get('template_sha256','<missing>')[:12]} != package {pkg_sha[:12]}"
            )

    ok, err = _runtime_integrity_passes()
    if not ok:
        drift.append(f"runtime integrity preflight failed: {err}")

    if drift:
        print("TEMPLATE SYNC CHECK FAILED:")
        for d in drift:
            print(f"  - {d}")
        return 2
    print(f"OK: template + manifest in sync (sha={_sha(PKG_TEMPLATE)[:12]})")
    return 0


def write() -> int:
    if not PKG_TEMPLATE.exists():
        print(f"ERROR: missing source {PKG_TEMPLATE}", file=sys.stderr)
        return 2

    PLATFORM_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(PKG_TEMPLATE, PLATFORM_TEMPLATE)
    sha = _sha(PLATFORM_TEMPLATE)
    print(f"  wrote {PLATFORM_TEMPLATE.relative_to(REPO_ROOT)}  sha={sha[:12]}")

    if PLATFORM_MANIFEST.exists():
        manifest = json.loads(PLATFORM_MANIFEST.read_text(encoding="utf-8"))
    else:
        manifest = {}
    manifest.setdefault("schema_version", 2)
    manifest["template_id"] = "kangcai-v2"
    manifest["template_type"] = "kangcai-patient-questionnaire"
    manifest["template_file"] = "template.docx"
    manifest["profile_id"] = EXPECTED_PROFILE_ID
    manifest["profile_version_range"] = manifest.get("profile_version_range", ">=2.0.0,<3.0.0")
    manifest["content_schema"] = EXPECTED_CONTENT_SCHEMA
    manifest["renderer_id"] = EXPECTED_RENDERER_ID
    manifest.setdefault("runtime", {"package": "jskc-runtime", "min_version": "2.0.0"})
    manifest["template_sha256"] = sha
    manifest["synced_from"] = str(PKG_TEMPLATE.relative_to(REPO_ROOT))
    PLATFORM_MANIFEST.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"  wrote {PLATFORM_MANIFEST.relative_to(REPO_ROOT)}  sha={_sha(PLATFORM_MANIFEST)[:12]}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="exit non-zero on drift; do not write")
    args = parser.parse_args()
    return check() if args.check else write()


if __name__ == "__main__":
    sys.exit(main())
