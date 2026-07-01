"""Public API for jskc_runtime.

Two entry points are documented:

- :func:`build_envelope` — strict theme match → question binding →
  content preflight → payload build → v2 envelope. Business metadata
  overrides AI metadata; brand is sourced from the theme library;
  AI is forbidden from supplying dimensions, question numbers,
  question text, options, counts or percentages.

- :func:`render_validated` — template SHA preflight → OOXML prototype
  rendering → final DOCX validation. The output file is deleted if
  final validation fails.
"""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any

from . import RUNTIME_VERSION, TEMPLATE_PATH, INTEGRITY_MANIFEST_PATH
from .content_preflight import run_preflight
from .errors import (
    ContentPreflightError,
    FinalValidationError,
    RenderError,
    TemplatePreflightError,
)
from .final_validation import validate as _final_validate
from .payload import build as _build_payload
from .renderer import render as _render_docx
from .template_preflight import run as _template_preflight
from .theme_library import find_theme, load_library

PROFILE_ID = "jiangsu-kangcai-patient-questionnaire"
PROFILE_VERSION = "2.0.0"
CONTENT_SCHEMA = "jiangsu-kangcai-content-v2"
RENDERER_ID = "kangcai-docx-v2"
ENVELOPE_CONTRACT = "report-content-envelope-v1"
PRESENTATION_CONTRACT = {
    "top_level_sections": [
        "报告概述",
        "调研基本信息",
        "样本统计与关键分析",
        "总结",
    ],
    "summary_sections": [
        "总体评价",
        "核心优势",
        "存在不足",
        "针对性建议",
        "未来展望",
    ],
}


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------
_META_OVERRIDE_KEYS = (
    "theme",
    "product",
    "region",
    "survey_period",
    "valid_count",
    "service_provider",
)


def _merge_meta(ai_meta: dict, theme: dict, overrides: dict | None) -> dict:
    """Build the authoritative meta dict.

    Order of authority (high → low):
      1. ``overrides`` (business inputs supplied by the platform).
      2. ``theme_library`` (``brand``, ``product`` defaults).
      3. AI-provided ``meta`` (only used when no override and theme has
         no default for that key; ``brand`` from AI is always ignored).
    """
    merged: dict[str, Any] = {}
    # Pull anything the AI sent except ``brand`` (always sourced from theme)
    for k, v in (ai_meta or {}).items():
        if k == "brand":
            continue
        merged[k] = v
    # Theme defaults / authoritative fields
    merged["brand"] = theme.get("brand", "")
    if "product" not in merged or not merged.get("product"):
        merged["product"] = theme.get("product", "")
    if "theme" not in merged or not merged.get("theme"):
        merged["theme"] = theme.get("theme", "")
    # Business overrides — highest priority
    if overrides:
        for k in _META_OVERRIDE_KEYS:
            if k in overrides and overrides[k] is not None and overrides[k] != "":
                merged[k] = overrides[k]
    return merged


