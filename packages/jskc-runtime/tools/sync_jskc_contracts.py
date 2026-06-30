#!/usr/bin/env python3
"""Sync v2 contract schemas from jskc-runtime to report-contracts.

The package ``jskc-runtime`` is the SSOT for both schemas:

  * ``report-content-input.schema.json`` — AI draft input contract.
  * ``content.schema.json``              — envelope.content contract.

This script copies them into
``apps/web/report-contracts/profiles/jiangsu-kangcai-patient-questionnaire/v2/``
so the Next.js side can validate without importing Python.

Usage::

    python3 packages/jskc-runtime/tools/sync_jskc_contracts.py
    python3 packages/jskc-runtime/tools/sync_jskc_contracts.py --check

Exit codes:
    0  in sync
    2  drift detected (--check), or write performed (without --check)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
PKG_SCHEMAS = REPO_ROOT / "packages" / "jskc-runtime" / "src" / "jskc_runtime" / "schemas"
WEB_PROFILE = (
    REPO_ROOT
    / "apps"
    / "web"
    / "report-contracts"
    / "profiles"
    / "jiangsu-kangcai-patient-questionnaire"
    / "v2"
)

SYNCED_FILES = (
    "report-content-input.schema.json",
    "content.schema.json",
)


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _canonical_json(path: Path) -> str:
    """Compare schemas after canonicalising whitespace + key order."""
    obj = json.loads(path.read_text(encoding="utf-8"))
    return json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True)


def check(verbose: bool = True) -> int:
    drift: list[str] = []
    for fn in SYNCED_FILES:
        src = PKG_SCHEMAS / fn
        dst = WEB_PROFILE / fn
        if not src.exists():
            drift.append(f"missing source: {src}")
            continue
        if not dst.exists():
            drift.append(f"missing destination: {dst}")
            continue
        if _canonical_json(src) != _canonical_json(dst):
            drift.append(
                f"drift in {fn}: src sha={_sha(src)[:12]} dst sha={_sha(dst)[:12]}"
            )
    if drift:
        if verbose:
            print("SYNC CHECK FAILED:")
            for d in drift:
                print(f"  - {d}")
        return 2
    if verbose:
        print(f"OK: contracts in sync ({len(SYNCED_FILES)} files)")
    return 0


def write() -> int:
    WEB_PROFILE.mkdir(parents=True, exist_ok=True)
    for fn in SYNCED_FILES:
        src = PKG_SCHEMAS / fn
        dst = WEB_PROFILE / fn
        if not src.exists():
            print(f"ERROR: missing source {src}", file=sys.stderr)
            return 2
        shutil.copyfile(src, dst)
        print(f"  wrote {dst.relative_to(REPO_ROOT)}  sha={_sha(dst)[:12]}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="exit non-zero on drift; do not write",
    )
    args = parser.parse_args()
    if args.check:
        return check()
    return write()


if __name__ == "__main__":
    sys.exit(main())
