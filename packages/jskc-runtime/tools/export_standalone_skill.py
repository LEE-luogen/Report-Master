#!/usr/bin/env python3
"""Export standalone Kangcai Skill from jskc-runtime package.

The export produces a *self-contained* directory that can be installed and
tested in complete isolation from the Report Master monorepo. It contains:

  - Business modules (``src/jskc_runtime`` package)
  - Editable-install metadata (``pyproject.toml``)
  - CLI wrapper (``cli.py``: build-envelope / render / validate)
  - Theme library, template and integrity manifest (package data)
  - Content contract schemas (package data)
  - The package-pure tests + ALL fixtures they read
  - ``conftest.py`` so ``pytest`` finds the ``src`` layout without install
  - ``README.md`` and a per-file ``MANIFEST.json`` (SHA-256)

Isolation contract:
  - The exported tests must NOT import any Report Master module
    (``profiles.*``, ``scripts.*``) and must NOT read files outside the
    export directory. Monorepo-integration test classes detect the absent
    monorepo and ``skip`` themselves, so the same source files run green in
    both places.

Usage:
    # Write the export
    python tools/export_standalone_skill.py --output /path/to/skill-dir

    # Verify an existing export matches the current runtime (SHA-256 diff)
    python tools/export_standalone_skill.py --check --output /path/to/skill-dir
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parent.parent
SRC = PACKAGE_ROOT / "src" / "jskc_runtime"

# Files and directories to include in the standalone Skill export.
# Paths are relative to PACKAGE_ROOT.
_INCLUDES = [
    # Core package
    "src/jskc_runtime/__init__.py",
    "src/jskc_runtime/api.py",
    "src/jskc_runtime/errors.py",
    "src/jskc_runtime/theme_library.py",
    "src/jskc_runtime/questionnaire.py",
    "src/jskc_runtime/question_binding.py",
    "src/jskc_runtime/content_preflight.py",
    "src/jskc_runtime/payload.py",
    "src/jskc_runtime/template_preflight.py",
    "src/jskc_runtime/renderer.py",
    "src/jskc_runtime/final_validation.py",
    "src/jskc_runtime/schema_validation.py",
    # Data & assets
    "src/jskc_runtime/data/theme_library.json",
    "src/jskc_runtime/assets/kangcai-report-template.docx",
    "src/jskc_runtime/assets/integrity-manifest.json",
    # Schemas
    "src/jskc_runtime/schemas/report-content-input.schema.json",
    "src/jskc_runtime/schemas/content.schema.json",
    # Package documentation (required: standalone install needs a README)
    "README.md",
    # Package-pure tests (monorepo-integration classes self-skip when the
    # surrounding monorepo is absent — see _find_monorepo_root in each file)
    "tests/test_kangcai_pipeline.py",
    "tests/test_package_api.py",
    "tests/test_schema_and_profile.py",
    "tests/test_skill_equivalence.py",
    "tests/test_phase9_e2e.py",
    # Test fixtures (every path the exported tests read)
    "tests/fixtures/master-content.json",
    "tests/fixtures/master-questionnaire.xlsx",
    "tests/fixtures/pct-one-percent-probe.xlsx",
    "tests/fixtures/real/adherence-chongqing-content.json",
    "tests/fixtures/real/adherence-chongqing.xlsx",
    "tests/fixtures/real/efficacy-zhejiang-content.json",
    "tests/fixtures/real/efficacy-zhejiang.xlsx",
]

# Optional files: included if present, no warning if missing.
_OPTIONAL_INCLUDES: list[str] = []


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def _collect_files() -> list[tuple[Path, str]]:
    """Return (absolute_path, relative_path) pairs for all files to export."""
    result = []
    missing = []
    for rel in _INCLUDES:
        abs_path = PACKAGE_ROOT / rel
        if abs_path.exists():
            result.append((abs_path, rel))
        elif rel in _OPTIONAL_INCLUDES:
            continue
        else:
            missing.append(rel)
    if missing:
        joined = ", ".join(missing)
        raise FileNotFoundError(f"required export file(s) missing: {joined}")
    return result


def _read_runtime_version() -> str:
    version_file = SRC / "__init__.py"
    for line in version_file.read_text().splitlines():
        if line.startswith("RUNTIME_VERSION"):
            return line.split("=")[1].strip().strip('"').strip("'")
    return "unknown"


def _build_manifest(files: list[tuple[Path, str]], version: str) -> dict:
    manifest = {
        "skill_name": "jiangsu-kangcai-patient-questionnaire",
        "runtime_version": version,
        "generated_at": __import__("datetime").datetime.now(
            tz=__import__("datetime").timezone.utc
        ).isoformat(),
        "files": {},
    }
    for abs_path, rel_path in files:
        manifest["files"][rel_path] = {
            "sha256": _sha256(abs_path),
            "size": abs_path.stat().st_size,
        }
    return manifest


def export(output_dir: Path, *, check: bool = False) -> bool:
    """Export the standalone Skill to *output_dir* (or verify it if *check*).

    Returns True on success.
    """
    files = _collect_files()
    if not files:
        print("ERROR: no files to export", file=sys.stderr)
        return False

    version = _read_runtime_version()
    if check:
        # Materialise a deterministic reference export so generated files are
        # checked with the same SHA-256 guarantees as copied source files.
        with tempfile.TemporaryDirectory() as tmp:
            reference_dir = Path(tmp) / "skill"
            exported_files = _materialize(reference_dir, files, version)
            manifest = _build_manifest(exported_files, version)
        return _check(output_dir, manifest)

    exported_files = _materialize(output_dir, files, version)
    manifest = _build_manifest(exported_files, version)

    # Write manifest
    manifest_path = output_dir / "MANIFEST.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    print(f"Exported standalone Skill v{version} to {output_dir}")
    print(f"  {len(exported_files)} tracked files")
    print(f"  manifest at {manifest_path}")
    return True


def _materialize(
    output_dir: Path,
    files: list[tuple[Path, str]],
    version: str,
) -> list[tuple[Path, str]]:
    """Write an export and return every file that its manifest must cover."""

    # Write to output directory
    output_dir.mkdir(parents=True, exist_ok=True)
    for abs_path, rel_path in files:
        dest = output_dir / rel_path
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(abs_path, dest)

    # Generated scaffolding
    _write_cli_wrapper(output_dir)
    _write_conftest(output_dir)
    _write_pyproject(output_dir, version)
    relative_paths = [rel for _, rel in files]
    relative_paths.extend(["cli.py", "conftest.py", "pyproject.toml"])
    return [(output_dir / rel, rel) for rel in relative_paths]


def _check(published_dir: Path, expected_manifest: dict) -> bool:
    """Verify that *published_dir* matches the expected manifest.

    Compares both the recorded MANIFEST.json AND the actual on-disk file
    SHA-256, so a tampered file is detected even if MANIFEST.json was not
    regenerated.
    """
    if not published_dir.exists():
        print(
            f"FAIL: export directory not found: {published_dir}\n"
            f"      run `export_standalone_skill.py --output {published_dir}` first",
            file=sys.stderr,
        )
        return False

    manifest_path = published_dir / "MANIFEST.json"
    if not manifest_path.exists():
        print(f"FAIL: {manifest_path} not found", file=sys.stderr)
        return False

    published = json.loads(manifest_path.read_text(encoding="utf-8"))

    if published.get("runtime_version") != expected_manifest["runtime_version"]:
        print(
            f"FAIL: version mismatch: published={published.get('runtime_version')} "
            f"expected={expected_manifest['runtime_version']}",
            file=sys.stderr,
        )
        return False

    ok = True
    for rel_path, expected_info in expected_manifest["files"].items():
        pub_info = published.get("files", {}).get(rel_path)
        if pub_info is None:
            print(f"FAIL: missing file in published Skill: {rel_path}", file=sys.stderr)
            ok = False
            continue
        if pub_info["sha256"] != expected_info["sha256"]:
            print(
                f"FAIL: SHA drift (manifest) in {rel_path}: "
                f"published={pub_info['sha256'][:16]}... "
                f"expected={expected_info['sha256'][:16]}...",
                file=sys.stderr,
            )
            ok = False
            continue
        # Verify the actual on-disk file too.
        on_disk = published_dir / rel_path
        if not on_disk.exists():
            print(f"FAIL: file recorded in manifest but missing on disk: {rel_path}", file=sys.stderr)
            ok = False
            continue
        if _sha256(on_disk) != expected_info["sha256"]:
            print(f"FAIL: on-disk SHA drift in {rel_path}", file=sys.stderr)
            ok = False

    for rel_path in published.get("files", {}):
        if rel_path not in expected_manifest["files"]:
            print(f"WARN: extra file in published Skill: {rel_path}", file=sys.stderr)

    if ok:
        print("OK: published Skill matches runtime package")
    return ok


def _write_conftest(output_dir: Path) -> None:
    """Make ``src`` importable so ``pytest`` works without installation.

    This lets `pytest` run straight after export (before `pip install`),
    and also keeps the editable install honest.
    """
    (output_dir / "conftest.py").write_text(
        '''"""Pytest bootstrap for the standalone Kangcai Skill.

