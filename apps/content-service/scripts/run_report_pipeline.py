#!/usr/bin/env python3
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Iterator

try:
    from .build_payload import build_payload, parse_markdown_content, validate_payload, PreflightError, preflight_report_content, load_dimension_library
    from .build_structured_content import build_structured_content
    from .final_validate_docx import FinalValidationError, validate_docx
    from .parse_questionnaire import parse_sheet
    from .render_from_template import TemplateRenderer
    from .template_contract import ContractError, load_manifest
    from .template_preflight import TemplatePreflightError, preflight_template
except ImportError:
    from build_payload import build_payload, parse_markdown_content, validate_payload, PreflightError, preflight_report_content, load_dimension_library
    from build_structured_content import build_structured_content
    from final_validate_docx import FinalValidationError, validate_docx
    from parse_questionnaire import parse_sheet
    from render_from_template import TemplateRenderer
    from template_contract import ContractError, load_manifest
    from template_preflight import TemplatePreflightError, preflight_template


ROOT = Path(__file__).resolve().parents[1]


# Ordered phase names recorded in run_manifest.json/timings.json. Keep stable so
# downstream perf comparisons can read them by key.  ai_content_generation and
# local_retry are optional phases recorded only when parallel/retry is used by
# external orchestration.
PHASE_NAMES = (
    "parse_questionnaire",
    "preflight_content",
    "ai_content_generation",
    "build_payload",
    "build_structured_content",
    "template_preflight",
    "render_docx",
    "local_retry",
    "final_validate_docx",
    "total",
)


class PipelineFinalValidationError(RuntimeError):
    """Raised when the rendered docx fails final validation.

    Unlike the previous warning-only behaviour, this error indicates that the
    final docx has been removed and must NOT be delivered. The run directory is
    retained on disk so the caller can inspect ``final_validation_error.json``
    and the partially-built artifacts.
    """

    def __init__(self, message: str, run_dir: Path) -> None:
        super().__init__(message)
        self.run_dir = run_dir


class PhaseTimer:
    """Collect elapsed wall-clock seconds per pipeline phase.

    Usage::

        timer = PhaseTimer()
        with timer.phase("render_docx"):
            ...
        timer.record_total(start)
        timer.as_dict()  # {phase: seconds, ...}
    """

    def __init__(self) -> None:
        self._timings: dict[str, float] = {}

    @contextmanager
    def phase(self, name: str) -> Iterator[None]:
        if name not in PHASE_NAMES:
            raise ValueError(f"unknown phase name: {name}")
        start = time.perf_counter()
        try:
            yield
        finally:
            self._timings[name] = round(time.perf_counter() - start, 6)

    def record_total(self, start: float) -> None:
        self._timings["total"] = round(time.perf_counter() - start, 6)

    def as_dict(self) -> dict[str, float]:
        return dict(self._timings)


def slugify(text: str) -> str:
    cleaned = re.sub(r"[^\w\u4e00-\u9fff-]+", "-", text.strip(), flags=re.UNICODE)
    cleaned = re.sub(r"-{2,}", "-", cleaned).strip("-")
    return cleaned or "report"


def default_run_dir(questionnaire_path: Path, content_path: Path) -> Path:
    seed = f"{questionnaire_path.resolve()}|{content_path.resolve()}|{datetime.now().isoformat()}"
    digest = hashlib.sha1(seed.encode("utf-8")).hexdigest()[:8]
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    stem = slugify(questionnaire_path.stem)
    return ROOT / "tmp" / "runs" / f"{stamp}-{stem}-{digest}"


def file_sha1(path: Path) -> str:
    digest = hashlib.sha1()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def file_info(path: Path) -> dict:
    resolved = path.resolve()
    stat = resolved.stat()
    return {
        "path": str(resolved),
        "mtime": stat.st_mtime,
        "sha1": file_sha1(resolved),
    }


def ensure_tasks_dir(run_dir: Path) -> Path:
    """Create and return the tasks/ subdirectory under a run directory.

    Each task result is stored as tasks/<task_id>.json by the external
    orchestration layer.  This helper is exposed so callers can create the
    directory once at run start.
    """
    tasks_dir = run_dir / "tasks"
    tasks_dir.mkdir(parents=True, exist_ok=True)
    return tasks_dir


