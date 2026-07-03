"""Content envelope assembly for fix-jlk-runtime v2.

This module is the **envelope builder**. It takes the structured inputs
that the AI / producer hands in (``meta``, ``sections``, ``quality``)
and returns a strict v2 envelope dict. It is **not** a renderer: it
never touches Word, the template path, or any binary artifact.

The v2 envelope is the wire contract between content-service and
template-service, defined by ``schemas/content-envelope.v2.schema.json``.
Two key v2 changes versus v1 are enforced here:

* **No ``disclaimer`` field** — the v2 envelope root has
  ``additionalProperties: false`` (set in the schema). Any ``disclaimer``
  field on the input is silently dropped; the field is destructive.
* **Internal-ref guard** — all body text in ``sections.preface``,
  ``sections.project_background`` and each ``sections.result_analysis
  .dimensions[].items[].analysis`` paragraph is scanned by
  ``validation.assert_clean_body_text`` and a single ``q\\d+`` leak
  raises ``ValueError``.

The module is dependency-free (only stdlib + jsonschema) so it can be
reused by:

* the content-service producer
* the standalone exported Skill CLI
* tests in this package
"""

from __future__ import annotations

import copy
from typing import Any

from . import CONTENT_SCHEMA, PROFILE_ID, PROFILE_VERSION, RENDERER_ID, RUNTIME_VERSION
from .contracts import load_content_envelope_schema
from .validation import (
    assert_clean_body_text,
    scan_visible_nodes,
)

# Fields the v1 envelope exposed but the v2 envelope must not.
# These names are forbidden at the envelope root.
_FORBIDDEN_ENVELOPE_FIELDS = frozenset({"disclaimer", "renderer"})

# v1 meta fields that the v2 envelope drops (silently stripped on input).
_DROPPED_V1_META_FIELDS = frozenset({"disclaimer_unit", "disclaimer_text"})


def _scan_body_for_internal_refs(sections: dict[str, Any]) -> None:
    """Run the internal-ref guard over every body paragraph.

    Raises ``ValueError`` on the first violation, with a ``location``
    that pinpoints the offending section.
    """
    # Preface — 2 paragraphs.
    for i, para in enumerate(sections.get("preface", {}).get("content", []), start=1):
        assert_clean_body_text(para, location=f"preface 第{i}段")

    # Project background — 2 paragraphs.
    for i, para in enumerate(
        sections.get("project_background", {}).get("content", []), start=1
    ):
        assert_clean_body_text(para, location=f"project_background 第{i}段")

    # 4.x analysis paragraphs.
    for dim_idx, dim in enumerate(sections.get("result_analysis", {}).get("dimensions", []), start=1):
        section_number = dim.get("section_number", f"4.{dim_idx}")
        for item_idx, item in enumerate(dim.get("items", []), start=1):
            question_ref = item.get("question_ref", "")
            subtitle = item.get("subtitle", "")
            analysis = item.get("analysis", "")
            assert_clean_body_text(
                analysis,
                location=f"{section_number} / {question_ref} / {subtitle}",
            )

    # 5.1 / 5.2 / 5.3 sections.
    summary = sections.get("summary", {})
    for i, para in enumerate(summary.get("key_issue_analysis", []), start=1):
        assert_clean_body_text(para, location=f"5.1 / 第{i}段")
    for i, para in enumerate(summary.get("overall_analysis", []), start=1):
        assert_clean_body_text(para, location=f"5.2 / 第{i}段")
    for i, para in enumerate(summary.get("recommendations", []), start=1):
        assert_clean_body_text(para, location=f"5.3 / 第{i}段")


def _strip_v1_meta_fields(meta: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of ``meta`` with v1-only fields removed.

    The v1 envelope accepted ``disclaimer_unit`` and ``disclaimer_text``.
    v2 deletes the disclaimer payload, so we drop these silently. We
    do NOT raise: the meta is producer-supplied and may carry both
    v1 and v2 fields; we only filter what reaches the envelope.
    """
    out = copy.deepcopy(meta)
    for field in _DROPPED_V1_META_FIELDS:
        out.pop(field, None)
    return out


def build_envelope(
    meta: dict[str, Any],
    sections: dict[str, Any],
    quality: dict[str, Any],
) -> dict[str, Any]:
    """Assemble a strict v2 envelope.

    Parameters
    ----------
    meta
        v2 ``meta`` block (report_title / product / region / etc.).
    sections
        v2 ``sections`` block (preface / project_background /
        result_analysis / summary).
    quality
        v2 ``quality`` block (status / errors / warnings).

    Returns
    -------
    dict
        A new envelope dict that validates against
        ``schemas/content-envelope.v2.schema.json``.

    Raises
    ------
    ValueError
        If any body paragraph contains an internal-ref leak, or if
        the meta is missing required fields, or if the assembled
        envelope fails schema validation.
    """
    # Step 1: preflight body text.
    _scan_body_for_internal_refs(sections)

    # Step 2: assemble envelope.
    envelope: dict[str, Any] = {
        "contract_version": CONTENT_SCHEMA,
        "profile_id": PROFILE_ID,
        "profile_version": PROFILE_VERSION,
        "renderer_id": RENDERER_ID,
        "runtime_version": RUNTIME_VERSION,
        "meta": _strip_v1_meta_fields(meta),
        "sections": copy.deepcopy(sections),
        "quality": copy.deepcopy(quality),
    }

    # Step 3: validate the assembled envelope against the v2 schema.
    # This guards against schema drift and any forbidden top-level
    # fields (e.g. accidental ``disclaimer``).
    schema = load_content_envelope_schema()
    import jsonschema

    try:
        jsonschema.validate(envelope, schema)
    except jsonschema.ValidationError as exc:
        raise ValueError(
            f"assembled v2 envelope failed schema validation: {exc.message}"
        ) from exc

    return envelope


def scan_visible_docx_nodes(nodes: list[str], *, location_prefix: str = "docx node") -> None:
    """Public hook for the template-service final validator.

    The template-service renders the envelope into a docx and then
    scans every visible text node (body paragraphs, table cells, header
    / footer runs, chart titles) for internal-ref leaks. This is a
    thin re-export of :func:`fix_jlk_runtime.validation.scan_visible_nodes`
    so the contract is documented in one place (``validation``) and the
    API entry point stays minimal.
    """
    scan_visible_nodes(nodes, location_prefix=location_prefix)


__all__ = [
    "build_envelope",
    "scan_visible_docx_nodes",
    "_FORBIDDEN_ENVELOPE_FIELDS",
    "_DROPPED_V1_META_FIELDS",
]