Adds the ``src`` layout to ``sys.path`` so ``import jskc_runtime`` works
whether or not the package has been ``pip install``-ed. This file does NOT
reach outside the Skill directory — isolation is preserved.
"""
import sys
from pathlib import Path

_src = Path(__file__).resolve().parent / "src"
if str(_src) not in sys.path:
    sys.path.insert(0, str(_src))
''',
        encoding="utf-8",
    )


def _write_cli_wrapper(output_dir: Path) -> None:
    """Write a minimal CLI wrapper for the standalone Skill."""
    cli = output_dir / "cli.py"
    cli.write_text(
        '''#!/usr/bin/env python3
"""Standalone Kangcai Skill CLI.

Usage:
    python cli.py build-envelope --questionnaire q.xlsx --content c.json --theme "主题名" -o envelope.json
    python cli.py render --envelope envelope.json -o report.docx
    python cli.py validate --docx report.docx --envelope envelope.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Ensure the package is importable from the Skill directory.
_skill_dir = Path(__file__).resolve().parent
_src = _skill_dir / "src"
if str(_src) not in sys.path:
    sys.path.insert(0, str(_src))

from jskc_runtime import build_envelope, render_validated
from jskc_runtime.questionnaire import parse_sheet


def main() -> int:
    parser = argparse.ArgumentParser(description="Kangcai Skill CLI")
    sub = parser.add_subparsers(dest="command")

    # build-envelope
    p_build = sub.add_parser("build-envelope", help="Build content envelope")
    p_build.add_argument("--questionnaire", required=True, help="Path to questionnaire .xlsx")
    p_build.add_argument("--content", required=True, help="Path to report_content.json")
    p_build.add_argument("--theme", required=True, help="Theme name")
    p_build.add_argument("-o", "--output", required=True, help="Output envelope JSON path")

    # render
    p_render = sub.add_parser("render", help="Render envelope to DOCX")
    p_render.add_argument("--envelope", required=True, help="Path to envelope JSON")
    p_render.add_argument("-o", "--output", required=True, help="Output DOCX path")

    # validate
    p_val = sub.add_parser("validate", help="Validate rendered DOCX")
    p_val.add_argument("--docx", required=True, help="Path to DOCX")
    p_val.add_argument("--envelope", required=True, help="Path to envelope JSON")

    args = parser.parse_args()

    if args.command == "build-envelope":
        quest = parse_sheet(Path(args.questionnaire))
        content = json.loads(Path(args.content).read_text(encoding="utf-8"))
        env = build_envelope(
            questionnaire=quest,
            report_content=content,
            theme_name=args.theme,
        )
        Path(args.output).write_text(
            json.dumps(env, indent=2, ensure_ascii=False) + "\\n",
            encoding="utf-8",
        )
        print(f"Envelope written to {args.output}")
        return 0

    elif args.command == "render":
        env = json.loads(Path(args.envelope).read_text(encoding="utf-8"))
        report = render_validated(
            envelope=env,
            output_path=Path(args.output),
        )
        if report["passed"]:
            print(f"DOCX written to {args.output}")
            return 0
        else:
            print(f"Validation failed: {report.get('errors')}", file=sys.stderr)
            return 1

    elif args.command == "validate":
        from jskc_runtime.final_validation import validate
        env = json.loads(Path(args.envelope).read_text(encoding="utf-8"))
        payload = env.get("_render_payload", {})
        report = validate(
            Path(args.docx),
            payload=payload,
            theme_question_count=env["content"]["theme"]["question_count"],
            dimension_count=env["content"]["theme"]["dimension_count"],
        )
        if report["passed"]:
            print("Validation passed")
            return 0
        else:
            print(f"Validation failed: {report.get('errors')}", file=sys.stderr)
            return 1

    else:
        parser.print_help()
        return 1


