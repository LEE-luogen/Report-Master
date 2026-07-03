#!/usr/bin/env python3
"""Sync v2 contract schemas from fix-jlk-runtime to report-contracts.

The package ``fix-jlk-runtime`` is the SSOT for both schemas:

  * ``content-input.v2.schema.json``    — AI draft input contract.
  * ``content-envelope.v2.schema.json`` — runtime envelope output contract.

This script copies them into
``apps/web/report-contracts/profiles/fix-jlk-patient-questionnaire/v2/``
so the Next.js side can validate without importing Python.

Usage::

    python3 packages/fix-jlk-runtime/tools/sync_contracts.py
    python3 packages/fix-jlk-runtime/tools/sync_contracts.py --check

Exit codes:
    0  in sync (or write performed without --check)
    2  drift detected (--check) or write performed with --check
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
PKG_SCHEMAS = (
    REPO_ROOT
    / "packages"
    / "fix-jlk-runtime"
    / "src"
    / "fix_jlk_runtime"
    / "schemas"
)
WEB_PROFILE = (
    REPO_ROOT
    / "apps"
    / "web"
    / "report-contracts"
    / "profiles"
    / "fix-jlk-patient-questionnaire"
    / "v2"
)

# The Web side stores the envelope schema under a different filename
# (``content.schema.json`` vs ``content-envelope.v2.schema.json``) to
# match the existing v1 layout. The mapping is fixed.
SYNCED_FILES = (
    ("content-input.v2.schema.json", "content-input.schema.json"),
    ("content-envelope.v2.schema.json", "content.schema.json"),
)


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _canonical_json(path: Path) -> str:
    """Compare schemas after canonicalising whitespace + key order."""
    obj = json.loads(path.read_text(encoding="utf-8"))
    return json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True)


def check(verbose: bool = True) -> int:
    drift: list[str] = []
    for src_name, dst_name in SYNCED_FILES:
        src = PKG_SCHEMAS / src_name
        dst = WEB_PROFILE / dst_name
        if not src.exists():
            drift.append(f"missing source: {src}")
            continue
        if not dst.exists():
            drift.append(f"missing destination: {dst}")
            continue
        if _canonical_json(src) != _canonical_json(dst):
            drift.append(
                f"drift in {src_name}->{dst_name}: "
                f"src sha={_sha(src)[:12]} dst sha={_sha(dst)[:12]}"
            )
    if drift:
        if verbose:
            print("SYNC CHECK FAILED:")
            for d in drift:
                print(f"  - {d}")
        return 2
    if verbose:
        print("SYNC OK: schemas in sync")
    return 0


def sync(verbose: bool = True) -> int:
    WEB_PROFILE.mkdir(parents=True, exist_ok=True)
    for src_name, dst_name in SYNCED_FILES:
        src = PKG_SCHEMAS / src_name
        dst = WEB_PROFILE / dst_name
        if not src.exists():
            print(f"ERROR: source missing: {src}", file=sys.stderr)
            return 2
        # Always write through a canonicalised JSON to keep the Web copy
        # byte-identical to a fresh ``json.dumps(..., indent=2)``.
        obj = json.loads(src.read_text(encoding="utf-8"))
        dst.write_text(
            json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        if verbose:
            print(f"  wrote {dst.relative_to(REPO_ROOT)}")
    if verbose:
        print("SYNC DONE")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify drift only; non-zero exit on mismatch.",
    )
    args = parser.parse_args(argv)
    if args.check:
        return check()
    return sync()


if __name__ == "__main__":
    sys.exit(main())
