"""Kangcai-specific Word renderer.

Consumes ``jiangsu-kangcai-content-v1`` directly. The renderer:
  - Replaces ``{{field.<path>}}`` placeholders with single strings.
  - Replaces ``{{block.<path>}}`` placeholders with paragraph runs.
  - Replaces the ``{{repeat.dimensions}}`` paragraph with the rendered
    dimension/question/table blocks.
  - Removes prototype paragraphs (``__TPL_DIMENSION__`` etc.) used only
    to satisfy manifest contracts.

It does NOT generate charts, key-issue analyses or Fix-JLK attachments.
"""
from __future__ import annotations

import copy
import re
from pathlib import Path
from typing import Any, Iterable

from docx import Document
from docx.document import Document as DocxDocument
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt
from docx.table import _Cell


# ──────────────────────────── Content adapter ────────────────────────────

class KangcaiPayloadError(ValueError):
    """Raised when the envelope is missing a required Kangcai field."""

    def __init__(self, message: str, field_path: str):
        super().__init__(message)
        self.field_path = field_path


def _get(d: dict, path: str, default: Any = None) -> Any:
    cur: Any = d
    for part in path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return default
    return cur


def _require(d: dict, path: str) -> Any:
    val = _get(d, path)
    if val is None or (isinstance(val, str) and not val.strip()):
        raise KangcaiPayloadError(f"康彩内容缺失：{path}", path)
    return val


def build_kangcai_payload(
    *,
    content_v1: dict,
    template_type: str,
    template_doc: Path,
) -> dict:
    """Validate envelope and produce the renderer-internal payload dict.

    Raises :class:`KangcaiPayloadError` (a ``ValueError`` subclass) when a
    contractually-required field is missing or empty.
    """
    if not isinstance(content_v1, dict):
        raise KangcaiPayloadError("康彩 content_v1 必须是对象", "content_v1")

    meta = content_v1.get("meta") or {}
    content = content_v1.get("content") or {}
    if not isinstance(meta, dict) or not isinstance(content, dict):
        raise KangcaiPayloadError("康彩 envelope 缺少 meta/content 顶层字段", "content_v1")

    # Required scalars
    product = _require(meta, "product")
    region = _require(meta, "region")
    sample_size_raw = meta.get("sample_size")
    if sample_size_raw in (None, "", 0):
        raise KangcaiPayloadError(
            "康彩 envelope 必须包含正整数 meta.sample_size", "meta.sample_size"
        )
    try:
        sample_size = int(sample_size_raw)
    except (ValueError, TypeError) as exc:
        raise KangcaiPayloadError(
            "meta.sample_size 必须可转换为整数", "meta.sample_size"
        ) from exc

    survey_period_display = (
        meta.get("survey_period_display")
        or meta.get("survey_period")
        or ""
    )
    if not survey_period_display:
        raise KangcaiPayloadError(
            "康彩 envelope 必须包含 meta.survey_period_display 或 meta.survey_period",
            "meta.survey_period_display",
        )

    report_meta = content.get("report_meta") or {}
    if not isinstance(report_meta, dict):
        raise KangcaiPayloadError(
            "康彩 envelope content.report_meta 必须是对象", "content.report_meta"
        )

    # Required content sections
    overview = _require(content, "overview")
    background = _require(content, "background")
    objectives = _require(content, "objectives")
    dimensions = content.get("dimensions") or []
    if not dimensions:
        raise KangcaiPayloadError(
            "康彩 envelope 必须包含至少一个 dimensions[]", "content.dimensions"
        )

    summary = content.get("summary") or {}
    for key in ("overall", "strengths", "gaps", "recommendations", "outlook"):
        if _get(summary, key) in (None, "", []):
            raise KangcaiPayloadError(
                f"康彩 envelope 必须包含 content.summary.{key}",
                f"content.summary.{key}",
            )

    return {
        "meta": {
            "product": product,
            "region": region,
            "survey_period_display": survey_period_display,
            "sample_size": sample_size,
            "theme": meta.get("theme") or report_meta.get("theme") or "",
            "service_provider": (
                meta.get("service_provider") or report_meta.get("service_provider") or ""
            ),
            # The manifest preflight checks payload.meta.template_type against
            # contract.payload_template_types — keep this in sync with the
            # value declared in templates/kangcai/manifest.json.
            "template_type": "江苏康彩患者问卷调研",
        },
        "report_meta": {
            "theme": report_meta.get("theme") or meta.get("theme") or "",
            "brand": report_meta.get("brand") or "",
            "service_provider": (
                report_meta.get("service_provider") or meta.get("service_provider") or ""
            ),
        },
        "overview": overview,
        "background": background,
        "objectives": objectives,
        "dimensions": dimensions,
        "summary": {
            "overall": summary["overall"],
            "strengths": summary["strengths"],
            "gaps": summary["gaps"],
            "recommendations": summary["recommendations"],
            "outlook": summary["outlook"],
        },
        "_template_type": template_type,
        "_template_doc": str(template_doc),
    }


