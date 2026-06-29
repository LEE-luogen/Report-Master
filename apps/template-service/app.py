"""template-service FastAPI 入口。"""

from __future__ import annotations

import base64
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.content_v1_bridge import BridgeInput, build_legacy_payload  # noqa: E402
from scripts.manifest_builder import load_and_build  # noqa: E402
from scripts.output_validator import validate_docx_output  # noqa: E402
from scripts.render_from_template import TemplateRenderer  # noqa: E402
from scripts.template_contract import ContractError, load_manifest  # noqa: E402
from scripts.template_preflight import TemplatePreflightError, preflight_template  # noqa: E402


class ErrorCode:
    VALIDATION_ERROR = "VALIDATION_ERROR"
    TEMPLATE_PREFLIGHT_FAILED = "TEMPLATE_PREFLIGHT_FAILED"
    TEMPLATE_RENDER_FAILED = "TEMPLATE_RENDER_FAILED"
    OUTPUT_VALIDATION_FAILED = "OUTPUT_VALIDATION_FAILED"
    INTERNAL_ERROR = "INTERNAL_ERROR"


def _new_request_id() -> str:
    return f"req_{uuid.uuid4().hex[:16]}"


def _error_response(
    *,
    status_code: int,
    code: str,
    message: str,
    request_id: str,
    details: list[Any] | None = None,
    data: Any | None = None,
) -> JSONResponse:
    payload: dict[str, Any] = {
        "error": {"code": code, "message": message, "details": details or []},
        "request_id": request_id,
    }
    if data is not None:
        payload["data"] = data
    return JSONResponse(status_code=status_code, content=payload)


def _sanitize_preflight_result(result: dict) -> dict:
    sanitized = dict(result)
    template_path = sanitized.get("template_path")
    if isinstance(template_path, str) and template_path:
        sanitized["template_path"] = Path(template_path).name
    return sanitized


def _resolve_manifest_path(template_id: str | None) -> Path:
    if template_id is None or template_id == "efficacy-v1":
        return ROOT / "templates" / "efficacy" / "manifest.json"
    raise ValueError(f"unsupported template_id: {template_id}")


class ScanRequest(BaseModel):
    template_id: str | None = None
    template_version: str = "1"
    template_docx_base64: str | None = Field(
        default=None,
        description="待扫描的 .docx 文件 base64，留空则扫描内置模板用于自检",
    )


class PreflightRequest(BaseModel):
    content_v1: dict = Field(..., description="structured_content.v1.json")
    template_id: str | None = None
    template_type: str = Field(..., min_length=1)


class RenderRequest(BaseModel):
    content_v1: dict = Field(..., description="structured_content.v1.json")
    template_id: str | None = None
    template_type: str = Field(..., min_length=1)
    output_filename: str | None = None


app = FastAPI(
    title="template-service",
    description="Bao Gao Da Shi template rendering service — scans placeholders, preflights, renders docx, validates output.",
    version="1.0.0",
)


@app.middleware("http")
async def attach_request_id(request: Request, call_next):
    request.state.request_id = _new_request_id()
    response = await call_next(request)
    response.headers["x-request-id"] = request.state.request_id
    return response


@app.exception_handler(RequestValidationError)
async def _validation_handler(request: Request, exc: RequestValidationError):
    request_id = getattr(request.state, "request_id", _new_request_id())
    details = [
        {
            "loc": list(err.get("loc", [])),
            "msg": err.get("msg", ""),
            "type": err.get("type", ""),
        }
        for err in exc.errors()
    ]
    return _error_response(
        status_code=422,
        code=ErrorCode.VALIDATION_ERROR,
        message="请求参数校验失败",
        request_id=request_id,
        details=details,
    )


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "template-service", "version": "1.0.0"}


@app.post("/scan")
async def scan(request: Request, body: ScanRequest) -> JSONResponse:
    request_id = request.state.request_id
    tmp_docx: Path | None = None
    try:
        manifest_path = _resolve_manifest_path(body.template_id)
        if body.template_docx_base64:
            try:
                binary = base64.b64decode(body.template_docx_base64, validate=True)
            except Exception:
                return _error_response(
                    status_code=400,
                    code=ErrorCode.TEMPLATE_PREFLIGHT_FAILED,
                    message="template_docx_base64 解码失败",
                    request_id=request_id,
                )
            with tempfile.NamedTemporaryFile(
                mode="wb", suffix=".docx", delete=False
            ) as tf:
                tf.write(binary)
                tmp_docx = Path(tf.name)
            result = load_and_build(
                manifest_path,
                template_version=body.template_version,
                template_path_override=tmp_docx,
            )
        else:
            result = load_and_build(manifest_path, template_version=body.template_version)
    except Exception as exc:
        return _error_response(
            status_code=400,
            code=ErrorCode.TEMPLATE_PREFLIGHT_FAILED,
            message=str(exc),
            request_id=request_id,
        )
    finally:
        if tmp_docx is not None:
            try:
                tmp_docx.unlink()
            except FileNotFoundError:
                pass
    return JSONResponse(status_code=200, content={"data": result, "request_id": request_id})


