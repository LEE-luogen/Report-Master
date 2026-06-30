"""Stable exception hierarchy for jskc_runtime.

Adapters (content-service / template-service) translate these into
HTTP errors. Keep the class names stable across releases.
"""
from __future__ import annotations

from typing import Any


class JskcRuntimeError(Exception):
    """Base class for every jskc_runtime failure."""

    code: str = "JSKC_RUNTIME_ERROR"

    def __init__(
        self,
        message: str,
        *,
        details: list[dict[str, Any]] | None = None,
        location: str | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.details = list(details or [])
        self.location = location

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "location": self.location,
            "details": self.details,
        }


class ThemeNotFoundError(JskcRuntimeError):
    code = "THEME_NOT_FOUND"


class QuestionBindingError(JskcRuntimeError):
    code = "QUESTION_BINDING_FAILED"


class ContentPreflightError(JskcRuntimeError):
    code = "CONTENT_PREFLIGHT_FAILED"


class PayloadIntegrityError(JskcRuntimeError):
    """Raised when build_payload() sees data that should have been
    rejected by preflight (e.g. missing category labels). This is the
    strict guard requested by Phase 1: no ``分类N`` fallback may
    reach production output.
    """

    code = "PAYLOAD_INTEGRITY_FAILED"


class TemplatePreflightError(JskcRuntimeError):
    code = "TEMPLATE_PREFLIGHT_FAILED"


class RenderError(JskcRuntimeError):
    code = "RENDER_FAILED"


class FinalValidationError(JskcRuntimeError):
    code = "FINAL_VALIDATION_FAILED"
