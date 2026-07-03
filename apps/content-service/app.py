"""Content-service FastAPI 入口。

提供三类对外接口：
  - GET  /health           健康检查
  - POST /preflight        仅执行内容 preflight（不构建 v1 JSON）
  - POST /generate         接收 questionnaire + meta + report_content_md
                           输出 structured_content.v1.json

设计原则（对齐 docs/报告大师文档.md 与 docs/dev-plan.md）：
  * 入参用 Pydantic v2 model 校验；出参严格按 content-v1 schema
  * 错误统一为 {"error": {"code", "message", "details"}, "request_id"}
  * 错误码使用稳定常量（CONTENT_PREFLIGHT_FAILED / VALIDATION_ERROR / ...）
  * 不向调用方泄露本地绝对路径或 traceback
  * /preflight 与 /generate 都不会调用 render_from_template、final_validate_docx
"""
from __future__ import annotations

import logging
import sys
import time
import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
# 兼容 scripts/*.py 里 `from expression_data import ...` 这类同级裸导入
SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from scripts.build_payload import (  # noqa: E402
    PreflightError,
    load_dimension_library,
    parse_markdown_content,
    preflight_report_content,
)
from scripts.build_structured_content import build_structured_content  # noqa: E402
from scripts.build_structured_content import generate_structured_content_from_questionnaire  # noqa: E402
from scripts.generate_markdown import generate_report_content_markdown  # noqa: E402
from scripts.generate_markdown import stream_report_content_markdown  # noqa: E402
from scripts.parse_questionnaire import parse_sheet  # noqa: E402
from scripts.repair_policy import DeferredItem, RepairResult, apply_p0  # noqa: E402
from scripts.pad_policy import apply_p1  # noqa: E402
from scripts.fallback_policy import apply_p3  # noqa: E402
from scripts.fallback_policy import DeferredItem as P3DeferredItem  # noqa: E402
from scripts.rewrite_policy import apply_p2, P2Budget  # noqa: E402
from scripts.llm_client import (  # noqa: E402
    LLMClient,
    LLMUnavailableError,
    OpenAIChatAdapter,
)
from scripts.error_codes import RepairFailureCode  # noqa: E402
from scripts.error_codes import ErrorCode as ErrorCodeClass, ErrorSeverity, get_error_severity  # noqa: E402
from scripts.profile_registry import get_producer, get_preflight, get_profile, list_profiles  # noqa: E402
import profiles.fix_jlk.producer  # noqa: E402 — triggers v1 profile registration
import profiles.fix_jlk.producer_v2  # noqa: E402 — register v2 (set_default=False; v1 keeps default)
import profiles.kangcai.producer_v2  # noqa: E402 — register kangcai v2 (default)
from profiles.kangcai.producer_v2 import DraftGenerationError  # noqa: E402


logger = logging.getLogger("content_service")


# ──────────────────────────── Pydantic 请求模型 ────────────────────────────

class QuestionnaireOption(BaseModel):
    label: str
    text: str
    count: str | int
    pct: str


class QuestionnaireItem(BaseModel):
    number: int = Field(..., ge=1)
    question: str
    total: str | int | None = None
    options: list[QuestionnaireOption]


class QuestionnairePayload(BaseModel):
    question_count: int | None = None
    questions: list[QuestionnaireItem]


class GenerateRequest(BaseModel):
    """content-service /generate 入参契约。

    Phase 4 update: ``draft`` is the new discriminated draft body.
    Legacy ``report_content_md`` continues to work for Markdown profiles
    (Fix-JLK). Kangcai v2 must use ``draft={"format":"json","content":...}``;
    sending Markdown to a JSON profile returns DRAFT_FORMAT_MISMATCH.
    """

    questionnaire: QuestionnairePayload
    report_content_md: str | None = Field(default=None, min_length=1)
    draft: dict[str, Any] | None = None
    profile_id: str | None = None
    profile_version: str | None = None
    product: str | None = None
    region: str | None = None
    survey_period: str | None = None
    sample_size: int | None = Field(default=None, ge=1)
    valid_count: int | None = Field(default=None, ge=0)
    service_unit: str | None = None
    theme: str | None = None


class GenerateDraftRequest(BaseModel):
    """Phase 4: profile-agnostic draft generator request."""

    questionnaire: QuestionnairePayload
    profile_id: str
    profile_version: str | None = None
    product: str | None = None
    region: str | None = None
    survey_period: str | None = None
    sample_size: int | None = Field(default=None, ge=1)
    service_unit: str | None = None
    theme: str | None = None
    key_issue_question_refs: list[str] | None = None


class PreflightRequest(BaseModel):
    questionnaire: QuestionnairePayload
    report_content_md: str = Field(..., min_length=1)
    profile_id: str | None = None
    sample_size: int | None = Field(default=None, ge=1)
    survey_period: str | None = None


