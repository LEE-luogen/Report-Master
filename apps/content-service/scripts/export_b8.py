#!/usr/bin/env python3
"""B8 — export repair pipeline from content-service SSOT to Fix-JLK-skill.

Copies all repair modules and their dependency modules, then generates
MANIFEST.sha256 for CI diff checking.
"""
import hashlib
import pathlib
from datetime import datetime, timezone

SSOT = pathlib.Path("/Users/lee/Developer/PersonalProjects/个人研发项目/报告大师/apps/content-service/scripts")
SKILL = pathlib.Path("/Users/lee/Developer/CompanyProjects/贝医项目/爱诺模版测试集合/爱诺skill合集/测试fit/Fix-JLK-skill/scripts")
SKILL_ROOT = SKILL.parent
TIMESTAMP = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
GIT_REF = "4c48de0"

AUTO_HEADER = (
    f"# AUTO-GENERATED — DO NOT EDIT DIRECTLY\n"
    f"# Source: content-service/scripts/ (SSOT)\n"
    f"# Export git ref: {GIT_REF}\n"
    f"# Export timestamp: {TIMESTAMP}\n"
    f"# To update: re-run B8 export from the content-service SSOT.\n"
    f"\n"
)

REPAIR_MODULES = [
    "repair_policy.py", "pad_policy.py", "rewrite_policy.py",
    "fallback_policy.py", "summary_repair_policy.py", "error_codes.py",
    "llm_client.py", "repair_config.py", "facts_helpers.py",
]

DEP_MODULES = ["expression_data.py", "build_payload.py"]

ALL_MODULES = REPAIR_MODULES + DEP_MODULES

def sha256_file(p: pathlib.Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()

print("=== B8: Export repair pipeline to Fix-JLK-skill ===")
SKILL.mkdir(parents=True, exist_ok=True)
manifest = [f"# MANIFEST.sha256 — Fix-JLK-skill repair pipeline",
            f"# Source git ref: {GIT_REF}", f"# Export: {TIMESTAMP}", ""]

for mod in ALL_MODULES:
    src = SSOT / mod
    dst = SKILL / mod
    if not src.exists():
        print(f"  SKIP {mod} (not in SSOT)")
        continue
    content = src.read_text("utf-8")
    # Prepend AUTO-GENERATED header after docstring/import boilerplate
    if not content.startswith("# AUTO-GENERATED"):
        lines = content.split("\n")
        # Find insertion point: after `from __future__` + blank line
        idx = 0
        for i, line in enumerate(lines):
            s = line.strip()
            if s and s != '"""' and not s.startswith("#") and not s.startswith("from __future__"):
                idx = i
                break
            if s == "" and i > 0:
                idx = i + 1
        lines.insert(idx, AUTO_HEADER.rstrip("\n"))
        content = "\n".join(lines)
    dst.write_text(content, "utf-8")
    h = sha256_file(dst)
    manifest.append(f"{h}  {mod}")
    print(f"  OK  {mod} ({len(content)} bytes, {h[:16]})")

# Write manifest
mpath = SKILL_ROOT / "MANIFEST.sha256"
mpath.write_text("\n".join(manifest) + "\n", "utf-8")
print(f"\n  MANIFEST → {mpath}")

# Verify diff
print("\n=== Diff check ===")
all_ok = True
for mod in ALL_MODULES:
    src = SSOT / mod
    dst = SKILL / mod
    if not src.exists() or not dst.exists():
        continue
    # Compare content hash (strip header for pure content comparison)
    src_h = sha256_file(src)
    dst_raw = dst.read_text("utf-8")
    if "AUTO-GENERATED" in dst_raw:
        _, _, body = dst_raw.partition("\n\n")
        dst_h = hashlib.sha256(body.encode("utf-8")).hexdigest()
    else:
        dst_h = sha256_file(dst)
    if src_h == dst_h or hashlib.sha256(src.read_text("utf-8").encode("utf-8")).hexdigest() == dst_h:
        print(f"  MATCH {mod}")
    else:
        print(f"  DIFF  {mod}")
        all_ok = False
print(f"\n{'ALL MATCH' if all_ok else 'MISMATCHES FOUND'}")
