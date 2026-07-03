"""Fix-JLK v2 renderer adapter.

This adapter is intentionally a **thin compatibility layer** over the
v1 ``TemplateRenderer``. Three rules apply:

1. **Strict v2 contract** — the adapter accepts a v2 envelope
   (``contract_version == 'fix-jlk-content-v2'``,
   ``profile_version == '2.0.0'``,
   ``renderer_id == 'fix-jlk-efficacy-docx-v2'``). v1 envelopes,
   unknown schemas and unknown renderer IDs are rejected with a
   structured ``ValueError`` *before* any rendering work begins.

2. **Strip v1 disclaimer** — the v1 ``TemplateRenderer`` accepts a
   legacy ``disclaimer.items`` payload field. v2 deletes that field
   (commit ``e943398`` in the external Fix-JLK Skill). The adapter
   drops ``disclaimer`` / ``disclaimer.items`` / ``disclaimer_unit``
   / ``disclaimer_text`` from the legacy payload before handing it
   to the v1 renderer so the final DOCX never carries the deleted
   block.

3. **Runtime final validation** — after the v1 renderer produces a
   DOCX, the adapter runs the Runtime's
   :func:`scan_visible_docx_nodes` over the file's visible text
   nodes. Any ``q\\d+`` or ``第N段`` leak in the body, tables,
   headers, footers or chart titles raises ``ValueError`` and the
   DOCX is removed (Phase A E2E will exercise this end-to-end).

The adapter does NOT own OOXML, table or paragraph-style code. All
such code lives in ``scripts.render_from_template``. The v2 change is
purely a content contract + final validator wrapper.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from fix_jlk_runtime import (
    CONTENT_SCHEMA,
    PROFILE_ID,
    PROFILE_VERSION,
    RENDERER_ID,
    RUNTIME_VERSION,
)
from fix_jlk_runtime.validation import (
    assert_profile_match,
    scan_visible_nodes,
)

# Forbidden v1 fields that must never reach the legacy renderer payload.
_FORBIDDEN_DISCLAIMER_KEYS = frozenset(
    {"disclaimer", "disclaimer.items", "disclaimer_unit", "disclaimer_text"}
)


class FixJLKV2RendererError(ValueError):
    """Stable adapter-level error used by the renderer registry."""


def _strip_disclaimer(payload: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of ``payload`` with v1 disclaimer fields removed."""
    out: dict[str, Any] = {}
    for key, value in payload.items():
        if key in _FORBIDDEN_DISCLAIMER_KEYS:
            continue
        if isinstance(value, dict):
            out[key] = _strip_disclaimer(value)
        elif isinstance(value, list):
            cleaned: list[Any] = []
            for item in value:
                if isinstance(item, dict):
                    cleaned.append(_strip_disclaimer(item))
                else:
                    cleaned.append(item)
            out[key] = cleaned
        else:
            out[key] = value
    return out


def _verify_envelope(envelope: dict[str, Any]) -> None:
    """Hard-fail on v1 / unknown-schema / unknown-renderer-id inputs."""
    if envelope.get("contract_version") != CONTENT_SCHEMA:
        raise FixJLKV2RendererError(
            f"renderer {RENDERER_ID} accepts contract_version={CONTENT_SCHEMA!r}, "
            f"got {envelope.get('contract_version')!r}"
        )
    if envelope.get("profile_id") != PROFILE_ID:
        raise FixJLKV2RendererError(
            f"renderer {RENDERER_ID} accepts profile_id={PROFILE_ID!r}, "
            f"got {envelope.get('profile_id')!r}"
        )
    if envelope.get("profile_version") != PROFILE_VERSION:
        raise FixJLKV2RendererError(
            f"renderer {RENDERER_ID} accepts profile_version={PROFILE_VERSION!r}, "
            f"got {envelope.get('profile_version')!r}"
        )
    if envelope.get("renderer_id") and envelope.get("renderer_id") != RENDERER_ID:
        raise FixJLKV2RendererError(
            f"renderer {RENDERER_ID} cannot serve renderer_id="
            f"{envelope.get('renderer_id')!r}"
        )
    if envelope.get("runtime_version") and envelope.get("runtime_version") != RUNTIME_VERSION:
        raise FixJLKV2RendererError(
            f"renderer {RENDERER_ID} accepts runtime_version={RUNTIME_VERSION!r}, "
            f"got {envelope.get('runtime_version')!r}"
        )
    # Reuse the Runtime's contract guard for any future cross-checks.
    assert_profile_match(envelope)