class GenerateFromQuestionnaireRequest(BaseModel):
    """直接从问卷数据生成结构化内容（程序化模式）。"""

    questionnaire: QuestionnairePayload
    product: str
    region: str
    survey_period: str
    sample_size: int | None = Field(default=None, ge=1)
    service_unit: str | None = None
    theme: str | None = None
    key_issue_question_refs: list[str] | None = None


class ParseQuestionnaireRequest(BaseModel):
    """解析 .xlsx 问卷选项统计文件。

    入参直接接受 base64 字符串，返回标准化的题目列表，
    供 Web 前端在「新建报告」时展示。
    """

    questionnaire_xlsx_base64: str = Field(..., min_length=1)


class GenerateMarkdownRequest(BaseModel):
    """使用 AI 生成 report_content.md。

    接收问卷数据和元数据，调用 OpenAI 生成符合 SKILL.md 契约的 markdown。
    profile_id 用于路由到 profile 专属的 markdown 生成器。
    """

    questionnaire: QuestionnairePayload
    product: str
    region: str
    survey_period: str
    sample_size: int | None = Field(default=None, ge=1)
    service_unit: str | None = None
    theme: str | None = None
    key_issue_question_refs: list[str] | None = None
    profile_id: str | None = None


# ──────────────────────────── 错误码常量 ────────────────────────────

class ErrorCode:
    VALIDATION_ERROR = "VALIDATION_ERROR"
    CONTENT_PREFLIGHT_FAILED = "CONTENT_PREFLIGHT_FAILED"
    CONTENT_GENERATION_FAILED = "CONTENT_GENERATION_FAILED"
    INTERNAL_ERROR = "INTERNAL_ERROR"


def _new_request_id() -> str:
    return f"req_{uuid.uuid4().hex[:16]}"


def _has_blocker_errors(errors_structured: list[dict]) -> bool:
    """Check if any error is a BLOCKER level error.
    
    Args:
        errors_structured: List of structured error dicts from preflight
        
    Returns:
        True if any error is a BLOCKER, False otherwise
    """
    for error in errors_structured:
        code = error.get("code", "")
        if get_error_severity(code) == ErrorSeverity.BLOCKER:
            return True
    return False


def _collect_warnings(errors_structured: list[dict]) -> list[dict]:
    """Collect non-blocker errors as warnings.
    
    Args:
        errors_structured: List of structured error dicts from preflight
        
    Returns:
        List of warning dicts with all original fields plus severity
    """
    warnings = []
    for error in errors_structured:
        code = error.get("code", "")
        severity = get_error_severity(code)
        if severity in (ErrorSeverity.REVIEW_REQUIRED, ErrorSeverity.INFO):
            # Preserve all original fields and add severity
            warning = dict(error)
            warning["severity"] = severity
            warnings.append(warning)
    return warnings


def _get_p2_llm_client() -> LLMClient | None:
    """Build a default LLM client for P2.

    Returns ``None`` when:
      - ``P2_ENABLED`` env var is not set to a truthy value, OR
      - the adapter cannot be constructed (missing credentials, etc.).

    ``apply_p2`` treats ``None`` as the same "skip P2 → fall through to
    P3" path it uses for an explicit ``LLMUnavailableError``.

    The opt-in env flag is intentional: P2 is the only repair stage that
    makes a paid network call, so it stays OFF by default — services
    must explicitly opt in via ``P2_ENABLED=1``.  Tests monkeypatch
    this function to inject ``FakeLLMClient`` regardless of the env.
    """
    import os
    if os.environ.get("P2_ENABLED", "").strip().lower() not in {"1", "true", "yes", "on"}:
        return None
    try:
        return OpenAIChatAdapter()
    except LLMUnavailableError:
        return None
    except Exception as exc:  # pragma: no cover — defensive
        logger.warning("p2.llm_client_build_failed", extra={"err": type(exc).__name__})
        return None


def _error_response(
    *,
    status_code: int,
    code: str,
    message: str,
    request_id: str,
    details: list[Any] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": code,
                "message": message,
                "details": details or [],
            },
            "request_id": request_id,
        },
    )


def _parse_markdown(markdown_text: str) -> tuple[dict, dict]:
    """把 markdown 字符串落到临时文件并复用 parse_markdown_content。

    parse_markdown_content 当前接收 Path 参数。为避免在公网暴露本地路径，
    使用系统临时目录，处理完即删除。
    """
    import tempfile

    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        suffix=".md",
        delete=False,
    ) as tf:
        tf.write(markdown_text)
        tmp_path = Path(tf.name)
    try:
        return parse_markdown_content(tmp_path)
    finally:
        try:
            tmp_path.unlink()
        except FileNotFoundError:
            pass


def _json_dumps_str(s: str) -> str:
    """Minimal JSON string escaping for NDJSON streaming."""
    import json
    return json.dumps(s, ensure_ascii=False)