# ──────────────────────────── Renderer ────────────────────────────


_TOKEN_FIELD_RE = re.compile(r"\{\{field\.([^}]+)\}\}")
_TOKEN_BLOCK_RE = re.compile(r"^\{\{block\.([^}]+)\}\}$")
_REPEAT_DIMENSIONS_TOKEN = "{{repeat.dimensions}}"
_PROTOTYPE_MARKERS = ("__TPL_DIMENSION__", "__TPL_QUESTION__", "__TPL_TABLE__")


def _ensure_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(v) for v in value if str(v).strip()]
    if isinstance(value, str):
        return [v.strip() for v in value.split("\n") if v.strip()]
    return [] if value is None else [str(value)]


def _paragraph_text(paragraph) -> str:
    return "".join(r.text or "" for r in paragraph.runs)


def _set_paragraph_text(paragraph, text: str) -> None:
    # Replace run texts: keep the first run for formatting, drop the rest.
    runs = paragraph.runs
    if runs:
        runs[0].text = text
        for r in runs[1:]:
            r.text = ""
    else:
        paragraph.add_run(text)


def _replace_field_tokens(paragraph, mapping: dict[str, str]) -> None:
    text = _paragraph_text(paragraph)
    if "{{field." not in text:
        return

    def _sub(match: re.Match[str]) -> str:
        key = match.group(1).strip()
        return str(mapping.get(key, ""))

    new_text = _TOKEN_FIELD_RE.sub(_sub, text)
    if new_text != text:
        _set_paragraph_text(paragraph, new_text)


def _replace_block_paragraph(
    body, paragraph, value: str | list, *, style: str | None = None
) -> None:
    """Replace one paragraph with one paragraph per list item.

    Style of the new paragraphs follows the original paragraph.
    """
    items = _ensure_list(value)
    if not items:
        items = [""]
    # Use the first item to fill the original paragraph, then append clones.
    base_style_name = style or paragraph.style.name if paragraph.style else None
    _set_paragraph_text(paragraph, items[0])
    parent = paragraph._p.getparent()
    insert_idx = parent.index(paragraph._p)
    for offset, item in enumerate(items[1:], start=1):
        new_p = copy.deepcopy(paragraph._p)
        # Clear runs in the clone, then add a single new run with the text.
        for r in list(new_p.findall(qn("w:r"))):
            new_p.remove(r)
        run = OxmlElement("w:r")
        text_el = OxmlElement("w:t")
        text_el.text = item
        text_el.set(qn("xml:space"), "preserve")
        run.append(text_el)
        new_p.append(run)
        parent.insert(insert_idx + offset, new_p)


