"""Kangcai v2 producer — thin adapter over jskc_runtime.

This module replaces the v1 mechanical producer (dim_size=5, default
insights, six-section Markdown prompt). It contains **no** business
logic: every transformation lives in :mod:`jskc_runtime`. The only
responsibilities here are:

  1. Validate the AI draft body against
     ``report-content-input.schema.json``.
  2. Strip Markdown code fences and parse JSON.
  3. Merge platform-supplied overrides (theme/product/region/
     survey_period/valid_count/service_provider). Brand comes from the
     theme library; AI is forbidden from supplying it.
  4. Call :func:`jskc_runtime.build_envelope`.
  5. Map runtime exceptions to stable HTTP codes via the
     ``PreflightError`` contract used by ``app.py``.

The v2 producer registers under the same ``profile_id`` as v1 but with
an explicit ``profile_version="2.0.0"``. The legacy registry key
remains keyed by ``profile_id`` only; downstream callers that need to
disambiguate use :func:`get_profile_versioned`.
"""
from __future__ import annotations

import json
import re
from typing import Any, Iterator

from jskc_runtime import build_envelope
from jskc_runtime.api import CONTENT_SCHEMA, PROFILE_ID, PROFILE_VERSION, RENDERER_ID
from jskc_runtime.errors import (
    ContentPreflightError,
    JskcRuntimeError,
    PayloadIntegrityError,
    ThemeNotFoundError,
)
from jskc_runtime.schema_validation import validate_report_content_input
from jskc_runtime.theme_library import find_theme, load_library

from scripts.build_payload import PreflightError
from scripts.profile_registry import ProfileEntry, register_profile

DRAFT_FORMAT_MISMATCH_CODE = "DRAFT_FORMAT_MISMATCH"


# ---------------------------------------------------------------------------
def _strip_json_fence(text: str) -> str:
    """Remove markdown ``` fences and surrounding whitespace from a string."""
    if not text:
        return text
    s = text.strip()
    # ```json ... ```
    if s.startswith("```"):
        s = re.sub(r"^```[a-zA-Z]*\n?", "", s)
        if s.endswith("```"):
            s = s[: -3]
    return s.strip()


def _parse_json_draft(draft_body: Any) -> dict:
    """Accept either a dict (already-parsed) or a string (raw JSON, possibly fenced)."""
    if isinstance(draft_body, dict):
        return draft_body
    if not isinstance(draft_body, str):
        raise PreflightError(
            ["draft body must be a JSON object or a JSON string"],
            {"errors": ["draft.body type"]},
            errors_structured=[
                {
                    "code": "VALIDATION_ERROR",
                    "field": "draft.content",
                    "message": "draft.content must be a JSON object or a JSON string",
                }
            ],
        )
    cleaned = _strip_json_fence(draft_body)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise PreflightError(
            [f"failed to parse JSON draft: {exc.msg}"],
            {
                "errors": [
                    {
                        "location": "draft.content",
                        "message": str(exc),
                    }
                ]
            },
            errors_structured=[
                {
                    "code": "VALIDATION_ERROR",
                    "field": "draft.content",
                    "message": f"failed to parse JSON draft: {exc.msg}",
                }
            ],
        )


def _normalize_questionnaire(questionnaire: dict[str, Any]) -> dict[str, Any]:
    """Normalize wire-format questionnaire into jskc_runtime convention.

    Converts the wire format (``question`` field, numeric ``number``) into the
    jskc_runtime convention (``text`` field, ``q01``-style ``ref``).
    """
    if not questionnaire:
        return {"questions": []}
    questions = []
    for q in questionnaire.get("questions", []) or []:
        number = q.get("number")
        ref = q.get("ref")
        if not ref and number is not None:
            try:
                ref = f"q{int(number):02d}"
            except (TypeError, ValueError):
                ref = f"q{number}"
        normalized_q = {
            "ref": ref,
            "number": number,
            "text": q.get("text") or q.get("question") or "",
            "total": q.get("total"),
            "options": [
                {
                    "label": o.get("label"),
                    "text": o.get("text"),
                    "count": o.get("count"),
                    "pct": o.get("pct"),
                }
                for o in (q.get("options") or [])
            ],
        }
        questions.append(normalized_q)
    return {"questions": questions}