# ──────────────────────────── FastAPI 应用 ────────────────────────────

app = FastAPI(title="Content Service", version="1.0.0")


@app.middleware("http")
async def add_request_id(request: Request, call_next):
    request.state.request_id = _new_request_id()
    response = await call_next(request)
    response.headers["X-Request-ID"] = request.state.request_id
    return response


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    request_id = getattr(request.state, "request_id", _new_request_id())
    errors = exc.errors()
    details = []
    for err in errors:
        loc = " -> ".join(str(x) for x in err.get("loc", []))
        details.append(f"{loc}: {err.get('msg', 'invalid')}")
    return _error_response(
        status_code=422,
        code=ErrorCode.VALIDATION_ERROR,
        message="请求参数校验失败",
        request_id=request_id,
        details=details,
    )


# ──────────────────────────── 健康检查 ────────────────────────────

@app.get("/health")
async def health() -> JSONResponse:
    return JSONResponse(
        status_code=200,
        content={"status": "ok", "service": "content-service", "version": "1.0.0"},
    )


# ──────────────────────────── 预检接口 ────────────────────────────

@app.post("/preflight")
async def preflight(request: Request, body: PreflightRequest) -> JSONResponse:
    """仅执行内容预检，返回 errors / warnings / checks。

    与 /generate 的前置检查逻辑一致，但只读不生成。
    支持按 profile_id 路由到对应 Profile 的 preflight。
    """
    request_id = request.state.request_id

    try:
        meta, content = _parse_markdown(body.report_content_md)
    except ValueError as exc:
        return _error_response(
            status_code=400,
            code=ErrorCode.CONTENT_PREFLIGHT_FAILED,
            message=str(exc),
            request_id=request_id,
        )

    questionnaire = body.questionnaire.model_dump()

    # Resolve profile first; unknown profile_id must return a stable
    # VALIDATION_ERROR before any preflight executes — never leak a 500.
    profile = None
    if body.profile_id:
        try:
            profile = get_profile(body.profile_id)
        except KeyError as exc:
            return _error_response(
                status_code=400,
                code=ErrorCode.VALIDATION_ERROR,
                message=str(exc),
                request_id=request_id,
            )

    # Run the appropriate preflight (profile-specific or default).
    try:
        if profile is not None and profile.preflight is not None:
            result = profile.preflight(
                meta,
                content,
                questionnaire=questionnaire,
                sample_size=body.sample_size,
                survey_period=body.survey_period,
            )
        else:
            result = preflight_report_content(
                meta,
                content,
                library=load_dimension_library(),
                questionnaire=questionnaire,
            )
    except PreflightError as exc:
        return JSONResponse(
            status_code=400,
            content={
                "error": {
                    "code": ErrorCode.CONTENT_PREFLIGHT_FAILED,
                    "message": "内容预检失败",
                    "details": exc.result.get("errors", []),
                },
                "data": exc.result,
                "request_id": request_id,
            },
        )

    return JSONResponse(
        status_code=200,
        content={"data": result, "request_id": request_id},
    )


# ──────────────────────────── 生成接口 ────────────────────────────