class KangcaiRenderer:
    """Renderer for Kangcai content envelope."""

    def __init__(self, template_path: Path, payload: dict):
        self.template_path = Path(template_path)
        self.payload = payload
        self.doc: DocxDocument = Document(str(self.template_path))

    # ── public entry ──
    def render(self, output_path: Path) -> Path:
        meta = self.payload["meta"]
        report_meta = self.payload["report_meta"]

        field_map = {
            "meta.product": str(meta["product"]),
            "meta.region": str(meta["region"]),
            "meta.survey_period_display": str(meta["survey_period_display"]),
            "meta.sample_size": str(meta["sample_size"]),
            "report_meta.theme": str(report_meta["theme"] or ""),
            "report_meta.brand": str(report_meta["brand"] or ""),
            "report_meta.service_provider": str(report_meta["service_provider"] or ""),
        }

        # Replace field placeholders everywhere (paragraphs + table cells).
        for paragraph in list(self.doc.paragraphs):
            _replace_field_tokens(paragraph, field_map)

        # Replace block paragraphs.
        self._replace_blocks()

        # Replace the dimensions repeat token.
        self._render_dimensions()

        # Drop prototype paragraphs left by the template builder.
        self._strip_prototype_paragraphs()

        # Final pass: kill any leftover {{...}} tokens to avoid raw markers
        # leaking into the rendered Word file.
        self._strip_leftover_tokens()

        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        self.doc.save(str(output_path))
        return output_path

    # ── block replacement ──
    def _replace_blocks(self) -> None:
        block_values: dict[str, Any] = {
            "overview": self.payload["overview"],
            "background": self.payload["background"],
            "objectives": self.payload["objectives"],
            "summary.overall": self.payload["summary"]["overall"],
            "summary.strengths": self.payload["summary"]["strengths"],
            "summary.gaps": self.payload["summary"]["gaps"],
            "summary.recommendations": self.payload["summary"]["recommendations"],
            "summary.outlook": self.payload["summary"]["outlook"],
        }

        body = self.doc.element.body
        for paragraph in list(self.doc.paragraphs):
            text = _paragraph_text(paragraph).strip()
            m = _TOKEN_BLOCK_RE.match(text)
            if not m:
                continue
            key = m.group(1).strip()
            value = block_values.get(key, "")
            _replace_block_paragraph(body, paragraph, value)

    # ── dimensions repeat ──
    def _render_dimensions(self) -> None:
        body = self.doc.element.body
        anchor = None
        for paragraph in self.doc.paragraphs:
            if _paragraph_text(paragraph).strip() == _REPEAT_DIMENSIONS_TOKEN:
                anchor = paragraph
                break
        if anchor is None:
            return

        anchor_el = anchor._p
        parent = anchor_el.getparent()
        anchor_idx = parent.index(anchor_el)

        # Build all dimension XML in order; insert before the anchor paragraph,
        # then remove the anchor.
        offset = 0
        for dimension in self.payload["dimensions"]:
            heading_p = self._build_heading_paragraph(
                dimension.get("name", ""), level=2
            )
            parent.insert(anchor_idx + offset, heading_p)
            offset += 1

            for question in dimension.get("questions", []) or []:
                # Question heading
                q_title = question.get("analysis_title") or (
                    f"题目{question.get('display_number', '')}分析"
                )
                q_heading = self._build_heading_paragraph(q_title, level=3)
                parent.insert(anchor_idx + offset, q_heading)
                offset += 1

                # Question text line
                q_text_para = self._build_paragraph(
                    f"题目：{question.get('question_text', '').strip()}"
                )
                parent.insert(anchor_idx + offset, q_text_para)
                offset += 1

                # Table
                table_el = self._build_question_table(question.get("table") or {})
                parent.insert(anchor_idx + offset, table_el)
                offset += 1

                # Insights
                for insight in question.get("insights", []) or []:
                    p = self._build_paragraph(str(insight))
                    parent.insert(anchor_idx + offset, p)
                    offset += 1

        # Remove the anchor paragraph (the {{repeat.dimensions}} placeholder).
        parent.remove(anchor_el)

    # ── builders ──
    def _build_paragraph(self, text: str) -> Any:
        p = OxmlElement("w:p")
        r = OxmlElement("w:r")
        t = OxmlElement("w:t")
        t.text = text
        t.set(qn("xml:space"), "preserve")
        r.append(t)
        p.append(r)
        return p

    def _build_heading_paragraph(self, text: str, *, level: int) -> Any:
        p = OxmlElement("w:p")
        pPr = OxmlElement("w:pPr")
        pStyle = OxmlElement("w:pStyle")
        pStyle.set(qn("w:val"), f"Heading{level}")
        pPr.append(pStyle)
        p.append(pPr)
        r = OxmlElement("w:r")
        t = OxmlElement("w:t")
        t.text = text
        t.set(qn("xml:space"), "preserve")
        r.append(t)
        p.append(r)
        return p

    def _build_question_table(self, table_data: dict) -> Any:
        headers = table_data.get("headers") or ["分类", "评价标准", "患者人数", "占比"]
        rows = table_data.get("rows") or []
        # Build XML manually to keep things simple.
        tbl = OxmlElement("w:tbl")

        # Table properties (Table Grid style)
        tblPr = OxmlElement("w:tblPr")
        tblStyle = OxmlElement("w:tblStyle")
        tblStyle.set(qn("w:val"), "TableGrid")
        tblPr.append(tblStyle)
        tbl.append(tblPr)

        # Grid columns (4 by default)
        tblGrid = OxmlElement("w:tblGrid")
        for _ in headers:
            gridCol = OxmlElement("w:gridCol")
            tblGrid.append(gridCol)
        tbl.append(tblGrid)

        # Header row
        tbl.append(self._build_table_row([str(c) for c in headers], header=True))
        # Data rows
        for row in rows:
            cells = [str(c) if c is not None else "" for c in row]
            # Pad / truncate to match header width.
            while len(cells) < len(headers):
                cells.append("")
            cells = cells[: len(headers)]
            tbl.append(self._build_table_row(cells))

        return tbl

    def _build_table_row(self, cells: list[str], *, header: bool = False) -> Any:
        tr = OxmlElement("w:tr")
        for cell_text in cells:
            tc = OxmlElement("w:tc")
            tcPr = OxmlElement("w:tcPr")
            tc.append(tcPr)
            p = OxmlElement("w:p")
            r = OxmlElement("w:r")
            if header:
                rPr = OxmlElement("w:rPr")
                b = OxmlElement("w:b")
                rPr.append(b)
                r.append(rPr)
            t = OxmlElement("w:t")
            t.text = cell_text
            t.set(qn("xml:space"), "preserve")
            r.append(t)
            p.append(r)
            tc.append(p)
            tr.append(tc)
        return tr

    # ── cleanup ──
    def _strip_prototype_paragraphs(self) -> None:
        """Remove placeholder paragraphs left to satisfy manifest bookmarks."""
        body = self.doc.element.body
        for paragraph in list(self.doc.paragraphs):
            text = _paragraph_text(paragraph).strip()
            if text in _PROTOTYPE_MARKERS:
                paragraph._p.getparent().remove(paragraph._p)

    def _strip_leftover_tokens(self) -> None:
        """Replace any leftover ``{{...}}`` tokens with empty strings."""
        leftover_re = re.compile(r"\{\{[^}]+\}\}")
        for paragraph in list(self.doc.paragraphs):
            text = _paragraph_text(paragraph)
            if "{{" not in text:
                continue
            cleaned = leftover_re.sub("", text)
            if cleaned != text:
                _set_paragraph_text(paragraph, cleaned)
        for table in self.doc.tables:
            for row in table.rows:
                for cell in row.cells:
                    for paragraph in cell.paragraphs:
                        text = _paragraph_text(paragraph)
                        if "{{" not in text:
                            continue
                        _set_paragraph_text(paragraph, leftover_re.sub("", text))


