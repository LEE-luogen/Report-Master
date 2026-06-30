"""Build the Kangcai template docx.

The template is intentionally simple: it relies on token placeholders
that the ``KangcaiRenderer`` replaces wholesale.

Placeholder grammar:
  - ``{{field.<path>}}`` — replaced by a single string within the run.
  - ``{{block.<path>}}`` — the entire paragraph is replaced by one or
    more paragraphs (one per list item, or one for a single string).
  - ``{{repeat.dimensions}}`` — the entire paragraph is replaced by the
    rendered dimension blocks (headings + tables + insights).

The bookmarks declared in ``manifest.json`` (``tpl_dimensions``,
``tpl_dimension_block``, ``tpl_question_block``, ``tpl_table_block``)
are kept here only to satisfy ``required_singletons`` in the manifest —
the renderer relies on token replacement, not on bookmark cloning.
"""
from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "templates" / "kangcai" / "template.docx"


def _bookmark_paragraph(paragraph, bookmark_name: str, bookmark_id: str) -> None:
    """Wrap the paragraph contents with bookmark start/end markers."""
    start = OxmlElement("w:bookmarkStart")
    start.set(qn("w:id"), bookmark_id)
    start.set(qn("w:name"), bookmark_name)
    paragraph._p.insert(0, start)

    end = OxmlElement("w:bookmarkEnd")
    end.set(qn("w:id"), bookmark_id)
    paragraph._p.append(end)


def main() -> None:
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)

    doc = Document()

    # ── Cover / metadata fields ──
    doc.add_heading("{{field.meta.product}}患者问卷调研报告", level=0)
    doc.add_paragraph("主题：{{field.report_meta.theme}}")
    doc.add_paragraph("品牌：{{field.report_meta.brand}}")
    doc.add_paragraph("服务方：{{field.report_meta.service_provider}}")
    doc.add_paragraph("品种：{{field.meta.product}}")
    doc.add_paragraph("地区：{{field.meta.region}}")
    doc.add_paragraph("调研时间：{{field.meta.survey_period_display}}")
    doc.add_paragraph("有效样本：{{field.meta.sample_size}}")

    # ── 一、前言 ──
    doc.add_heading("一、前言", level=1)
    doc.add_paragraph("{{block.overview}}")

    # ── 二、项目背景 ──
    doc.add_heading("二、项目背景", level=1)
    doc.add_paragraph("{{block.background}}")

    # ── 三、调研目标 ──
    doc.add_heading("三、调研目标", level=1)
    doc.add_paragraph("{{block.objectives}}")

    # ── 四、问卷结果分析（repeat） ──
    doc.add_heading("四、问卷结果分析", level=1)
    p_repeat = doc.add_paragraph("{{repeat.dimensions}}")
    _bookmark_paragraph(p_repeat, "tpl_dimensions", "10")

    # Manifest demands these prototype bookmarks exist. We satisfy that
    # by adding short placeholder paragraphs and bookmarking them. The
    # renderer removes them before saving.
    p_dim = doc.add_paragraph("__TPL_DIMENSION__")
    _bookmark_paragraph(p_dim, "tpl_dimension_block", "20")
    p_q = doc.add_paragraph("__TPL_QUESTION__")
    _bookmark_paragraph(p_q, "tpl_question_block", "30")
    p_t = doc.add_paragraph("__TPL_TABLE__")
    _bookmark_paragraph(p_t, "tpl_table_block", "40")

    # ── 五、调研结果总结 ──
    doc.add_heading("五、调研结果总结", level=1)
    doc.add_paragraph("总体评价")
    doc.add_paragraph("{{block.summary.overall}}")
    doc.add_paragraph("优势亮点")
    doc.add_paragraph("{{block.summary.strengths}}")
    doc.add_paragraph("不足与改进")
    doc.add_paragraph("{{block.summary.gaps}}")
    doc.add_paragraph("建议措施")
    doc.add_paragraph("{{block.summary.recommendations}}")
    doc.add_paragraph("未来展望")
    doc.add_paragraph("{{block.summary.outlook}}")

    doc.save(str(OUTPUT))
    print(f"Saved Kangcai template to {OUTPUT}")


if __name__ == "__main__":
    main()