@app.post("/generate")
async def generate(request: Request, body: GenerateRequest) -> JSONResponse:
    """生成 structured_content.v1.json 或 v2 envelope。

    Phase 4 dispatch:
      * If ``draft`` is supplied with ``format=="json"``, route to the
        versioned profile entry (or default if no version) and run the
        JSON producer directly. No Markdown parsing is attempted.
      * Otherwise the legacy Markdown path runs unchanged.
    """
    request_id = request.state.request_id
    start = time.perf_counter()

    # ── Phase 4: JSON draft path ──
    if body.draft is not None:
        draft_format = (body.draft.get("format") or "").lower()
        draft_content = body.draft.get("content")

        if not body.profile_id:
            return _error_response(
                status_code=422,
                code=ErrorCode.VALIDATION_ERROR,
                message="profile_id is required when ``draft`` is provided",
                request_id=request_id,
            )

        # Resolve profile (versioned when requested)
        try:
            if body.profile_version:
                from scripts.profile_registry import get_profile_versioned
                profile = get_profile_versioned(body.profile_id, body.profile_version)
            else:
                profile = get_profile(body.profile_id)
        except KeyError as exc:
            return _error_response(
                status_code=400,
                code=ErrorCode.VALIDATION_ERROR,
                message=str(exc),
                request_id=request_id,
            )

        if profile.draft_format != draft_format:
            return _error_response(
                status_code=400,
                code="DRAFT_FORMAT_MISMATCH",
                message=(
                    f"profile {profile.profile_id}@{profile.profile_version or 'default'} "
                    f"requires draft_format={profile.draft_format!r}, got {draft_format!r}"
                ),
                request_id=request_id,
            )

        if draft_format == "json":
            if not isinstance(draft_content, (dict, str)):
                return _error_response(
                    status_code=422,
                    code=ErrorCode.VALIDATION_ERROR,
                    message="draft.content must be a JSON object or JSON string",
                    request_id=request_id,
                )
            # Normalise: producer accepts a dict.
            if isinstance(draft_content, str):
                from profiles.kangcai.producer_v2 import _parse_json_draft
                try:
                    draft_content = _parse_json_draft(draft_content)
                except PreflightError as exc:
                    return JSONResponse(
                        status_code=400,
                        content={
                            "error": {
                                "code": ErrorCode.VALIDATION_ERROR,
                                "message": "draft.content is not valid JSON",
                                "details": exc.result.get("errors", []),
                            },
                            "request_id": request_id,
                        },
                    )

            questionnaire = body.questionnaire.model_dump()
            try:
                envelope = profile.producer(
                    questionnaire,
                    {},  # legacy meta (unused for v2)
                    draft_content,
                    product=body.product,
                    region=body.region,
                    survey_period=body.survey_period,
                    sample_size=body.sample_size,
                    valid_count=body.valid_count,
                    service_unit=body.service_unit,
                    theme=body.theme,
                )
            except PreflightError as exc:
                return JSONResponse(
                    status_code=400,
                    content={
                        "error": {
                            "code": ErrorCode.CONTENT_PREFLIGHT_FAILED,
                            "message": "内容预检失败",
                            "details": exc.result.get("errors", []),
                        },
                        "request_id": request_id,
                    },
                )
            except Exception as exc:
                return _error_response(
                    status_code=500,
                    code=ErrorCode.CONTENT_GENERATION_FAILED,
                    message=f"内容生成失败：{type(exc).__name__}",
                    request_id=request_id,
                )

            elapsed = round(time.perf_counter() - start, 6)
            envelope.setdefault("timings", {})["generate_total"] = elapsed
            return JSONResponse(
                status_code=200,
                content={"data": envelope, "request_id": request_id},
            )

        # Other discriminated formats reserved for the future.
        return _error_response(
            status_code=400,
            code=ErrorCode.VALIDATION_ERROR,
            message=f"draft.format={draft_format!r} not supported",
            request_id=request_id,
        )

    # ── Legacy Markdown path (unchanged behaviour) ──
    if not body.report_content_md:
        return _error_response(
            status_code=422,
            code=ErrorCode.VALIDATION_ERROR,
            message="either ``report_content_md`` or ``draft`` is required",
            request_id=request_id,
            details=["body.report_content_md: missing", "body.draft: missing"],
        )

    try:
        meta, content = _parse_markdown(body.report_content_md)
    except ValueError as exc:
        return _error_response(
            status_code=400,
            code=ErrorCode.CONTENT_PREFLIGHT_FAILED,
            message=str(exc),
            request_id=request_id,
        )

    questionnaire = body.questionnaire.model_dump()

    # ── Resolve profile first ──
    profile = None
    if body.profile_id:
        try:
            profile = get_profile(body.profile_id)
        except KeyError as exc:
            return _error_response(
                status_code=400,
                code=ErrorCode.VALIDATION_ERROR,
                message=str(exc),
                request_id=request_id,
            )

    # ── Profile-specific preflight ──
    # Collect all warnings (non-blocker errors)
    all_warnings: list[dict] = []
    repair_result: RepairResult | None = None
    p0_stages: list[str] = []

    try:
        if profile and profile.preflight:
            profile.preflight(
                meta,
                content,
                questionnaire=questionnaire,
                sample_size=body.sample_size,
                survey_period=body.survey_period,
            )
        else:
            preflight_report_content(
                meta,
                content,
                library=load_dimension_library(),
                questionnaire=questionnaire,
            )
    except PreflightError as exc:
        errors_structured = exc.errors_structured or []

        # Check for BLOCKER errors - these prevent file generation
        if _has_blocker_errors(errors_structured):
            return JSONResponse(
                status_code=400,
                content={
                    "error": {
                        "code": ErrorCode.CONTENT_PREFLIGHT_FAILED,
                        "message": "内容预检失败（存在阻断性错误）",
                        "details": exc.result.get("errors", []),
                    },
                    "data": exc.result,
                    "request_id": request_id,
                },
            )

        # No BLOCKER errors - apply P0 repair and collect warnings
        repair_result = apply_p0(
            content,
            errors_structured,
            questionnaire,
        )

        if repair_result.fixes_applied:
            content = repair_result.content
            p0_stages.append("P0")

        # Collect non-blocker errors as warnings
        all_warnings = _collect_warnings(errors_structured)

    # ── Build structured content (with profile routing) ──
    shared_kwargs: dict[str, Any] = dict(
        product=body.product,
        region=body.region,
        survey_period=body.survey_period,
        sample_size=body.sample_size,
        valid_count=body.valid_count,
        service_unit=body.service_unit,
        theme=body.theme,
        strict=False,  # Lenient mode: don't fail on content quality issues
    )

    try:
        if profile:
            structured = profile.producer(questionnaire, meta, content, **shared_kwargs)
        else:
            structured = build_structured_content(
                questionnaire,
                meta,
                content,
                **shared_kwargs,
            )
    except ValueError as exc:
        # build_structured_content failed - this is a BLOCKER
        return _error_response(
            status_code=400,
            code=ErrorCode.CONTENT_PREFLIGHT_FAILED,
            message=str(exc),
            request_id=request_id,
        )
    except Exception as exc:  # pragma: no cover — defensive
        return _error_response(
            status_code=500,
            code=ErrorCode.CONTENT_GENERATION_FAILED,
            message=f"内容生成失败：{type(exc).__name__}",
            request_id=request_id,
        )

    elapsed = round(time.perf_counter() - start, 6)
    structured.setdefault("timings", {})["generate_total"] = elapsed

    response_body: dict[str, Any] = {
        "data": structured,
        "request_id": request_id,
        "quality": {
            "status": "passed" if not all_warnings else "review_required",
            "warnings": all_warnings,
        },
    }

    # Only attach `repair` when P0 was applied
    if repair_result is not None and p0_stages:
        response_body["repair"] = repair_result.to_wire(applied=True, stages=p0_stages)

    return JSONResponse(status_code=200, content=response_body)


