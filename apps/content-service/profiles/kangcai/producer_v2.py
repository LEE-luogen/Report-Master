"""Kangcai v2 producer — thin adapter over jskc_runtime.

This module validates AI JSON drafts against the runtime-owned schema,
injects platform-owned metadata, and builds the runtime envelope. The JSON
LLM path uses structured output when available, falls back to JSON Mode,
and performs bounded schema-repair retries without relaxing validation.
"""
from __future__ import annotations

import json
import re
from copy import deepcopy
from typing import Any, Iterator

from jskc_runtime import build_envelope
from jskc_runtime.api import CONTENT_SCHEMA, PROFILE_ID, PROFILE_VERSION
from jskc_runtime.errors import (
    ContentPreflightError,
    JskcRuntimeError,
    PayloadIntegrityError,
    ThemeNotFoundError,
)
from jskc_runtime.quality_policy import QUALITY_RANGES
from jskc_runtime.schema_validation import (
    load_report_content_input_schema,
    validate_report_content_input,
)
from jskc_runtime.theme_library import find_theme, load_library

from scripts.build_payload import PreflightError
from scripts.profile_registry import ProfileEntry, register_profile

DRAFT_FORMAT_MISMATCH_CODE = "DRAFT_FORMAT_MISMATCH"
_JSON_SCHEMA_RESPONSE_FORMAT = "json_schema"
_JSON_OBJECT_RESPONSE_FORMAT = "json_object"
_MAX_SCHEMA_REPAIR_ATTEMPTS = 2

# Error codes emitted from the streaming draft generator.
AUTHORITATIVE_META_INVALID = "AUTHORITATIVE_META_INVALID"
AI_OUTPUT_SCHEMA_INVALID = "AI_OUTPUT_SCHEMA_INVALID"
AI_OUTPUT_REPAIR_EXHAUSTED = "AI_OUTPUT_REPAIR_EXHAUSTED"
AI_PROVIDER_FAILED = "AI_PROVIDER_FAILED"


class DraftGenerationError(ValueError):
    """Structured exception for draft generation failures."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)

JSON_OUTPUT_SKELETON = {
    "meta": {
        "theme": "string",
        "product": "string",
        "region": "string",
        "survey_period": "string",
        "valid_count": 1,
        "service_provider": "string",
    },
    "overview": "string",
    "background": ["string", "string"],
    "objectives": ["string", "string", "string"],
    "question_analysis": {
        "q01": {
            "intro": "string",
            "category_labels": ["string"],
            "insights": ["string", "string", "string"],
        }
    },
    "summary": {
        "overall": "string",
        "strengths": [{"title": "string", "body": "string"}],
        "gaps": [{"title": "string", "body": "string"}],
        "recommendations": [{"title": "string", "actions": ["string"]}],
        "outlook": [{"title": "string", "body": "string"}],
    },
}


# ---------------------------------------------------------------------------
def _strip_json_fence(text: str) -> str:
    """Remove markdown ``` fences and surrounding whitespace from a string."""
    if not text:
        return text
    s = text.strip()
    if s.startswith("```"):
        s = re.sub(r"^```[a-zA-Z]*\n?", "", s)
        if s.endswith("```"):
            s = s[: -3]
    return s.strip()


def _parse_json_draft(draft_body: Any) -> dict:
    """Accept either a dict or a raw JSON string, possibly fenced."""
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
        parsed = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise PreflightError(
            [f"failed to parse JSON draft: {exc.msg}"],
            {"errors": [{"location": "draft.content", "message": str(exc)}]},
            errors_structured=[
                {
                    "code": "VALIDATION_ERROR",
                    "field": "draft.content",
                    "message": f"failed to parse JSON draft: {exc.msg}",
                }
            ],
        )
    if not isinstance(parsed, dict):
        raise PreflightError(
            ["draft.content must be a JSON object"],
            {"errors": [{"location": "draft.content", "message": "draft.content must be a JSON object"}]},
            errors_structured=[
                {"code": "VALIDATION_ERROR", "field": "draft.content", "message": "draft.content must be a JSON object"}
            ],
        )
    return parsed


