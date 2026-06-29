"""Rendered docx minimal validation."""

from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass
from pathlib import Path


_ANY_DOUBLE_BRACE_RE = re.compile(r"\{\{[^{}]+\}\}")
_ILLEGAL_TEXT_RE = re.compile(r"(?i)(?<![a-z0-9_])(none|nan|null|undefined)(?![a-z0-9_])")

_SCANNED_PARTS = (
    "word/document.xml",
    "word/header1.xml",
    "word/header2.xml",
    "word/header3.xml",
    "word/footer1.xml",
    "word/footer2.xml",
    "word/footer3.xml",
)


@dataclass(frozen=True)
class OutputValidationError:
    code: str
    message: str
    location: str | None = None

    def to_dict(self) -> dict:
        out = {"code": self.code, "message": self.message}
        if self.location is not None:
            out["location"] = self.location
        return out


def _strip_xml_tags(xml_text: str) -> str:
    return re.sub(r"<[^>]+>", "", xml_text)


def _iter_parts(docx_path: Path) -> list[tuple[str, str]]:
    parts: list[tuple[str, str]] = []
    with zipfile.ZipFile(docx_path) as zf:
        names = set(zf.namelist())
        for part in _SCANNED_PARTS:
            if part in names:
                parts.append((part, zf.read(part).decode("utf-8", errors="replace")))
    return parts


def validate_docx_output(docx_path: Path) -> dict:
    errors: list[OutputValidationError] = []

    if not docx_path.exists():
        errors.append(
            OutputValidationError(
                code="OUTPUT_MISSING",
                message="输出文件不存在",
                location=str(docx_path.name),
            )
        )
        return {"status": "error", "errors": [e.to_dict() for e in errors]}

    size = docx_path.stat().st_size
    if size <= 0:
        errors.append(
            OutputValidationError(
                code="OUTPUT_EMPTY",
                message="输出文件大小为 0 字节",
                location=str(docx_path.name),
            )
        )
        return {"status": "error", "errors": [e.to_dict() for e in errors]}

    try:
        parts = _iter_parts(docx_path)
    except zipfile.BadZipFile:
        errors.append(
            OutputValidationError(
                code="OUTPUT_INVALID_ZIP",
                message="输出 docx 不是合法的 zip 文件",
                location=str(docx_path.name),
            )
        )
        return {"status": "error", "errors": [e.to_dict() for e in errors]}

    for part_name, xml in parts:
        flat = _strip_xml_tags(xml)
        for match in _ANY_DOUBLE_BRACE_RE.finditer(flat):
            token = match.group(0)
            errors.append(
                OutputValidationError(
                    code="PLACEHOLDER_REMAINING",
                    message=f"渲染后仍残留占位符: {token}",
                    location=part_name,
                )
            )
            break

        illegal = _ILLEGAL_TEXT_RE.search(flat)
        if illegal:
            errors.append(
                OutputValidationError(
                    code="ILLEGAL_TEXT_REMAINING",
                    message=f"渲染后仍残留非法空值文本: {illegal.group(0)!r}",
                    location=part_name,
                )
            )

    return {"status": "ok" if not errors else "error", "errors": [e.to_dict() for e in errors]}