@app.post("/generate-from-questionnaire")
async def generate_from_questionnaire(
    request: Request, body: GenerateFromQuestionnaireRequest
) -> JSONResponse:
    """直接从问卷数据生成结构化内容（程序化模式）。

    不需要 AI 生成的 markdown，使用程序化文本生成。
    适用于 web 流程：用户上传 Excel → 系统直接生成报告。
    """
    request_id = request.state.request_id
    start = time.perf_counter()

    questionnaire = body.questionnaire.model_dump()

    try:
        structured = generate_structured_content_from_questionnaire(
            questionnaire,
            product=body.product,
            region=body.region,
            survey_period=body.survey_period,
            sample_size=body.sample_size,
            service_unit=body.service_unit,
            theme=body.theme,
            key_issue_question_refs=body.key_issue_question_refs,
        )
    except Exception as exc:
        return _error_response(
            status_code=500,
            code=ErrorCode.CONTENT_GENERATION_FAILED,
            message=f"内容生成失败：{type(exc).__name__}: {exc}",
            request_id=request_id,
        )

    elapsed = round(time.perf_counter() - start, 6)
    structured.setdefault("timings", {})["generate_total"] = elapsed

    return JSONResponse(
        status_code=200,
        content={"data": structured, "request_id": request_id},
    )


@app.post("/parse-questionnaire")
async def parse_questionnaire(
    request: Request, body: ParseQuestionnaireRequest
) -> JSONResponse:
    """解析 .xlsx 问卷文件，返回题目清单。

    返回的 ``questionnaire`` 与 ``/generate`` 的入参字段一致，方便 Web 端先
    拿到题目列表用于「选择重点问题」步骤，再把同一份结构传回 ``/generate``。
    """
    request_id = request.state.request_id

    import base64
    import tempfile

    try:
        binary = base64.b64decode(body.questionnaire_xlsx_base64, validate=True)
    except Exception:
        return _error_response(
            status_code=400,
            code="SOURCE_PARSE_FAILED",
            message="问卷文件 base64 解码失败",
            request_id=request_id,
        )

    with tempfile.NamedTemporaryFile(
        mode="wb", suffix=".xlsx", delete=False
    ) as tf:
        tf.write(binary)
        tmp_path = Path(tf.name)

    try:
        try:
            data = parse_sheet(tmp_path)
        except Exception as exc:
            return _error_response(
                status_code=400,
                code="SOURCE_PARSE_FAILED",
                message=f"问卷文件解析失败：{type(exc).__name__}: {exc}",
                request_id=request_id,
            )
    finally:
        try:
            tmp_path.unlink()
        except FileNotFoundError:
            pass

    # 不把本地路径暴露给调用方
    data.pop("source_file", None)
    return JSONResponse(
        status_code=200,
        content={
            "data": {
                "questionnaire": data,
                "sample_size_detection": data.get("sample_size_detection"),
            },
            "request_id": request_id,
        },
    )


