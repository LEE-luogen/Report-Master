"""Fix-JLK v2 content producer — thin adapter over fix_jlk_runtime.

This module is the **HTTP/service boundary** of the v2 producer. It
does not own any business rules: every rule (internal-ref guard,
disclaimer removal, dimension library, envelope assembly, schema
validation) lives in ``fix_jlk_runtime``.

Responsibilities (all thin):

1. Translate producer kwargs (``meta`` / ``content`` / ``questionnaire``)
   into the Runtime's ``build_envelope`` shape.
2. Map Runtime errors to the service-level error codes / messages.
3. Register the v2 profile with ``set_default=False`` so v1 callers
   that resolve by ``profile_id`` alone still get v1. v2 callers
   must explicitly request ``profile_version="2.0.0"``.

The v2 producer does NOT call AI / model clients. AI draft generation
remains on the upstream side (``scripts/generate_markdown.py``); the
producer here only assembles the v2 envelope from the already-drafted
``content`` (a structured dict with ``preface`` / ``project_background``
/ ``result_analysis`` / ``summary`` / ``attachments``).
"""

from __future__ import annotations

from typing import Any

from fix_jlk_runtime import (
    CONTENT_SCHEMA,
    PROFILE_ID,
    PROFILE_VERSION,
    RENDERER_ID,
    RUNTIME_VERSION,
)
from fix_jlk_runtime.api import build_envelope

from scripts.profile_registry import ProfileEntry, register_profile


# Error codes emitted at the producer boundary. Kept stable so the
# template-service and Web layers can branch on them without parsing
# the message.
ERR_V2_INPUT_INVALID = "FIX_JLK_V2_INPUT_INVALID"
ERR_V2_INTERNAL_REF_LEAKED = "FIX_JLK_V2_INTERNAL_REF_LEAKED"
ERR_V2_ENVELOPE_SCHEMA_INVALID = "FIX_JLK_V2_ENVELOPE_SCHEMA_INVALID"
ERR_V2_THEME_NOT_FOUND = "FIX_JLK_V2_THEME_NOT_FOUND"


def _v2_meta_from(
    *,
    questionnaire: dict[str, Any],
    meta: dict[str, Any] | None,
    product: str | None = None,
    region: str | None = None,
    survey_period: str | None = None,
    sample_size: int | None = None,
    service_unit: str | None = None,
    theme: str | None = None,
    **_: Any,
) -> dict[str, Any]:
    """Build the v2 ``meta`` block from producer kwargs.

    Producer kwargs may be None when called via the legacy ``producer``
    hook (which only passes ``questionnaire`` / ``meta`` / ``content``);
    we tolerate that and read from ``meta`` as a fallback.
    """
    out: dict[str, Any] = {
        "report_title": (meta or {}).get("report_title")
        or f"{(product or (meta or {}).get('product', ''))}（{(region or (meta or {}).get('region', ''))}）调研报告",
        "product": product or (meta or {}).get("product", ""),
        "region": region or (meta or {}).get("region", ""),
        "survey_period": survey_period or (meta or {}).get("survey_period", ""),
        "survey_period_display": (meta or {}).get("survey_period_display")
        or (survey_period or ""),
        "sample_size": int(sample_size or (meta or {}).get("sample_size") or 0),
        "theme": theme or (meta or {}).get("theme"),
        "service_unit": service_unit or (meta or {}).get("service_unit"),
        "valid_count": (meta or {}).get("valid_count"),
        "question_count": (meta or {}).get("question_count"),
        "report_date": (meta or {}).get("report_date"),
    }
    return out