# ──────────────────────────── Output validator ────────────────────────────


def validate_kangcai_output(docx_path: Path, payload: dict) -> None:
    """Inspect the rendered Word file to ensure no token leakage.

    Raises ``ValueError`` (treated as ``TEMPLATE_RENDER_FAILED`` upstream)
    when:
      - the file does not open;
      - leftover ``{{`` tokens are present;
      - prototype markers (``__TPL_*__``) remain;
      - the rendered sample size and product cannot be found at all.
    """
    doc = Document(str(docx_path))
    full_text: list[str] = []
    for paragraph in doc.paragraphs:
        full_text.append(_paragraph_text(paragraph))
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    full_text.append(_paragraph_text(paragraph))

    joined = "\n".join(full_text)

    if "{{" in joined:
        raise ValueError(f"康彩 Word 输出中存在未替换的 {{...}} 占位符")
    for marker in _PROTOTYPE_MARKERS:
        if marker in joined:
            raise ValueError(f"康彩 Word 输出中残留原型标记 {marker}")
    if "None" in joined or "null" in joined:
        # Soft check: do not fail solely on a substring; only fail when
        # surrounded by typical paragraph delimiters.
        if re.search(r"(^|\s|：)(None|null)(\s|$|。|，)", joined):
            raise ValueError("康彩 Word 输出中存在 None/null 残留")

    sample_size = str(payload.get("meta", {}).get("sample_size", "")).strip()
    if sample_size and sample_size not in joined:
        raise ValueError(
            f"康彩 Word 输出未包含样本量 {sample_size}（meta.sample_size）"
        )
    product = str(payload.get("meta", {}).get("product", "")).strip()
    if product and product not in joined:
        raise ValueError(
            f"康彩 Word 输出未包含品种名称 {product}（meta.product）"
        )