# ---------------------------------------------------------------------------
def build_envelope(
    *,
    questionnaire: dict,
    report_content: dict,
    theme_name: str,
    overrides: dict | None = None,
) -> dict:
    """Build a fully validated v2 envelope from inputs.

    Parameters
    ----------
    questionnaire
        Output of :func:`jskc_runtime.questionnaire.parse_sheet` or an
        equivalent normalized JSON.
    report_content
        AI-supplied interpretive content. Will be deep-copied; its
        ``meta`` block is merged with business overrides via
        :func:`_merge_meta`.
    theme_name
        Raw theme name to look up. Strict matching only.
    overrides
        Business-supplied metadata that beats the AI's ``meta``. Allowed
        keys: theme, product, region, survey_period, valid_count,
        service_provider.

    Raises
    ------
    ThemeNotFoundError
        Theme name is empty or not in the library.
    ContentPreflightError
        Preflight (binding + content) failed.
    """
    library = load_library()
    theme = find_theme(library, theme_name)

    content = deepcopy(report_content) if report_content else {}
    ai_meta = content.get("meta") or {}
    meta = _merge_meta(ai_meta, theme, overrides)
    content["meta"] = meta

    preflight = run_preflight(content, questionnaire, theme)
    if not preflight["passed"]:
        raise ContentPreflightError(
            f"content preflight failed with {preflight['error_count']} error(s)",
            details=preflight["errors"],
        )

    payload = _build_payload(content, questionnaire, theme)

    warnings = preflight.get("warnings", [])
    quality_status = "review_required" if warnings else "passed"

    envelope = {
        "contract_version": ENVELOPE_CONTRACT,
        "profile_id": PROFILE_ID,
        "profile_version": PROFILE_VERSION,
        "content_schema": CONTENT_SCHEMA,
        "renderer_id": RENDERER_ID,
        "runtime_version": RUNTIME_VERSION,
        "presentation_contract": deepcopy(PRESENTATION_CONTRACT),
        "meta": {
            "product": meta.get("product", ""),
            "brand": meta.get("brand", ""),
            "region": meta.get("region", ""),
            "theme": meta.get("theme", ""),
            "survey_period": meta.get("survey_period", ""),
            "sample_size": meta.get("valid_count", 0),
            "service_provider": meta.get("service_provider", ""),
        },
        "content": {
            "report_meta": dict(meta),
            "cover": payload["cover"],
            "overview": payload["overview"],
            "background": payload["background"],
            "objectives": payload["objectives"],
            "survey_info": payload["survey_info"],
            "dimensions": payload["dimensions"],
            "summary": payload["summary"],
            "theme": payload["theme"],
        },
        "quality": {
            "status": quality_status,
            "errors": [],
            "warnings": warnings,
            "binding": preflight.get("binding", {}),
        },
        # ``payload`` is duplicated under a private key so the renderer
        # adapter can project envelope → render payload without
        # re-deriving structure. Adapters must treat this as opaque.
        "_render_payload": payload,
    }
    return envelope


# ---------------------------------------------------------------------------
def render_validated(
    *,
    envelope: dict,
    output_path: Path | str,
    template_path: Path | None = None,
) -> dict:
    """Render the envelope into a DOCX and run final validation.

    The output file is deleted if final validation fails. Returns the
    validation report (always includes ``passed`` and ``errors``).
    """
    tpath = Path(template_path) if template_path is not None else TEMPLATE_PATH
    out_path = Path(output_path)

    pf = _template_preflight(tpath, INTEGRITY_MANIFEST_PATH)
    if not pf["passed"]:
        raise TemplatePreflightError(
            f"template preflight failed with {pf['error_count']} error(s)",
            details=[{"message": e} for e in pf["errors"]],
        )

    payload = envelope.get("_render_payload")
    if payload is None:
        raise RenderError("envelope missing _render_payload; build_envelope() must produce it")

    try:
        _render_docx(payload, tpath, out_path)
    except Exception as exc:  # pragma: no cover - python-docx errors are surfaced verbatim
        raise RenderError(f"OOXML rendering failed: {exc}") from exc

    theme_q = int(envelope["content"]["theme"]["question_count"])
    theme_d = int(envelope["content"]["theme"]["dimension_count"])
    meta = envelope.get("meta", {})

    validation = _final_validate(
        out_path,
        payload=payload,
        theme_question_count=theme_q,
        dimension_count=theme_d,
        expected_brand=meta.get("brand"),
        expected_region=meta.get("region"),
        expected_period=meta.get("survey_period"),
        expected_valid_count=meta.get("sample_size"),
    )

    if not validation["passed"]:
        if out_path.exists():
            out_path.unlink()
        raise FinalValidationError(
            f"final validation failed with {validation['error_count']} error(s)",
            details=validation["errors"],
        )

    validation["template_sha256"] = pf["template_sha256"]
    return validation