@app.post("/generate-markdown")
async def generate_markdown_endpoint(
    request: Request, body: GenerateMarkdownRequest
) -> JSONResponse:
    """使用 AI 生成 report_content.md。

    接收问卷数据和元数据，调用 OpenAI 生成符合 SKILL.md 契约的 markdown。
    支持按 profile_id 路由到 profile 专属的 markdown 生成器。
    返回 {"data": {"report_content_md": "..."}, "request_id": "..."}.
    """
    request_id = request.state.request_id
    start = time.perf_counter()

    questionnaire = body.questionnaire.model_dump()

    try:
        if body.profile_id:
            try:
                profile = get_profile(body.profile_id)
            except KeyError as exc:
                return _error_response(
                    status_code=400,
                    code=ErrorCode.VALIDATION_ERROR,
                    message=str(exc),
                    request_id=request_id,
                )
            if profile.markdown_generator:
                markdown = profile.markdown_generator(
                    questionnaire,
                    product=body.product,
                    region=body.region,
                    survey_period=body.survey_period,
                    sample_size=body.sample_size,
                    service_unit=body.service_unit,
                    theme=body.theme,
                )
            else:
                markdown = generate_report_content_markdown(
                    questionnaire,
                    product=body.product,
                    region=body.region,
                    survey_period=body.survey_period,
                    sample_size=body.sample_size,
                    service_unit=body.service_unit,
                    theme=body.theme,
                    key_issue_question_refs=body.key_issue_question_refs,
                )
        else:
            markdown = generate_report_content_markdown(
                questionnaire,
                product=body.product,
                region=body.region,
                survey_period=body.survey_period,
                sample_size=body.sample_size,
                service_unit=body.service_unit,
                theme=body.theme,
                key_issue_question_refs=body.key_issue_question_refs,
            )
    except ValueError as exc:
        return _error_response(
            status_code=400,
            code="MARKDOWN_GENERATION_FAILED",
            message=str(exc),
            request_id=request_id,
        )
    except Exception as exc:
        return _error_response(
            status_code=500,
            code="MARKDOWN_GENERATION_FAILED",
            message=f"AI markdown 生成失败：{type(exc).__name__}: {exc}",
            request_id=request_id,
        )

    elapsed = round(time.perf_counter() - start, 6)

    return JSONResponse(
        status_code=200,
        content={
            "data": {
                "report_content_md": markdown,
                "timings": {"generate_markdown_total": elapsed},
            },
            "request_id": request_id,
        },
    )


@app.post("/generate-markdown-stream")
async def generate_markdown_stream_endpoint(
    request: Request, body: GenerateMarkdownRequest
) -> StreamingResponse:
    """流式生成 report_content.md（NDJSON）。

    每行一个 JSON 对象，顺序如下：
      {"type":"content.delta","offset":0,"text":"..."}
      {"type":"content.delta","offset":12,"text":"..."}
      {"type":"content.completed","content":"...","length": N}
      {"type":"error","code":"...","message":"..."}    # 上游失败时

    支持按 profile_id 路由到 profile 专属的 markdown 生成器。

    设计要点：
      * 上游 OpenAI SDK 使用 stream=True；
      * delta 文本是未经清理的原始字符块，offset 是绝对累计偏移；
      * content.completed.content 是经过共享 finalize 后的最终 markdown；
      * 上游失败必须真实失败 — 输出一条 error 事件并结束流，不伪造 completed；
      * 不输出 prompt / 密钥 / 模型内部推理。
    """
    request_id = request.state.request_id
    questionnaire = body.questionnaire.model_dump()

    def event_stream():
        offset = 0
        try:
            profile = None
            if body.profile_id:
                profile = get_profile(body.profile_id)
                stream_gen = profile.markdown_stream_generator
                if stream_gen is not None:
                    # Profile-specific streaming generator: same contract as the
                    # public stream_report_content_markdown — yields ("delta", ...)
                    # and ("completed", ...).
                    for kind, payload in stream_gen(
                        questionnaire,
                        product=body.product,
                        region=body.region,
                        survey_period=body.survey_period,
                        sample_size=body.sample_size,
                        service_unit=body.service_unit,
                        theme=body.theme,
                    ):
                        if kind == "delta":
                            chunk = payload
                            line = (
                                '{"type":"content.delta","offset":'
                                f"{offset},"
                                + '"text":'
                                + _json_dumps_str(chunk)
                                + "}\n"
                            )
                            offset += len(chunk)
                            yield line
                        elif kind == "completed":
                            final = payload
                            line = (
                                '{"type":"content.completed","length":'
                                f"{len(final)},"
                                + '"content":'
                                + _json_dumps_str(final)
                                + "}\n"
                            )
                            yield line
                    return
                if profile.markdown_generator is not None:
                    # Sync-only profile generator: emit a single completed event.
                    markdown = profile.markdown_generator(
                        questionnaire,
                        product=body.product,
                        region=body.region,
                        survey_period=body.survey_period,
                        sample_size=body.sample_size,
                        service_unit=body.service_unit,
                        theme=body.theme,
                    )
                    line = (
                        '{"type":"content.completed","length":'
                        f"{len(markdown)},"
                        + '"content":'
                        + _json_dumps_str(markdown)
                        + "}\n"
                    )
                    yield line
                    return

            for kind, payload in stream_report_content_markdown(
                questionnaire,
                product=body.product,
                region=body.region,
                survey_period=body.survey_period,
                sample_size=body.sample_size,
                service_unit=body.service_unit,
                theme=body.theme,
                key_issue_question_refs=body.key_issue_question_refs,
            ):
                if kind == "delta":
                    chunk = payload
                    line = (
                        '{"type":"content.delta","offset":'
                        f"{offset},"
                        + '"text":'
                        + _json_dumps_str(chunk)
                        + "}\n"
                    )
                    offset += len(chunk)
                    yield line
                elif kind == "completed":
                    final = payload
                    line = (
                        '{"type":"content.completed","length":'
                        f"{len(final)},"
                        + '"content":'
                        + _json_dumps_str(final)
                        + "}\n"
                    )
                    yield line
        except KeyError as exc:
            err_line = (
                '{"type":"error","code":"VALIDATION_ERROR","message":'
                + _json_dumps_str(str(exc))
                + "}\n"
            )
            yield err_line
        except Exception as exc:
            err_line = (
                '{"type":"error","code":"MARKDOWN_GENERATION_FAILED","message":'
                + _json_dumps_str(f"{type(exc).__name__}: {exc}")
                + "}\n"
            )
            yield err_line

    return StreamingResponse(
        event_stream(),
        media_type="application/x-ndjson",
        headers={
            "X-Request-ID": request_id,
        },
    )