def _runtime_errors_to_preflight(exc: JskcRuntimeError) -> PreflightError:
    details = exc.details or []
    messages = []
    for d in details:
        if isinstance(d, dict):
            messages.append(d.get("message") or d.get("path") or str(d))
        else:
            messages.append(str(d))
    if not messages:
        messages = [exc.message]
    return PreflightError(
        messages,
        {"errors": details, "code": exc.code},
        errors_structured=[
            {
                "code": exc.code,
                "field": d.get("path") or d.get("location") if isinstance(d, dict) else "",
                "message": d.get("message") if isinstance(d, dict) else str(d),
            }
            for d in details
        ] or [{"code": exc.code, "message": exc.message}],
    )


# ---------------------------------------------------------------------------
def kangcai_v2_preflight(
    meta: dict,
    content: dict,
    *,
    questionnaire: dict | None = None,
    sample_size: int | None = None,
    survey_period: str | None = None,
) -> dict:
    """Lightweight pre-flight for v2 — schema check only.

    Heavy semantic checks live inside :func:`jskc_runtime.build_envelope`.
    This stub exists so that the existing ``/preflight`` endpoint still
    answers something useful for v2 profile callers.
    """
    errs = validate_report_content_input(content or {})
    if errs:
        details = [
            {
                "location": e["path"],
                "message": e["message"],
                "code": "CONTENT_PREFLIGHT_FAILED",
            }
            for e in errs
        ]
        raise PreflightError(
            [e["message"] for e in errs],
            {"errors": details},
            errors_structured=[
                {"code": "CONTENT_PREFLIGHT_FAILED", "field": e["path"], "message": e["message"]}
                for e in errs
            ],
        )
    return {"status": "passed", "errors": [], "checks": [], "warnings": []}


# ---------------------------------------------------------------------------
def generate_kangcai_v2_envelope(
    questionnaire: dict[str, Any],
    meta: dict[str, Any],
    content: dict[str, Any],
    **kwargs: Any,
) -> dict[str, Any]:
    """Generate the v2 envelope from a parsed JSON draft.

    Parameters
    ----------
    questionnaire
        Already-parsed questionnaire (the routes adapt the wire format).
    meta
        Markdown frontmatter dict — only used to seed defaults. Kangcai
        v2 expects ``content["meta"]`` to be the authoritative AI meta.
    content
        AI-supplied JSON draft (already a dict).
    kwargs
        Platform overrides: ``product``, ``region``, ``survey_period``,
        ``sample_size`` (alias for valid_count), ``service_unit`` (alias
        for service_provider), ``theme``.
    """
    # Schema validation up front.
    errs = validate_report_content_input(content or {})
    if errs:
        raise PreflightError(
            [e["message"] for e in errs],
            {
                "errors": [
                    {"location": e["path"], "message": e["message"]} for e in errs
                ]
            },
            errors_structured=[
                {
                    "code": "CONTENT_PREFLIGHT_FAILED",
                    "field": e["path"],
                    "message": e["message"],
                }
                for e in errs
            ],
        )

    overrides: dict[str, Any] = {}
    if kwargs.get("theme"):
        overrides["theme"] = kwargs["theme"]
    if kwargs.get("product"):
        overrides["product"] = kwargs["product"]
    if kwargs.get("region"):
        overrides["region"] = kwargs["region"]
    if kwargs.get("survey_period"):
        overrides["survey_period"] = kwargs["survey_period"]
    # The platform passes valid_count via sample_size for legacy reasons.
    if kwargs.get("valid_count") is not None:
        overrides["valid_count"] = kwargs["valid_count"]
    elif kwargs.get("sample_size") is not None:
        overrides["valid_count"] = kwargs["sample_size"]
    if kwargs.get("service_unit"):
        overrides["service_provider"] = kwargs["service_unit"]

    theme_name = (
        overrides.get("theme")
        or content.get("meta", {}).get("theme")
        or meta.get("theme")
    )
    if not theme_name:
        raise PreflightError(
            ["theme name is required"],
            {"errors": [{"location": "meta.theme", "message": "theme is required"}]},
            errors_structured=[
                {"code": "VALIDATION_ERROR", "field": "meta.theme", "message": "theme is required"}
            ],
        )

    # Normalise wire-format questionnaire (uses ``question`` field) into the
    # jskc_runtime convention (``text`` field, q01-style refs).
    normalized_quest = _normalize_questionnaire(questionnaire)

    try:
        envelope = build_envelope(
            questionnaire=normalized_quest,
            report_content=content,
            theme_name=theme_name,
            overrides=overrides,
        )
    except ThemeNotFoundError as exc:
        raise _runtime_errors_to_preflight(exc) from exc
    except ContentPreflightError as exc:
        raise _runtime_errors_to_preflight(exc) from exc
    except PayloadIntegrityError as exc:
        raise _runtime_errors_to_preflight(exc) from exc

    return envelope