@app.post("/preflight")
async def preflight(request: Request, body: PreflightRequest) -> JSONResponse:
    request_id = request.state.request_id
    try:
        manifest_path = _resolve_manifest_path(body.template_id)
        contract = load_manifest(manifest_path)
        payload = build_legacy_payload(
            BridgeInput(
                content_v1=body.content_v1,
                template_type=body.template_type,
                template_doc=contract.template_path,
            )
        )
    except ContractError as exc:
        return _error_response(
            status_code=400,
            code=ErrorCode.TEMPLATE_PREFLIGHT_FAILED,
            message=str(exc),
            request_id=request_id,
        )
    except ValueError as exc:
        return _error_response(
            status_code=400,
            code=ErrorCode.TEMPLATE_PREFLIGHT_FAILED,
            message=str(exc),
            request_id=request_id,
        )

    try:
        result = preflight_template(contract, payload, mode="fail")
    except TemplatePreflightError as exc:
        return _error_response(
            status_code=400,
            code=ErrorCode.TEMPLATE_PREFLIGHT_FAILED,
            message="模板预检失败",
            request_id=request_id,
            details=exc.result.get("errors", []),
            data=_sanitize_preflight_result(exc.result),
        )

    return JSONResponse(
        status_code=200,
        content={"data": _sanitize_preflight_result(result), "request_id": request_id},
    )


@app.post("/render")
async def render(request: Request, body: RenderRequest) -> JSONResponse:
    request_id = request.state.request_id
    start = time.perf_counter()

    quality = body.content_v1.get("quality", {})
    if isinstance(quality, dict) and quality.get("status") == "failed":
        return _error_response(
            status_code=400,
            code=ErrorCode.TEMPLATE_RENDER_FAILED,
            message="内容质量状态为 failed，禁止渲染",
            request_id=request_id,
            details=quality.get("errors", []) if isinstance(quality.get("errors"), list) else [],
        )

    try:
        manifest_path = _resolve_manifest_path(body.template_id)
        contract = load_manifest(manifest_path)
        payload = build_legacy_payload(
            BridgeInput(
                content_v1=body.content_v1,
                template_type=body.template_type,
                template_doc=contract.template_path,
            )
        )
    except ContractError as exc:
        return _error_response(
            status_code=400,
            code=ErrorCode.TEMPLATE_RENDER_FAILED,
            message=str(exc),
            request_id=request_id,
        )
    except ValueError as exc:
        return _error_response(
            status_code=400,
            code=ErrorCode.TEMPLATE_RENDER_FAILED,
            message=str(exc),
            request_id=request_id,
        )

    try:
        preflight_template(contract, payload, mode="fail")
    except TemplatePreflightError as exc:
        return _error_response(
            status_code=400,
            code=ErrorCode.TEMPLATE_PREFLIGHT_FAILED,
            message="模板预检失败",
            request_id=request_id,
            details=exc.result.get("errors", []),
            data=_sanitize_preflight_result(exc.result),
        )

    with tempfile.TemporaryDirectory() as td:
        output_path = Path(td) / "output.docx"
        try:
            renderer = TemplateRenderer(contract.template_path, payload)
            renderer.render(output_path)
        except Exception:
            return _error_response(
                status_code=500,
                code=ErrorCode.TEMPLATE_RENDER_FAILED,
                message="模板渲染失败",
                request_id=request_id,
            )

        validation = validate_docx_output(output_path)
        if validation.get("status") != "ok":
            return _error_response(
                status_code=500,
                code=ErrorCode.OUTPUT_VALIDATION_FAILED,
                message="输出验收失败",
                request_id=request_id,
                details=validation.get("errors", []),
                data={"validation": validation},
            )

        data_bytes = output_path.read_bytes()
        b64 = base64.b64encode(data_bytes).decode("ascii")

    filename = body.output_filename or f"{payload.get('report_title','report')}.docx"
    elapsed = time.perf_counter() - start
    return JSONResponse(
        status_code=200,
        content={
            "data": {
                "filename": filename,
                "docx_base64": b64,
                "timings": {"render_total": elapsed},
            },
            "request_id": request_id,
        },
    )