def generate_fix_jlk_v2_content(
    questionnaire: dict[str, Any],
    meta: dict[str, Any] | None = None,
    content: dict[str, Any] | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """Generate a v2 envelope for Fix-JLK.

    Parameters
    ----------
    questionnaire
        Parsed questionnaire (from the upstream parser). Used to fill
        ``meta.question_count`` when the producer kwarg does not
        supply it.
    meta
        Optional pre-shaped meta. The function falls back to
        ``**kwargs`` (product / region / survey_period / etc.).
    content
        Already-drafted content (preface / project_background /
        result_analysis / summary / attachments). When ``None`` the
        function raises ``ValueError`` — v2 does not fabricate
        content from scratch.
    **kwargs
        Forwarded to ``_v2_meta_from``.

    Returns
    -------
    dict
        A v2 envelope that validates against
        ``fix_jlk_runtime.schemas.content-envelope.v2.schema.json``.

    Raises
    ------
    ValueError
        If ``content`` is missing required sections, the meta is
        incomplete, the body has internal-ref leaks, or the
        assembled envelope fails schema validation.
    """
    if not content:
        raise ValueError(
            f"{ERR_V2_INPUT_INVALID}: Fix-JLK v2 producer requires a pre-drafted "
            f"`content` block; got None."
        )
    for required in ("preface", "project_background", "result_analysis", "summary"):
        if required not in content:
            raise ValueError(
                f"{ERR_V2_INPUT_INVALID}: missing required section {required!r} "
                f"in v2 content payload."
            )

    v2_meta = _v2_meta_from(
        questionnaire=questionnaire, meta=meta, **kwargs
    )

    if v2_meta.get("sample_size", 0) <= 0:
        raise ValueError(
            f"{ERR_V2_INPUT_INVALID}: v2 meta requires a positive sample_size; "
            f"got {v2_meta.get('sample_size')!r}."
        )

    quality = (meta or {}).get("quality") or {
        "status": "passed",
        "errors": [],
        "warnings": [],
    }

    try:
        envelope = build_envelope(
            meta=_strip_none_meta_fields(v2_meta),
            sections=content,
            quality=quality,
        )
    except ValueError as exc:
        msg = str(exc)
        if "q\\d+" in msg or "q07" in msg or "第" in msg:
            raise ValueError(f"{ERR_V2_INTERNAL_REF_LEAKED}: {msg}") from exc
        if "schema" in msg.lower():
            raise ValueError(f"{ERR_V2_ENVELOPE_SCHEMA_INVALID}: {msg}") from exc
        raise

    return envelope


def _strip_none_meta_fields(meta: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of ``meta`` with ``None`` values removed.

    The v2 envelope schema marks most meta fields as ``type: string``
    with no ``null`` allowance, so absent caller values must be
    dropped (not passed as ``None``) before schema validation. This
    mirrors how ``build_envelope`` silently drops v1-only fields.
    """
    return {k: v for k, v in meta.items() if v is not None}


# ---------------------------------------------------------------------------
# Profile registration
# ---------------------------------------------------------------------------

register_profile(
    ProfileEntry(
        profile_id=PROFILE_ID,
        display_name="Fix-JLK 患者问卷调研报告 v2",
        producer=generate_fix_jlk_v2_content,
        content_schema=CONTENT_SCHEMA,
        preflight=None,  # Runtime already preflights inside build_envelope.
        markdown_stream_generator=None,  # Streaming path lives on the
                                          # legacy v1 entry; v2 returns
                                          # the assembled envelope.
        profile_version=PROFILE_VERSION,
    ),
    set_default=False,  # v1 keeps the legacy default slot.
)

# Re-export so other modules can introspect the producer's identity.
__all__ = [
    "PROFILE_ID",
    "PROFILE_VERSION",
    "CONTENT_SCHEMA",
    "RENDERER_ID",
    "RUNTIME_VERSION",
    "ERR_V2_INPUT_INVALID",
    "ERR_V2_INTERNAL_REF_LEAKED",
    "ERR_V2_ENVELOPE_SCHEMA_INVALID",
    "ERR_V2_THEME_NOT_FOUND",
    "generate_fix_jlk_v2_content",
]