def _normalize_questionnaire(questionnaire: dict[str, Any]) -> dict[str, Any]:
    """Normalize wire-format questionnaire into jskc_runtime convention."""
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
        questions.append(
            {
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
        )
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


def _schema_errors_to_preflight(errs: list[dict]) -> PreflightError:
    details = [{"location": e["path"], "message": e["message"]} for e in errs]
    return PreflightError(
        [f"{e['path']}: {e['message']}" for e in errs],
        {"errors": details},
        errors_structured=[
            {"code": "CONTENT_PREFLIGHT_FAILED", "field": e["path"], "message": e["message"]}
            for e in errs
        ],
    )


def _authoritative_meta(
    *,
    theme: str | None,
    product: str | None,
    region: str | None,
    survey_period: str | None,
    valid_count: int | None,
    sample_size: int | None,
    service_unit: str | None,
) -> dict[str, Any]:
    return {
        "theme": theme or "",
        "product": product or "",
        "region": region or "",
        "survey_period": survey_period or "",
        "valid_count": valid_count if valid_count is not None else sample_size,
        "service_provider": service_unit or "江苏康彩生物科技有限公司",
    }


def _inject_authoritative_meta(content: dict[str, Any], authoritative_meta: dict[str, Any]) -> dict[str, Any]:
    injected = deepcopy(content)
    injected["meta"] = dict(authoritative_meta)
    return injected


# ---------------------------------------------------------------------------
def kangcai_v2_preflight(
    meta: dict,
    content: dict,
    *,
    questionnaire: dict | None = None,
    sample_size: int | None = None,
    survey_period: str | None = None,
) -> dict:
    """Lightweight pre-flight for v2 — schema check only."""
    errs = validate_report_content_input(content or {})
    if errs:
        raise _schema_errors_to_preflight(errs)
    return {"status": "passed", "errors": [], "checks": [], "warnings": []}


# ---------------------------------------------------------------------------
def generate_kangcai_v2_envelope(
    questionnaire: dict[str, Any],
    meta: dict[str, Any],
    content: dict[str, Any],
    **kwargs: Any,
) -> dict[str, Any]:
    """Generate the v2 envelope from a parsed JSON draft."""
    overrides: dict[str, Any] = {}
    if kwargs.get("theme"):
        overrides["theme"] = kwargs["theme"]
    if kwargs.get("product"):
        overrides["product"] = kwargs["product"]
    if kwargs.get("region"):
        overrides["region"] = kwargs["region"]
    if kwargs.get("survey_period"):
        overrides["survey_period"] = kwargs["survey_period"]
    if kwargs.get("valid_count") is not None:
        overrides["valid_count"] = kwargs["valid_count"]
    elif kwargs.get("sample_size") is not None:
        overrides["valid_count"] = kwargs["sample_size"]
    if kwargs.get("service_unit"):
        overrides["service_provider"] = kwargs["service_unit"]

    theme_name = overrides.get("theme") or meta.get("theme")
    if not theme_name:
        raise PreflightError(
            ["theme name is required"],
            {"errors": [{"location": "meta.theme", "message": "theme is required"}]},
            errors_structured=[
                {"code": "VALIDATION_ERROR", "field": "meta.theme", "message": "theme is required"}
            ],
        )

    authoritative_meta = _authoritative_meta(
        theme=theme_name,
        product=overrides.get("product") or meta.get("product"),
        region=overrides.get("region") or meta.get("region"),
        survey_period=overrides.get("survey_period") or meta.get("survey_period"),
        valid_count=overrides.get("valid_count"),
        sample_size=kwargs.get("sample_size"),
        service_unit=overrides.get("service_provider") or meta.get("service_provider"),
    )
    content = _inject_authoritative_meta(content or {}, authoritative_meta)

    errs = validate_report_content_input(content)
    if errs:
        raise _schema_errors_to_preflight(errs)

    normalized_quest = _normalize_questionnaire(questionnaire)
    try:
        return build_envelope(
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


# ---------------------------------------------------------------------------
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
def _questionnaire_prompt_data(questionnaire: dict) -> dict[str, Any]:
    return {
        "questions": [
            {
                "number": q.get("number"),
                "text": q.get("text") or q.get("question"),
                "total": q.get("total"),
                "options": [
                    {
                        "label": o.get("label"),
                        "text": o.get("text"),
                        "count": o.get("count"),
                        "pct": o.get("pct"),
                    }
                    for o in q.get("options", [])
                ],
            }
            for q in questionnaire.get("questions", [])
        ]
    }


def _theme_question_packages(theme: str, questionnaire: dict) -> dict[str, Any]:
    """Return input split by question_ref so the model sees authoritative mapping.

    Each package contains only the semantic context for that question_ref:
    source question number, text, and option texts. Counts/percentages are
    included for context but must NOT be echoed in AI output.
    """
    lib = load_library()
    theme_obj = find_theme(lib, theme)
    q_by_num = {q.get("number"): q for q in questionnaire.get("questions", [])}
    packages: dict[str, Any] = {}
    for tq in theme_obj.get("questions", []) or []:
        qref = tq["question_ref"]
        src_num = tq.get("source_question_number")
        q = q_by_num.get(src_num, {}) if isinstance(src_num, int) else {}
        packages[qref] = {
            "source_question_number": src_num,
            "analysis_title": tq.get("analysis_title"),
            "question_text": q.get("text") or q.get("question") or tq.get("question_text"),
            "option_texts": [o.get("text", "") for o in q.get("options", []) or []],
            "option_counts": [o.get("count") for o in q.get("options", []) or []],
            "option_pcts": [o.get("pct") for o in q.get("options", []) or []],
        }
    return packages


def _format_range(r: tuple) -> str:
    """Format a (lo, hi) range: 'lo' when equal, else 'lo–hi'."""
    lo, hi = r
    return str(lo) if lo == hi else f"{lo}–{hi}"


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
    """Return (system_prompt, user_prompt) tuple.

    Quality ranges derive from the canonical QUALITY_RANGES (SSOT).
    They are *advisory* — content below or above the suggested range
    will trigger a review warning but will NOT block report generation.
    """
    lib = load_library()
    theme_obj = find_theme(lib, theme)
    qrefs = [q["question_ref"] for q in theme_obj["questions"]]
    category_requirements = {
        q["question_ref"]: {
            "source_question_number": q.get("source_question_number"),
            "category_count": len(q.get("options", []) or []),
        }
        for q in theme_obj["questions"]
    }
    skeleton = json.dumps(JSON_OUTPUT_SKELETON, ensure_ascii=False, indent=2)

    # Derive advisory ranges from canonical quality policy (SSOT)
    ov_r = _format_range(QUALITY_RANGES["overview"])
    bg_r = _format_range(QUALITY_RANGES["background_para"])
    obj_r = _format_range(QUALITY_RANGES["objective"])
    obj_c = _format_range(QUALITY_RANGES["objectives_count"])
    intro_r = _format_range(QUALITY_RANGES["question_intro"])
    cat_r = _format_range(QUALITY_RANGES["category_label"])
    ins_r = _format_range(QUALITY_RANGES["insight"])
    ins_c = _format_range(QUALITY_RANGES["insights_count"])
    str_c = _format_range(QUALITY_RANGES["strengths_count"])
    gap_c = _format_range(QUALITY_RANGES["gaps_count"])
    rec_c = _format_range(QUALITY_RANGES["recommendations_count"])
    out_c = _format_range(QUALITY_RANGES["outlook_count"])

    quality_section = (
        "内容质量建议范围（不达标不会阻止报告生成，但会触发人工复核标记）：\n"
        f"- overview: {ov_r} 字\n"
        f"- background: 每段 {bg_r} 字\n"
        f"- objectives: {obj_c} 条，每条 {obj_r} 字\n"
        f"- intro（每道题）: {intro_r} 字\n"
        f"- category_labels（每项）: {cat_r} 字且不重复\n"
        f"- insights（每道题 {ins_c} 段）: 每段 {ins_r} 字\n"
        "- insights 建议至少 2 段含概括量化词（近七成等），禁止出现具体百分比、人数或题号\n"
        f"- summary.strengths: {str_c} 条\n"
        f"- summary.gaps: {gap_c} 条\n"
        f"- summary.recommendations: {rec_c} 组（每组 title + 1-3 条 actions）\n"
        f"- summary.outlook: {out_c} 条"
    )

    system = (
        "你是江苏康彩患者问卷分析报告的内容草稿生成器。你的输出必须是合法 JSON，"
        "并严格符合运行时 report-content-input.schema.json 的约束。\n\n"
        "必须输出且只能输出以下六个顶层字段：meta、overview、background、objectives、question_analysis、summary。\n"
        "严格禁止顶层 intro，严格禁止任何 Schema 未定义的顶层字段。\n\n"
        "JSON 结构骨架如下。不得复制示例文案，只允许复制结构：\n"
        f"{skeleton}\n\n"
        "字段类型要求：\n"
        "- meta 是对象；服务端会覆盖 theme/product/region/survey_period/valid_count/service_provider，仍须按结构输出。\n"
        "- background/objectives/insights 都是字符串数组。\n"
        "- 每道题必须包含 intro/category_labels/insights。\n"
        "- strengths/gaps/recommendations/outlook 都是对象数组，不是字符串。\n"
        "- strengths/gaps/outlook 数组元素必须是 {title, body}。\n"
        "- recommendations 数组元素必须是 {title, actions}，actions 是字符串数组。\n"
        "- question_analysis 键必须与主题库 question_ref 精确一致，不得增加、删除、改名或重排。\n\n"
        "【事实边界】这是最高优先级规则：\n"
        "- 主题库已权威绑定每道 question_ref 到原问卷题号、题干、选项、人数和百分比。\n"
        "- 服务端会自动生成每道题的权威事实段（选项人数、百分比、主要分布、高低项），并直接写入最终报告。\n"
        "- 你的 intro 和 insights 只能提供定性解释、管理判断和行动建议。\n"
        "- 严格禁止 intro/insights 中出现具体百分比（如 32%）、具体人数（如 120人）、题号（如第3题）、选项文本原样引用。\n"
        "- 可以使用概括性量化词，例如'近七成''超过六成''明显多数''相对较少'。\n"
        "- 违反本规则的段落会被自动丢弃，并标记人工复核。\n\n"
        "严格禁止 Markdown 围栏、解释性文字、YAML frontmatter。\n\n"
        f"主题：{theme}\n"
        f"期望的 question_analysis 键（严格集合）：{qrefs}\n"
        f"每题 category_labels 数量要求：{category_requirements}\n\n"
        f"{quality_section}\n\n"
        "【写完后自行检查】尽量让 intro 和 insights 达到建议字数。"
        "如果某段内容较短，尝试补充分析细节使其更充实，但不要求精确达到字数。\n"
        "只输出 JSON，不要任何说明文字。"
    )

    user = json.dumps(
        {
            "server_controlled_meta": {
                "theme": theme,
                "product": product,
                "region": region,
                "survey_period": survey_period,
                "valid_count": valid_count,
                "service_provider": service_provider,
            },
            "questionnaire": _questionnaire_prompt_data(questionnaire),
            "question_packages": _theme_question_packages(theme, questionnaire),
            "instructions": (
                "请按主题库 question_ref 顺序生成 question_analysis；"
                "每个 question_ref 对应一个输入包（question_packages）。"
                "不得复制骨架示例文案。intro/insights 只写定性解释、判断和建议，不写具体数字。"
            ),
        },
        ensure_ascii=False,
    )
    return system, user


def _build_repair_prompt(
    *,
    invalid_json: str,
    errors: list[dict],
    original_system_prompt: str,
    original_user_prompt: str,
) -> tuple[str, str]:
    skeleton = json.dumps(JSON_OUTPUT_SKELETON, ensure_ascii=False, indent=2)

    # Classify errors using canonical validator field (not natural-language parsing).
    # minLength errors get targeted expansion guidance; all other errors pass through as-is.
    length_errors: list[str] = []
    other_errors: list[str] = []
    for e in errors:
        path = str(e.get("path") or e.get("location", ""))
        msg = str(e.get("message", ""))
        validator = str(e.get("validator", ""))
        if validator == "minLength":
            min_len = e.get("validator_value")
            if min_len is not None and isinstance(min_len, (int, float)) and int(min_len) > 0:
                length_errors.append(
                    f"- {path}: 当前内容未达到最小 {int(min_len)} 字要求。"
                    f"请根据问卷数据补充分析细节使其达标（≥{int(min_len)} 字）。"
                )
            else:
                # validator_value missing or zero — fall back to original message
                length_errors.append(f"- {path}: {msg}")
        else:
            other_errors.append(f"- {path}: {msg}")

    length_section = ""
    if length_errors:
        length_section = (
            "\n\n以下字段内容未达到 schema 最小长度，必须扩充（补充分析细节或数据解读，"
            "不得填充无意义文字，不得删减原有内容）：\n"
            + "\n".join(length_errors)
        )

    # Build error list: each error appears exactly once.
    # Length errors are already in length_section; error section lists remaining errors.
    error_section = "完整错误列表：\n" + ("\n".join(other_errors) if other_errors else "（无其他错误）")

    system = (
        "你是 JSON Schema 修复器。只修复给定 JSON，使其严格符合运行时 report-content-input.schema.json。\n"
        "不得放宽 Schema，不得删除必填字段，不得把错误字符串机械包装成数组；必须根据问卷上下文补足合规正文。\n"
        "修复后只能输出 JSON 对象，不能输出 Markdown 或说明。\n"
        "每次调用必须返回完整 Schema JSON，不能只返回补丁或局部字段；禁止顶层 insights、顶层 intro。\n"
        "必须保持以下准确类型：background/objectives/insights 是字符串数组；summary.strengths/gaps/recommendations/outlook 是对象数组。\n"
        "如果原始 JSON 把 background 写成单个字符串，必须拆分为数组；如果 summary 四类字段是字符串，必须改写成对象数组并补足 title/body 或 title/actions。\n\n"
        "正确 JSON 骨架如下（只复制结构，不复制示例文案）：\n"
        f"{skeleton}\n\n"
        "再次强调：顶层只能有 meta/overview/background/objectives/question_analysis/summary；禁止顶层 intro；"
        "每道题必须有 intro/category_labels/insights；summary 四类列表必须是对象数组。"
        f"{length_section}\n\n"
        f"{error_section}"
    )
    user = json.dumps(
        {
            "invalid_json": invalid_json,
            "original_questionnaire_context": json.loads(original_user_prompt),
            "original_generation_rules": original_system_prompt,
        },
        ensure_ascii=False,
    )
    return system, user


def _response_format_json_schema() -> dict[str, Any]:
    return {
        "type": _JSON_SCHEMA_RESPONSE_FORMAT,
        "json_schema": {
            "name": "kangcai_report_content_input",
            "strict": True,
            "schema": load_report_content_input_schema(),
        },
    }


def _response_format_json_object() -> dict[str, str]:
    return {"type": _JSON_OBJECT_RESPONSE_FORMAT}


def _is_response_format_unsupported(exc: Exception) -> bool:
    msg = str(exc).lower()
    return "response_format" in msg or "json_schema" in msg or "json mode" in msg or "unsupported" in msg


def _create_chat_completion(
    client: Any,
    **kwargs: Any,
) -> dict[str, Any]:
    """Call the LLM and return the response plus the actual response_format used."""
    if kwargs.get("stream"):
        resp = client.chat.completions.create(
            **kwargs,
            response_format=_response_format_json_object(),
        )
        setattr(resp, "__kangcai_response_format__", _JSON_OBJECT_RESPONSE_FORMAT)
        return resp
    try:
        resp = client.chat.completions.create(
            **kwargs,
            response_format=_response_format_json_schema(),
        )
        setattr(resp, "__kangcai_response_format__", _JSON_SCHEMA_RESPONSE_FORMAT)
        return resp
    except Exception as exc:
        if not _is_response_format_unsupported(exc):
            raise
        resp = client.chat.completions.create(
            **kwargs,
            response_format=_response_format_json_object(),
        )
        setattr(resp, "__kangcai_response_format__", _JSON_OBJECT_RESPONSE_FORMAT)
        return resp


def _extract_message_content(resp: Any) -> str:
    choices = getattr(resp, "choices", None) or []
    if not choices:
        return ""
    message = getattr(choices[0], "message", None)
    content = getattr(message, "content", "") if message is not None else ""
    return content or ""


def _validate_completed_draft(
    parsed: dict[str, Any],
    *,
    questionnaire: dict[str, Any],
    authoritative_meta: dict[str, Any],
) -> dict[str, Any]:
    content = _inject_authoritative_meta(parsed, authoritative_meta)
    errs = validate_report_content_input(content)
    if errs:
        raise ValueError(_format_schema_failure(errs))
    generate_kangcai_v2_envelope(
        questionnaire,
        {},
        content,
        theme=authoritative_meta["theme"],
        product=authoritative_meta["product"],
        region=authoritative_meta["region"],
        survey_period=authoritative_meta["survey_period"],
        sample_size=authoritative_meta["valid_count"],
        service_unit=authoritative_meta["service_provider"],
    )
    return content


def _format_schema_failure(errs: list[dict]) -> str:
    all_errors = "; ".join(f"{e['path']}: {e['message']}" for e in errs)
    return (
        f"AI returned JSON failed schema validation: {len(errs)} error(s); "
        f"first: {errs[0]['path']}: {errs[0]['message']}; all: {all_errors}"
    )


def _collect_validation_errors(parsed: dict[str, Any], authoritative_meta: dict[str, Any]) -> list[dict]:
    return validate_report_content_input(_inject_authoritative_meta(parsed, authoritative_meta))


def _repair_json_draft(
    client: Any,
    *,
    model: str,
    invalid_json: str,
    errors: list[dict],
    original_system_prompt: str,
    original_user_prompt: str,
) -> str:
    system_prompt, user_prompt = _build_repair_prompt(
        invalid_json=invalid_json,
        errors=errors,
        original_system_prompt=original_system_prompt,
        original_user_prompt=original_user_prompt,
    )
    resp = _create_chat_completion(
        client,
        model=model,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0,
        max_tokens=16000,
        stream=False,
    )
    return _extract_message_content(resp)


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

    Raw model chunks are emitted as ``unvalidated_delta`` diagnostics only.
    A formal ``completed`` event is emitted only after parse, schema
    validation, runtime preflight and envelope build all pass.
    """
    import os

    api_key = os.environ.get("OPENAI_API_KEY", "")
    base_url = os.environ.get("OPENAI_BASE_URL", "https://api.deepseek.com")
    model = os.environ.get("OPENAI_MODEL", "deepseek-v4-pro")

    if not theme:
        raise DraftGenerationError(AI_OUTPUT_SCHEMA_INVALID, "theme is required for Kangcai v2 draft generation")

    # ── 权威字段校验：缺失时直接失败，不得调用 AI ──
    _meta_missing: list[str] = []
    if not product or not str(product).strip():
        _meta_missing.append("product")
    if not region or not str(region).strip():
        _meta_missing.append("region")
    if not survey_period or not str(survey_period).strip():
        _meta_missing.append("survey_period")
    if sample_size is None or (isinstance(sample_size, int) and sample_size < 1):
        _meta_missing.append("valid_count")
    if _meta_missing:
        raise DraftGenerationError(
            AUTHORITATIVE_META_INVALID,
            f"缺失或无效字段: {', '.join(_meta_missing)}",
        )

    authoritative_meta = _authoritative_meta(
        theme=theme,
        product=product or "",
        region=region or "",
        survey_period=survey_period or "",
        valid_count=None,
        sample_size=sample_size,
        service_unit=service_unit,
    )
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
        raise DraftGenerationError(AI_PROVIDER_FAILED, "openai Python 包未安装：pip install openai") from exc

    client = OpenAI(api_key=api_key, base_url=base_url)

    try:
        resp = _create_chat_completion(
            client,
            model=model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.2,
            max_tokens=16000,
            stream=False,
        )
    except Exception as exc:
        raise DraftGenerationError(AI_PROVIDER_FAILED, f"OpenAI API 调用失败: {exc}") from exc

    raw = _extract_message_content(resp).strip()
    if not raw:
        raise DraftGenerationError(AI_PROVIDER_FAILED, "OpenAI 响应为空，无可用 JSON 草稿")
    response_format_used = getattr(resp, "__kangcai_response_format__", _JSON_SCHEMA_RESPONSE_FORMAT)
    yield ("unvalidated_delta", raw)

    last_raw = raw
    for attempt in range(_MAX_SCHEMA_REPAIR_ATTEMPTS + 1):
        audit_result = "invalid"
        try:
            parsed = _parse_json_draft(last_raw)
        except PreflightError as exc:
            errors = [
                {"path": e.get("location", "draft.content"), "message": e.get("message", str(e))}
                for e in exc.result.get("errors", [])
                if isinstance(e, dict)
            ] or [{"path": "draft.content", "message": str(exc)}]
        else:
            errors = _collect_validation_errors(parsed, authoritative_meta)
            if not errors:
                yield ("diagnostic", {
                    "type": "schema_validation_result",
                    "attempt": attempt,
                    "error_count": 0,
                    "errors": [],
                    "model": model,
                    "response_format": response_format_used,
                    "result": "valid",
                })
                completed = _validate_completed_draft(
                    parsed,
                    questionnaire=questionnaire,
                    authoritative_meta=authoritative_meta,
                )
                yield ("completed", completed)
                return

        # 每次输出校验后发送统一诊断事件，保证原文和错误同编号对应
        yield ("diagnostic", {
            "type": "schema_validation_result",
            "attempt": attempt,
            "error_count": len(errors),
            "errors": errors,
            "model": model,
            "response_format": response_format_used,
            "result": audit_result,
        })

        # ── 错误分类：server_controlled 字段直接失败，不进入 AI 修复 ──
        _SERVER_CONTROLLED_PREFIXES = (
            "meta/valid_count",
            "meta/region",
            "meta/product",
            "meta/survey_period",
            "meta/service_provider",
        )
        server_errors = [
            e for e in errors
            if any(e.get("path", "").startswith(p) for p in _SERVER_CONTROLLED_PREFIXES)
        ]
        if server_errors:
            raise DraftGenerationError(
                AUTHORITATIVE_META_INVALID,
                "服务端权威字段校验失败: "
                + "; ".join(f"{e['path']}: {e['message']}" for e in server_errors),
            )

        if attempt >= _MAX_SCHEMA_REPAIR_ATTEMPTS:
            raise DraftGenerationError(
                AI_OUTPUT_REPAIR_EXHAUSTED,
                _format_schema_failure(errors),
            )

        last_raw = _repair_json_draft(
            client,
            model=model,
            invalid_json=last_raw,
            errors=errors,
            original_system_prompt=system_prompt,
            original_user_prompt=user_prompt,
        ).strip()
        yield ("unvalidated_delta", last_raw)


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
        raise DraftGenerationError(AI_OUTPUT_SCHEMA_INVALID, "kangcai_v2_stream_draft did not emit completed")
    return final


# ---------------------------------------------------------------------------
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
    set_default=True,
)