# ---------------------------------------------------------------------------
# Markdown rejection: Kangcai v2 must NOT accept Markdown drafts. The
# legacy markdown_generator slot is filled with a generator that fails
# fast so the worker / routes show a clear error if v1 callers stay
# attached to v2.

def _markdown_rejected(*args: Any, **kwargs: Any) -> str:
    raise PreflightError(
        ["Kangcai v2 does not accept Markdown drafts; use draft_format=json"],
        {"errors": [{"code": DRAFT_FORMAT_MISMATCH_CODE}]},
        errors_structured=[
            {
                "code": DRAFT_FORMAT_MISMATCH_CODE,
                "field": "draft.format",
                "message": "Kangcai v2 requires draft_format=json",
            }
        ],
    )


def _markdown_stream_rejected(*args: Any, **kwargs: Any) -> Iterator[tuple[str, str]]:
    _markdown_rejected()
    yield ("error", "unreachable")  # pragma: no cover


# ---------------------------------------------------------------------------
# JSON draft generator: build an LLM-driven generator that emits a
# strict JSON object. For environments without OPENAI credentials the
# generator surfaces a clear error so callers can fall back to manual
# draft entry.

def _build_kangcai_json_prompt(
    questionnaire: dict,
    *,
    theme: str,
    product: str,
    region: str,
    survey_period: str,
    valid_count: int | None,
    service_provider: str,
) -> tuple[str, str]:
    """Return (system_prompt, user_prompt) tuple."""
    lib = load_library()
    theme_obj = find_theme(lib, theme)
    qrefs = [q["question_ref"] for q in theme_obj["questions"]]
    questionnaire_dump = json.dumps(
        {
            "questions": [
                {
                    "number": q.get("number"),
                    "text": q.get("text") or q.get("question"),
                    "total": q.get("total"),
                    "options": [
                        {"label": o.get("label"), "text": o.get("text"), "count": o.get("count"), "pct": o.get("pct")}
                        for o in q.get("options", [])
                    ],
                }
                for q in questionnaire.get("questions", [])
            ]
        },
        ensure_ascii=False,
    )

    system = (
        "你是江苏康彩患者问卷分析报告的内容草稿生成器。你的输出必须是合法 JSON，"
        "并严格符合 report-content-input.schema.json 的约束。\n\n"
        "**严格禁止输出**：\n"
        "- 维度、题号、题干、选项文本、选项人数、百分比结构（这些由主题库与问卷决定，不允许 AI 生成）。\n"
        "- Markdown 围栏、解释性文字、YAML frontmatter。\n"
        "- 题目顺序不得修改。\n\n"
        f"**主题**：{theme}\n"
        f"**期望的 question_analysis 键**（严格集合）：{qrefs}\n\n"
        "**字段长度**：overview 120-220；background 恰好两段，每段 120-240；objectives 3-5 条，每条 30-100；\n"
        "intro 50-120；category_labels 数量等于该题选项数，每项 2-12 字且不重复；\n"
        "insights 3-4 段，每段 60-160，至少两段含真实数据或概括量化词（近七成等）。\n"
        "summary 必须为 {overall, strengths, gaps, recommendations, outlook} 五段结构化对象。\n\n"
        "只输出 JSON，不要任何说明文字。"
    )

    user = json.dumps(
        {
            "meta": {
                "theme": theme,
                "product": product,
                "region": region,
                "survey_period": survey_period,
                "valid_count": valid_count,
                "service_provider": service_provider,
            },
            "questionnaire": json.loads(questionnaire_dump),
            "instructions": "请按主题库 question_ref 顺序生成 question_analysis。",
        },
        ensure_ascii=False,
    )
    return system, user