if __name__ == "__main__":
    sys.exit(main())
''',
        encoding="utf-8",
    )


def _write_pyproject(output_dir: Path, version: str) -> None:
    """Write a minimal pyproject.toml for the standalone Skill."""
    pyproject = output_dir / "pyproject.toml"
    pyproject.write_text(
        f'''[build-system]
requires = ["setuptools>=68", "wheel"]
build-backend = "setuptools.build_meta"

[project]
name = "jiangsu-kangcai-skill"
version = "{version}"
description = "Standalone Kangcai patient questionnaire report Skill"
requires-python = ">=3.10"
dependencies = [
    "openpyxl>=3.1",
    "python-docx>=1.1",
    "jsonschema>=4.20",
]

[project.optional-dependencies]
dev = ["pytest>=7.4"]

[tool.setuptools.packages.find]
where = ["src"]

[tool.setuptools.package-data]
"jskc_runtime" = [
    "data/*.json",
    "schemas/*.json",
    "assets/*.docx",
    "assets/*.json",
]

[tool.pytest.ini_options]
testpaths = ["tests"]
''',
        encoding="utf-8",
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Export standalone Kangcai Skill from jskc-runtime"
    )
    parser.add_argument(
        "--output", "-o",
        type=Path,
        required=True,
        help="Output directory for the standalone Skill",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify that the export at --output matches the runtime package "
             "(SHA-256 diff of MANIFEST.json and on-disk files). Does not write.",
    )
    args = parser.parse_args()

    success = export(args.output, check=args.check)
    return 0 if success else 1


if __name__ == "__main__":
    sys.exit(main())