def save_task_unit(run_dir: Path, task_id: str, unit_ref: str, paragraph: str) -> Path:
    """Persist a single generation unit (e.g. q01, 5.1-1) to tasks/<task_id>.json.

    The file is a dict keyed by unit_ref.  Each save merges into the existing
    file so that multiple units belonging to the same task_id accumulate.
    Returns the path to the task JSON file.
    """
    tasks_dir = ensure_tasks_dir(run_dir)
    path = tasks_dir / f"{task_id}.json"
    lock_path = tasks_dir / f".{task_id}.lock"
    with lock_path.open("a+", encoding="utf-8") as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        try:
            if path.exists():
                data = json.loads(path.read_text(encoding="utf-8"))
            else:
                data = {"task_id": task_id, "results": {}}
            data["results"][unit_ref] = paragraph

            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=tasks_dir,
                prefix=f".{task_id}.",
                suffix=".tmp",
                delete=False,
            ) as temp_file:
                temp_path = Path(temp_file.name)
                json.dump(data, temp_file, ensure_ascii=False, indent=2)
                temp_file.flush()
                os.fsync(temp_file.fileno())
            os.replace(temp_path, path)
        finally:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
    return path


def load_task_results(run_dir: Path, task_id: str) -> dict[str, str]:
    """Load persisted results for a task_id.  Returns {unit_ref: paragraph}."""
    path = run_dir / "tasks" / f"{task_id}.json"
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return data.get("results", {})