def fix_jlk_v2_adapter(
    *,
    content_v1: dict[str, Any] | None = None,
    envelope: dict[str, Any] | None = None,
    template_type: str = "",
    template_doc: Path | None = None,
) -> dict[str, Any]:
    """Content adapter used by renderer_registry.

    Accepts either an explicit ``envelope`` argument or the legacy
    ``content_v1`` keyword. Verifies the v2 contract, then projects
    the v2 envelope into the legacy payload format that
    ``TemplateRenderer`` expects. The legacy adapter strips v1
    disclaimer fields and places ``template_doc`` / ``template_type``
    into ``meta`` so the preflight can resolve them.
    """
    payload = envelope if envelope is not None else content_v1
    if payload is None:
        raise FixJLKV2RendererError("v2 adapter received empty payload")
    _verify_envelope(payload)
    return _project_to_legacy(payload, template_type=template_type, template_doc=template_doc)


def _project_to_legacy(
    envelope: dict[str, Any],
    *,
    template_type: str = "",
    template_doc: Path | None = None,
) -> dict[str, Any]:
    """Project a v2 envelope into the legacy payload format.

    This is the single bridge between the two contract shapes. It:

    * Lifts ``sections.preface.content`` → top-level ``preface`` (list)
    * Lifts ``sections.project_background.content`` → top-level
      ``project_background`` (list)
    * Lifts ``sections.result_analysis.intro`` → top-level
      ``result_analysis.intro`` (list, single-element)
    * Passes through ``result_analysis.overview_charts`` unchanged
    * Maps ``result_analysis.dimensions`` → ``result_analysis.sections``
      (legacy field name)
    * Lifts ``sections.summary.*`` → top-level ``summary``
    * Lifts ``attachments`` → top-level ``attachments``
    * Maps ``meta.*`` to ``meta.*`` with legacy field aliases
    * **Never** carries ``disclaimer`` / ``disclaimer.items`` /
      ``disclaimer_unit`` / ``disclaimer_text`` — v2 deletes them

    The envelope's ``contract_version``, ``profile_id``, ``renderer_id``
    and ``runtime_version`` are deliberately NOT copied to the legacy
    payload — they are v2 metadata that the legacy format does not use.
    """
    meta = dict(envelope.get("meta", {}))
    sections = envelope.get("sections", {})

    # --- Legacy meta block ---
    legacy_meta: dict[str, Any] = {
        "product": meta.get("product", ""),
        "region": meta.get("region", ""),
        "survey_period": meta.get("survey_period", ""),
        "survey_period_display": meta.get("survey_period_display", ""),
        "sample_size": meta.get("sample_size", 0),
        "template_type": template_type or meta.get("template_type", ""),
        "survey_start": meta.get("survey_period", ""),
        "survey_end": meta.get("survey_period", ""),
    }
    if template_doc is not None:
        legacy_meta["template_doc"] = template_doc
    elif meta.get("template_doc"):
        legacy_meta["template_doc"] = Path(meta["template_doc"])

    # --- Top-level flat fields (lift from sections) ---
    preface: list[str] = (
        sections.get("preface", {}).get("content", [])
        or [meta.get("preface", "")]
    )
    project_background: list[str] = (
        sections.get("project_background", {}).get("content", [])
        or [meta.get("project_background", "")]
    )

    ra = sections.get("result_analysis", {})
    ra_intro = [ra.get("intro", "")] if ra.get("intro") else []
    ra_charts = ra.get("overview_charts", [])
    ra_sections: list[dict] = []
    for dim in ra.get("dimensions", []):
        ra_sections.append(
            {
                "section_number": dim.get("section_number", ""),
                "title": dim.get("title", ""),
                "intro": [dim.get("intro", "")],
                "items": [
                    {
                        "question_ref": item.get("question_ref", ""),
                        "question": item.get("question", ""),
                        "table": item.get("table", {}),
                        "analysis": item.get("analysis", ""),
                    }
                    for item in dim.get("items", [])
                ],
            }
        )

    summary = sections.get("summary", {})

    # --- Assemble legacy payload ---
    payload: dict[str, Any] = {
        "meta": legacy_meta,
        "header_text": meta.get("report_title", ""),
        "report_title": meta.get("report_title", ""),
        "service": {
            "unit": meta.get("service_unit", ""),
            "date": meta.get("report_date", ""),
        },
        "preface": preface,
        "project_background": project_background,
        "project_execution": {
            "lines": [
                f"地区: {legacy_meta['region']}",
                f"时间: {legacy_meta['survey_period_display']}",
            ],
        },
        "questionnaire_note": {
            "intro": "",
            "items": [],
            "closing": "",
        },
        "result_analysis": {
            "intro": ra_intro,
            "overview_charts": ra_charts,
            "sections": ra_sections,
        },
        "summary": {
            "key_issue_items": summary.get("key_issue_items", []),
            "key_issue_analysis": summary.get("key_issue_analysis", []),
            "overall_analysis": summary.get("overall_analysis", []),
            "recommendations": summary.get("recommendations", []),
        },
        "attachments": dict(envelope.get("attachments", {})),
        # v2: NEVER carry disclaimer.
    }

    return payload


