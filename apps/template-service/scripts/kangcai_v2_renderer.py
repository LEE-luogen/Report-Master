"""Kangcai v2 renderer adapter (thin wrapper over jskc_runtime).

This adapter is intentionally tiny:

  1. Verify that the incoming envelope declares the v2 profile / schema
     and that ``envelope.content`` validates against
     ``content.schema.json``.
  2. Project the envelope into the render payload via the private
     ``_render_payload`` key that :func:`jskc_runtime.build_envelope`
     attaches, or rebuild it from ``envelope.content`` when missing.
  3. Call :func:`jskc_runtime.render_validated`. Template integrity
     preflight, OOXML rendering and final DOCX validation all happen
     inside the runtime.

No OOXML, table, section or paragraph-style code lives in this file.
Final validation failures bubble up as :class:`FinalValidationError`
and the renderer registry surfaces them as ``OUTPUT_VALIDATION_FAILED``.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from jskc_runtime import TEMPLATE_PATH, render_validated
from jskc_runtime.api import CONTENT_SCHEMA, PROFILE_ID, RENDERER_ID
from jskc_runtime.errors import (
    FinalValidationError,
    PayloadIntegrityError,
    RenderError,
    TemplatePreflightError,
)
from jskc_runtime.schema_validation import validate_envelope_content


def _project_render_payload(envelope: dict) -> dict:
    """Recover ``_render_payload`` if the envelope is missing it.

    ``build_envelope()`` attaches the payload privately so renderers
    never have to rebuild it. When the envelope was serialised across
    the wire the private key may have been stripped, so we project the
    payload from ``envelope.content`` to keep the renderer side robust.
    """
    if "_render_payload" in envelope and envelope["_render_payload"]:
        return envelope["_render_payload"]

    content = envelope.get("content", {}) or {}
    meta = envelope.get("meta", {}) or content.get("report_meta", {})
    payload = {
        "meta": {
            "theme": meta.get("theme", ""),
            "brand": meta.get("brand", ""),
            "product": meta.get("product", ""),
            "region": meta.get("region", ""),
            "survey_period": meta.get("survey_period", ""),
            "service_provider": meta.get("service_provider", ""),
            "valid_count": meta.get("sample_size") or meta.get("valid_count"),
        },
        "cover": content.get("cover", {}),
        "overview": content.get("overview", ""),
        "background": list(content.get("background", []) or []),
        "objectives": list(content.get("objectives", []) or []),
        "survey_info": content.get("survey_info", {}),
        "dimensions": list(content.get("dimensions", []) or []),
        "summary": content.get("summary", {}),
        "theme": content.get("theme", {}),
    }
    return payload


class KangcaiV2RendererError(ValueError):
    """Stable adapter-level error used by the renderer registry."""


def _verify_envelope(envelope: dict) -> None:
    if envelope.get("profile_id") != PROFILE_ID:
        raise KangcaiV2RendererError(
            f"renderer kangcai-docx-v2 accepts profile_id={PROFILE_ID!r}, got {envelope.get('profile_id')!r}"
        )
    if envelope.get("content_schema") != CONTENT_SCHEMA:
        raise KangcaiV2RendererError(
            f"renderer kangcai-docx-v2 accepts content_schema={CONTENT_SCHEMA!r}, "
            f"got {envelope.get('content_schema')!r}"
        )
    rid = envelope.get("renderer_id")
    if rid and rid != RENDERER_ID:
        raise KangcaiV2RendererError(
            f"renderer kangcai-docx-v2 cannot serve renderer_id={rid!r}"
        )

    content = envelope.get("content")
    if not isinstance(content, dict):
        raise KangcaiV2RendererError("envelope.content is required")
    errs = validate_envelope_content(content)
    if errs:
        raise KangcaiV2RendererError(
            "envelope.content failed schema validation: "
            + "; ".join(f"{e['path']}: {e['message']}" for e in errs[:3])
        )


def render_v2(envelope: dict, template_path: Path, output_path: Path) -> dict:
    """Adapter entry point used by the renderer registry."""
    _verify_envelope(envelope)
    # Ensure the runtime can reach a payload — attach if missing.
    if "_render_payload" not in envelope or not envelope["_render_payload"]:
        envelope = dict(envelope)
        envelope["_render_payload"] = _project_render_payload(envelope)

    try:
        report = render_validated(
            envelope=envelope,
            output_path=output_path,
            template_path=template_path,
        )
    except (TemplatePreflightError, RenderError, FinalValidationError, PayloadIntegrityError) as exc:
        raise KangcaiV2RendererError(
            f"{exc.code}: {exc.message}"
        ) from exc
    return report


# ---------------------------------------------------------------------------
# Wrapper class to match the renderer_registry ``_RendererImpl`` Protocol.
class KangcaiV2Renderer:
    def __init__(self, template_path: Path, envelope: dict) -> None:
        self.template_path = Path(template_path)
        self.envelope = envelope

    def render(self, output_path: Path) -> Path:
        out = Path(output_path)
        render_v2(self.envelope, self.template_path, out)
        return out


def kangcai_v2_adapter(
    *,
    content_v1: dict[str, Any] | None = None,
    envelope: dict[str, Any] | None = None,
    template_type: str = "",
    template_doc: Path | None = None,
) -> dict[str, Any]:
    """Content adapter used by renderer_registry.

    Pass through the envelope as-is; the renderer factory consumes it.
    The legacy signature uses ``content_v1`` for v1 — for v2 we accept
    either ``envelope`` or ``content_v1`` (the platform passes whatever
    is on hand). Either way, schema validation happens inside
    :func:`render_v2`.
    """
    payload = envelope if envelope is not None else content_v1
    if payload is None:
        raise KangcaiV2RendererError("v2 adapter received empty payload")
    return payload


def kangcai_v2_output_validator(docx_path: Path, payload: dict) -> None:
    """Phase-6 invariant: there is no separate output validator at the
    adapter layer. ``render_validated`` already deletes the file on
    failure and raises, so by the time we reach here the DOCX is valid.
    """
    if not Path(docx_path).exists():
        raise KangcaiV2RendererError(
            "output_validation_failed: render_validated deleted the output"
        )


def kangcai_v2_renderer_factory(template_path: Path, payload: dict) -> KangcaiV2Renderer:
    return KangcaiV2Renderer(template_path, payload)