def finalize_with_validation(output_docx: Path, payload: dict, run_dir: Path) -> None:
    """Run final validation and enforce fail-fast removal of the output docx.

    On validation failure this function:
      * deletes ``output_docx`` so it cannot be mistaken for a deliverable,
      * writes ``run_dir/final_validation_error.json`` with the error message,
      * raises :class:`PipelineFinalValidationError`.

    On success the docx is left in place and no error file is written.
    """
    try:
        validate_docx(output_docx, payload)
    except FinalValidationError as exc:
        message = str(exc)
        error_path = run_dir / "final_validation_error.json"
        error_path.write_text(
            json.dumps(
                {
                    "error": message,
                    "output_docx": str(output_docx.resolve()),
                    "run_dir": str(run_dir.resolve()),
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        try:
            output_docx.unlink()
        except FileNotFoundError:
            pass
        raise PipelineFinalValidationError(message, run_dir) from exc


def run_template_preflight(payload: dict, run_dir: Path) -> dict:
    """Run the bundled template contract in fail-fast mode and persist it."""
    manifest_path = ROOT / "templates" / "efficacy" / "manifest.json"
    result_path = run_dir / "template_preflight.json"
    try:
        contract = load_manifest(manifest_path)
        result = preflight_template(contract, payload, mode="fail")
    except TemplatePreflightError as exc:
        result_path.write_text(
            json.dumps(exc.result, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        raise
    except ContractError as exc:
        result = {
            "status": "error",
            "mode": "fail",
            "errors": [{"code": exc.code, "message": str(exc)}],
            "warnings": [],
        }
        result_path.write_text(
            json.dumps(result, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        raise
    result_path.write_text(
        json.dumps(result, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the patient report pipeline in an isolated per-run directory.")
    parser.add_argument("questionnaire_xlsx")
    parser.add_argument("report_content")
    parser.add_argument("--run-dir")
    parser.add_argument("--output-docx")
    parser.add_argument(
        "--output-content-json",
        help=(
            "When provided, run only the content-service path: parse questionnaire, "
            "preflight content, build structured_content.v1 JSON and write it here. "
            "Skip template preflight, render and final docx validation."
        ),
    )
    parser.add_argument("--product")
    parser.add_argument("--region")
    parser.add_argument("--time")
    parser.add_argument("--attachment-name")
    parser.add_argument("--survey-period")
    parser.add_argument("--sample-size")
    parser.add_argument("--valid-count")
    parser.add_argument("--disclaimer-unit")
    args = parser.parse_args()

    questionnaire_path = Path(args.questionnaire_xlsx)
    report_content_path = Path(args.report_content)
    run_dir = Path(args.run_dir) if args.run_dir else default_run_dir(questionnaire_path, report_content_path)
    run_dir.mkdir(parents=True, exist_ok=False)

    timer = PhaseTimer()
    total_start = time.perf_counter()

    with timer.phase("parse_questionnaire"):
        questionnaire = parse_sheet(questionnaire_path)
        questionnaire_json = run_dir / "questionnaire.json"
        questionnaire_json.write_text(json.dumps(questionnaire, ensure_ascii=False, indent=2), encoding="utf-8")

    meta, content = parse_markdown_content(report_content_path)

    # ── Preflight: validate draft completeness before expensive build ──
    with timer.phase("preflight_content"):
        library = load_dimension_library()
        try:
            preflight_result = preflight_report_content(
                meta, content,
                library=library,
                questionnaire=questionnaire,
            )
        except PreflightError as exc:
            print(str(exc), file=sys.stderr)
            print(f"Run directory retained for diagnosis: {run_dir.resolve()}", file=sys.stderr)
            preflight_json = run_dir / "preflight.json"
            preflight_json.write_text(json.dumps(exc.result, ensure_ascii=False, indent=2), encoding="utf-8")
            sys.exit(1)

        preflight_json = run_dir / "preflight.json"
        preflight_json.write_text(json.dumps(preflight_result, ensure_ascii=False, indent=2), encoding="utf-8")

    # ── Content-service path: structured_content.v1 JSON only ──
    if args.output_content_json:
        with timer.phase("build_structured_content"):
            structured = build_structured_content(
                questionnaire,
                meta,
                content,
                product=args.product,
                region=args.region,
                survey_period=args.survey_period,
                sample_size=int(args.sample_size) if args.sample_size else None,
                valid_count=int(args.valid_count) if args.valid_count else None,
                service_unit=args.disclaimer_unit,
            )

        timer.record_total(total_start)
        structured["timings"] = timer.as_dict()

        output_path = Path(args.output_content_json)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(structured, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        (run_dir / "structured_content.json").write_text(
            json.dumps(structured, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        (run_dir / "timings.json").write_text(
            json.dumps(timer.as_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(output_path.resolve())
        return

    with timer.phase("build_payload"):
        payload = build_payload(questionnaire, meta, content, args)
        validate_payload(payload)

        payload_json = run_dir / "report_payload.json"
        payload_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    with timer.phase("template_preflight"):
        try:
            run_template_preflight(payload, run_dir)
        except (ContractError, TemplatePreflightError) as exc:
            print(f"TEMPLATE_PREFLIGHT_FAILED: {exc}", file=sys.stderr)
            print(f"Run directory retained for diagnosis: {run_dir.resolve()}", file=sys.stderr)
            sys.exit(1)

    output_docx = Path(args.output_docx) if args.output_docx else run_dir / "report.docx"
    output_docx.parent.mkdir(parents=True, exist_ok=True)

    with timer.phase("render_docx"):
        TemplateRenderer(Path(payload["meta"]["template_doc"]), payload).render(output_docx)

    timings_partial = timer.as_dict()
    manifest = {
        "skill_root": str(ROOT.resolve()),
        "run_dir": str(run_dir.resolve()),
        "scripts": {
            "run_report_pipeline": file_info(Path(__file__)),
            "build_payload": file_info(ROOT / "scripts" / "build_payload.py"),
            "render_from_template": file_info(ROOT / "scripts" / "render_from_template.py"),
            "final_validate_docx": file_info(ROOT / "scripts" / "final_validate_docx.py"),
        },
        "template_doc": file_info(Path(payload["meta"]["template_doc"])),
        "inputs": {
            "questionnaire_xlsx": file_info(questionnaire_path),
            "report_content": file_info(report_content_path),
        },
        "artifacts": {
            "questionnaire_json": file_info(questionnaire_json),
            "payload_json": file_info(payload_json),
            "output_docx": str(output_docx.resolve()),
        },
        # Timings recorded so far. The final_validate_docx phase is appended
        # after validation completes so that callers can distinguish
        # render-only vs. render+validate cost.
        "timings_seconds": timings_partial,
    }
    manifest_json = run_dir / "run_manifest.json"
    manifest_json.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    try:
        with timer.phase("final_validate_docx"):
            finalize_with_validation(output_docx, payload, run_dir)
    except PipelineFinalValidationError as exc:
        timer.record_total(total_start)
        manifest["timings_seconds"] = timer.as_dict()
        manifest_json.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        (run_dir / "timings.json").write_text(
            json.dumps(timer.as_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"FINAL_VALIDATION_ERROR: {exc}", file=sys.stderr)
        print(f"Run diagnostics retained at: {run_dir.resolve()}", file=sys.stderr)
        sys.exit(2)

    timer.record_total(total_start)
    manifest["timings_seconds"] = timer.as_dict()
    manifest_json.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    (run_dir / "timings.json").write_text(
        json.dumps(timer.as_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print(output_docx.resolve())


if __name__ == "__main__":
    main()