def kangcai_v2_stream_draft(
    questionnaire: dict,
    *,
    product: str,
    region: str,
    survey_period: str,
    sample_size: int | None = None,
    service_unit: str | None = None,
    theme: str | None = None,
    **_ignored: object,
) -> Iterator[tuple[str, Any]]:
    """Stream a JSON draft from the LLM.

    Yields ``("delta", str)`` for each raw chunk, then exactly one
    ``("completed", dict)`` with the parsed + schema-validated JSON.

    If the LLM is unavailable, the iterator raises ``ValueError`` so the
    HTTP layer can surface ``CONTENT_GENERATION_FAILED``.
    """
    import os

    api_key = os.environ.get("OPENAI_API_KEY", "")
    base_url = os.environ.get("OPENAI_BASE_URL", "https://api.deepseek.com")
    model = os.environ.get("OPENAI_MODEL", "deepseek-v4-pro")

    if not theme:
        raise ValueError("theme is required for Kangcai v2 draft generation")

    system_prompt, user_prompt = _build_kangcai_json_prompt(
        questionnaire,
        theme=theme,
        product=product or "",
        region=region or "",
        survey_period=survey_period or "",
        valid_count=sample_size,
        service_provider=service_unit or "江苏康彩生物科技有限公司",
    )

    try:
        from openai import OpenAI
    except ImportError as exc:
        raise ValueError("openai Python 包未安装：pip install openai") from exc

    client = OpenAI(api_key=api_key, base_url=base_url)

    try:
        stream = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.2,
            max_tokens=16000,
            stream=True,
        )
    except Exception as exc:
        raise ValueError(f"OpenAI API 调用失败: {exc}") from exc

    raw_chunks: list[str] = []
    for event in stream:
        try:
            choices = getattr(event, "choices", None) or []
            if not choices:
                continue
            delta = getattr(choices[0], "delta", None)
            text = getattr(delta, "content", None) if delta is not None else None
            if text:
                raw_chunks.append(text)
                yield ("delta", text)
        except Exception:
            continue

    raw = "".join(raw_chunks).strip()
    if not raw:
        raise ValueError("OpenAI 流式响应为空，无可用 JSON 草稿")

    parsed = _parse_json_draft(raw)
    # Strict schema validation — fail loudly, never silently fill defaults.
    errs = validate_report_content_input(parsed)
    if errs:
        raise ValueError(
            f"AI returned JSON failed schema validation: {len(errs)} error(s); "
            f"first: {errs[0]['path']}: {errs[0]['message']}"
        )
    yield ("completed", parsed)


def kangcai_v2_generate_draft(
    questionnaire: dict,
    *,
    product: str,
    region: str,
    survey_period: str,
    sample_size: int | None = None,
    service_unit: str | None = None,
    theme: str | None = None,
    **_ignored: object,
) -> dict:
    final: dict | None = None
    for kind, payload in kangcai_v2_stream_draft(
        questionnaire,
        product=product,
        region=region,
        survey_period=survey_period,
        sample_size=sample_size,
        service_unit=service_unit,
        theme=theme,
    ):
        if kind == "completed":
            final = payload  # type: ignore[assignment]
    if final is None:
        raise ValueError("kangcai_v2_stream_draft did not emit completed")
    return final


# ---------------------------------------------------------------------------
# Register the v2 profile. Note: this re-registers under the same
# profile_id as v1; legacy callers that don't pass a version still resolve
# here. The versioned index keeps v1 and v2 distinguishable. v1 producer
# still loads (apps/content-service/profiles/kangcai/producer.py) and we
# do not remove it — Phase 10 will.

register_profile(
    ProfileEntry(
        profile_id=PROFILE_ID,
        display_name="江苏康彩患者问卷报告 v2",
        producer=generate_kangcai_v2_envelope,
        content_schema=CONTENT_SCHEMA,
        preflight=kangcai_v2_preflight,
        markdown_generator=_markdown_rejected,
        markdown_stream_generator=_markdown_stream_rejected,
        draft_format="json",
        draft_generator=kangcai_v2_generate_draft,
        draft_stream_generator=kangcai_v2_stream_draft,
        profile_version=PROFILE_VERSION,
    ),
    set_default=False,
)