# ──────────────────────────── 启动入口 ────────────────────────────

# ──────────────────────────── Phase 4: generic draft API ────────────────────────────


def _resolve_profile_for_draft(profile_id: str, profile_version: str | None):
    if profile_version:
        from scripts.profile_registry import get_profile_versioned
        return get_profile_versioned(profile_id, profile_version)
    return get_profile(profile_id)


@app.post("/generate-draft")
async def generate_draft(request: Request, body: GenerateDraftRequest) -> JSONResponse:
    """Profile-agnostic draft generator.

    Returns ``{"format":"markdown","content":"..."}`` or
    ``{"format":"json","content":{...}}``.
    """
    request_id = request.state.request_id
    start = time.perf_counter()

    try:
        profile = _resolve_profile_for_draft(body.profile_id, body.profile_version)
    except KeyError as exc:
        return _error_response(
            status_code=400,
            code=ErrorCode.VALIDATION_ERROR,
            message=str(exc),
            request_id=request_id,
        )

    questionnaire = body.questionnaire.model_dump()

    if profile.draft_format == "json":
        if profile.draft_generator is None:
            return _error_response(
                status_code=400,
                code=ErrorCode.VALIDATION_ERROR,
                message=f"profile {profile.profile_id} v{profile.profile_version} has no draft_generator",
                request_id=request_id,
            )
        try:
            draft = profile.draft_generator(
                questionnaire,
                product=body.product or "",
                region=body.region or "",
                survey_period=body.survey_period or "",
                sample_size=body.sample_size,
                service_unit=body.service_unit,
                theme=body.theme,
                key_issue_question_refs=body.key_issue_question_refs,
            )
        except ValueError as exc:
            return _error_response(
                status_code=400,
                code="CONTENT_GENERATION_FAILED",
                message=str(exc),
                request_id=request_id,
            )
        except Exception as exc:
            return _error_response(
                status_code=500,
                code="CONTENT_GENERATION_FAILED",
                message=f"draft generation failed: {type(exc).__name__}: {exc}",
                request_id=request_id,
            )
        elapsed = round(time.perf_counter() - start, 6)
        return JSONResponse(
            status_code=200,
            content={
                "data": {
                    "format": "json",
                    "content": draft,
                    "profile_id": profile.profile_id,
                    "profile_version": profile.profile_version,
                    "timings": {"generate_draft_total": elapsed},
                },
                "request_id": request_id,
            },
        )

    # Markdown path delegates to the existing markdown generator.
    try:
        gen = profile.markdown_generator
        if gen is None:
            from scripts.generate_markdown import generate_report_content_markdown as gen
        markdown = gen(
            questionnaire,
            product=body.product or "",
            region=body.region or "",
            survey_period=body.survey_period or "",
            sample_size=body.sample_size,
            service_unit=body.service_unit,
            theme=body.theme,
            key_issue_question_refs=body.key_issue_question_refs,
        )
    except ValueError as exc:
        return _error_response(
            status_code=400,
            code="CONTENT_GENERATION_FAILED",
            message=str(exc),
            request_id=request_id,
        )
    except Exception as exc:
        return _error_response(
            status_code=500,
            code="CONTENT_GENERATION_FAILED",
            message=f"draft generation failed: {type(exc).__name__}: {exc}",
            request_id=request_id,
        )
    elapsed = round(time.perf_counter() - start, 6)
    return JSONResponse(
        status_code=200,
        content={
            "data": {
                "format": "markdown",
                "content": markdown,
                "profile_id": profile.profile_id,
                "profile_version": profile.profile_version,
                "timings": {"generate_draft_total": elapsed},
            },
            "request_id": request_id,
        },
    )