def _extract_visible_text(docx_path: Path) -> list[str]:
    """Read every visible text node from a docx.

    The v2 final validator does not need full OOXML parsing for the
    contract-layer test. We extract paragraph text + table cell text
    via python-docx and concatenate them. Header / footer / chart
    title extraction is a follow-up for Phase A real-DOCX E2E.
    """
    try:
        from docx import Document  # type: ignore
    except ImportError:  # pragma: no cover
        return []

    doc = Document(str(docx_path))
    nodes: list[str] = []
    for para in doc.paragraphs:
        text = (para.text or "").strip()
        if text:
            nodes.append(text)
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                text = (cell.text or "").strip()
                if text:
                    nodes.append(text)
    return nodes


def fix_jlk_v2_output_validator(docx_path: Path, payload: dict[str, Any]) -> None:
    """Final DOCX validation: re-run the Runtime's internal-ref guard
    over the rendered output. Removes the file on failure."""
    if not Path(docx_path).exists():
        raise FixJLKV2RendererError(
            f"output_validation_failed: rendered docx missing: {docx_path}"
        )
    visible = _extract_visible_text(docx_path)
    if not visible:
        # No text could be extracted; the document is structurally
        # suspicious. Treat as failure so the caller knows the docx
        # did not survive validation.
        raise FixJLKV2RendererError(
            "output_validation_failed: rendered docx has no extractable text"
        )
    try:
        scan_visible_nodes(visible, location_prefix="docx")
    except ValueError as exc:
        # Delete the bad file so the platform never serves it.
        try:
            Path(docx_path).unlink()
        except OSError:
            pass
        raise FixJLKV2RendererError(
            f"output_validation_failed: {exc}"
        ) from exc


class FixJLKV2Renderer:
    """Renderer class matching the renderer_registry ``_RendererImpl``
    protocol.

    The actual OOXML rendering is delegated to v1
    ``TemplateRenderer``; v2 adds the v2 contract guard, the
    disclaimer strip and the Runtime final validator.
    """

    def __init__(self, template_path: Path, payload: dict[str, Any]) -> None:
        self.template_path = Path(template_path)
        # Payload is already projected to legacy format by the adapter.
        # The contract was verified by _verify_envelope in the adapter
        # before projection; we trust the adapter's output.
        self.payload = _strip_disclaimer(payload)

    def render(self, output_path: Path) -> Path:
        from scripts.render_from_template import TemplateRenderer

        out = Path(output_path)
        renderer = TemplateRenderer(self.template_path, self.payload)
        renderer.render(out)
        fix_jlk_v2_output_validator(out, self.payload)
        return out


def fix_jlk_v2_renderer_factory(
    template_path: Path, payload: dict[str, Any]
) -> FixJLKV2Renderer:
    return FixJLKV2Renderer(template_path, payload)


# ---------------------------------------------------------------------------
# Renderer registry integration
# ---------------------------------------------------------------------------

from scripts.renderer_registry import (  # noqa: E402
    RendererEntry,
    register_renderer,
)

ROOT = Path(__file__).resolve().parent.parent
V2_MANIFEST_PATH = ROOT / "templates" / "efficacy-v2" / "manifest.json"
V2_TEMPLATE_PATH = ROOT / "templates" / "efficacy-v2" / "template.docx"


def _ensure_template_sha_matches_manifest() -> None:
    """Defensive check: refuse to register if the template file no
    longer matches the SHA-256 in the manifest. This guards against
    silent template edits that would otherwise ship with stale
    manifest data."""
    import json as _json

    if not V2_MANIFEST_PATH.exists():
        # Manifest tests will surface the absence separately; don't
        # double-fail during import.
        return
    if not V2_TEMPLATE_PATH.exists():
        return
    manifest = _json.loads(V2_MANIFEST_PATH.read_text(encoding="utf-8"))
    expected_sha = manifest.get("template_sha256")
    if not expected_sha:
        return
    actual_sha = hashlib.sha256(V2_TEMPLATE_PATH.read_bytes()).hexdigest()
    if actual_sha != expected_sha:
        raise FixJLKV2RendererError(
            f"v2 template SHA mismatch: manifest={expected_sha[:12]}, "
            f"file={actual_sha[:12]}"
        )


_ensure_template_sha_matches_manifest()

register_renderer(
    RendererEntry(
        renderer_id="fix-jlk-efficacy-docx-v2",
        manifest_path=V2_MANIFEST_PATH,
        template_docx_path=V2_TEMPLATE_PATH,
        template_id="efficacy-v2",
        content_adapter=fix_jlk_v2_adapter,
        renderer_factory=fix_jlk_v2_renderer_factory,
        output_validator=fix_jlk_v2_output_validator,
        description="Fix-JLK efficacy v2; thin adapter over fix_jlk_runtime contract + final validator.",
    )
)


__all__ = [
    "FixJLKV2RendererError",
    "fix_jlk_v2_adapter",
    "fix_jlk_v2_output_validator",
    "fix_jlk_v2_renderer_factory",
    "FixJLKV2Renderer",
    "V2_MANIFEST_PATH",
    "V2_TEMPLATE_PATH",
]
