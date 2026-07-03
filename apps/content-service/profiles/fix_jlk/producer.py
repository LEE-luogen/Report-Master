"""Fix-JLK content producer.

Wraps the existing content generation pipeline as a profile-based producer.
"""
from __future__ import annotations

from typing import Any

from scripts.profile_registry import ProfileEntry, register_profile


def generate_fix_jlk_content(
    questionnaire: dict[str, Any],
    meta: dict[str, Any],
    content: dict[str, Any],
    **kwargs: Any,
) -> dict[str, Any]:
    """Generate structured content for Fix-JLK profile.

    This is a wrapper that delegates to the existing pipeline.
    The actual implementation uses build_structured_content from the
    existing scripts.
    """
    from scripts.build_structured_content import build_structured_content

    return build_structured_content(
        questionnaire,
        meta,
        content,
        **kwargs,
    )


def fix_jlk_preflight(
    meta: dict,
    content: dict,
    *,
    library: dict | None = None,
    questionnaire: dict | None = None,
    **_extra: Any,
) -> dict:
    """Fix-JLK preflight: delegates to the shared preflight_report_content.

    Extra kwargs (``sample_size``, ``survey_period`` etc.) are accepted but
    ignored so the registry can call all profile preflights uniformly.
    """
    from scripts.build_payload import preflight_report_content

    return preflight_report_content(
        meta,
        content,
        library=library,
        questionnaire=questionnaire,
    )


# Register the Fix-JLK profile (v1, retained for history).
register_profile(
    ProfileEntry(
        profile_id="fix-jlk-patient-questionnaire",
        display_name="Fix-JLK 患者问卷调研报告",
        producer=generate_fix_jlk_content,
        content_schema="fix-jlk-content-v1",
        preflight=fix_jlk_preflight,
        profile_version="1.0.0",
    )
)