@app.post("/generate-draft-stream")
async def generate_draft_stream(request: Request, body: GenerateDraftRequest) -> StreamingResponse:
    """Profile-agnostic streaming draft generator (NDJSON).

    Events carry an explicit ``format`` discriminator so the worker can
    persist ``.md`` or ``.json`` artifacts without hard-coding profile
    IDs.
    """
    request_id = request.state.request_id
    questionnaire = body.questionnaire.model_dump()

    def event_stream():
        offset = 0
        try:
            profile = _resolve_profile_for_draft(body.profile_id, body.profile_version)
        except KeyError as exc:
            # Profile resolution failed; format is unknown yet. Default to
            # markdown so the NDJSON consumer has a stable discriminator.
            yield (
                '{"type":"error","format":"markdown","code":"VALIDATION_ERROR","message":'
                + _json_dumps_str(str(exc))
                + "}\n"
            )
            return

        fmt = profile.draft_format

        if fmt == "json":
            stream_gen = profile.draft_stream_generator
            if stream_gen is None:
                yield (
                    '{"type":"error","format":"json","code":"VALIDATION_ERROR","message":'
                    + _json_dumps_str(
                        f"profile {profile.profile_id}@{profile.profile_version} has no draft_stream_generator"
                    )
                    + "}\n"
                )
                return
            try:
                for kind, payload in stream_gen(
                    questionnaire,
                    product=body.product or "",
                    region=body.region or "",
                    survey_period=body.survey_period or "",
                    sample_size=body.sample_size,
                    service_unit=body.service_unit,
                    theme=body.theme,
                ):
                    if kind == "delta":
                        chunk = str(payload)
                        yield (
                            '{"type":"content.delta","format":"json","offset":'
                            f"{offset},"
                            + '"text":'
                            + _json_dumps_str(chunk)
                            + "}\n"
                        )
                        offset += len(chunk)
                    elif kind == "unvalidated_delta":
                        chunk = str(payload)
                        yield (
                            '{"type":"content.unvalidated_delta","format":"json","offset":'
                            f"{offset},"
                            + '"text":'
                            + _json_dumps_str(chunk)
                            + "}\n"
                        )
                        offset += len(chunk)
                    elif kind == "diagnostic":
                        import json as _json
                        yield (
                            '{"type":"content.diagnostic","format":"json","payload":'
                            + _json.dumps(payload, ensure_ascii=False)
                            + "}\n"
                        )
                    elif kind == "completed":
                        import json as _json
                        text = _json.dumps(payload, ensure_ascii=False)
                        yield (
                            '{"type":"content.completed","format":"json","length":'
                            f"{len(text)},"
                            + '"content":' + text + "}\n"
                        )
            except DraftGenerationError as exc:
                yield (
                    '{"type":"error","format":"json","code":"'
                    + _json_dumps_str(exc.code).strip('"')
                    + '","message":'
                    + _json_dumps_str(str(exc))
                    + "}\n"
                )
            except ValueError as exc:
                yield (
                    '{"type":"error","format":"json","code":"AI_OUTPUT_SCHEMA_INVALID","message":'
                    + _json_dumps_str(str(exc))
                    + "}\n"
                )
            except Exception as exc:
                yield (
                    '{"type":"error","format":"json","code":"CONTENT_GENERATION_FAILED","message":'
                    + _json_dumps_str(f"{type(exc).__name__}: {exc}")
                    + "}\n"
                )
            return

        # Markdown path
        stream_gen = profile.markdown_stream_generator
        if stream_gen is None:
            stream_gen = stream_report_content_markdown
        try:
            for kind, payload in stream_gen(
                questionnaire,
                product=body.product or "",
                region=body.region or "",
                survey_period=body.survey_period or "",
                sample_size=body.sample_size,
                service_unit=body.service_unit,
                theme=body.theme,
                key_issue_question_refs=body.key_issue_question_refs,
            ):
                if kind == "delta":
                    chunk = str(payload)
                    yield (
                        '{"type":"content.delta","format":"markdown","offset":'
                        f"{offset},"
                        + '"text":'
                        + _json_dumps_str(chunk)
                        + "}\n"
                    )
                    offset += len(chunk)
                elif kind == "completed":
                    final = str(payload)
                    yield (
                        '{"type":"content.completed","format":"markdown","length":'
                        f"{len(final)},"
                        + '"content":'
                        + _json_dumps_str(final)
                        + "}\n"
                    )
        except Exception as exc:
            yield (
                '{"type":"error","format":"markdown","code":"CONTENT_GENERATION_FAILED","message":'
                + _json_dumps_str(f"{type(exc).__name__}: {exc}")
                + "}\n"
            )

    return StreamingResponse(
        event_stream(),
        media_type="application/x-ndjson",
        headers={"X-Request-ID": request_id},
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
