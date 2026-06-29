"""content-v1 → legacy payload bridge.

template-service 复用既有 render_from_template.py 渲染逻辑，因此需要把
content-service 产出的 structured_content.v1.json 映射为模板渲染所需的 payload 形状。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any


_ILLEGAL_TEXT = {"none", "nan", "null", "undefined"}


def _require_non_empty_str(value: Any, *, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"required field missing or empty: {field}")
    lowered = value.strip().lower()
    if lowered in _ILLEGAL_TEXT:
        raise ValueError(f"required field has illegal value: {field}={value!r}")
    return value.strip()


def _require_int(value: Any, *, field: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"required field has invalid int value: {field}={value!r}")
    if isinstance(value, int):
        if value <= 0:
            raise ValueError(f"required field must be > 0: {field}={value!r}")
        return value
    raise ValueError(f"required field missing or invalid: {field}")


def _sample_int(value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except Exception:
        return None
    if number <= 0:
        return None
    return int(number)


def build_settlement(sample_size: Any) -> dict:
    sample_count = _sample_int(sample_size) or 0
    sample_unit_price = 100
    report_unit_price = 30000
    report_count = 1
    sample_amount = sample_count * sample_unit_price
    report_amount = report_unit_price * report_count
    return {
        "sample_unit_price": sample_unit_price,
        "sample_count": sample_count,
        "sample_amount": sample_amount,
        "report_unit_price": report_unit_price,
        "report_count": report_count,
        "report_amount": report_amount,
        "total_amount": sample_amount + report_amount,
    }


def build_project_execution(
    region: str,
    sample_size: Any,
    survey_period_display: str,
    question_count: int,
    project_dimensions: list[str],
) -> dict:
    dimensions_text = "、".join(project_dimensions)
    lines = [
        f"项目工具：调查问卷，{question_count}道选择题。其内容涵盖{dimensions_text}{len(project_dimensions)}大维度，全面覆盖患者用药全流程关键节点。",
        f"样本采集范围：{region}",
        f"样本采集数量：本次共收集筛选到有效问卷{sample_size if sample_size else '问卷未提供'}份。",
        f"样本采集时间：{survey_period_display}",
    ]
    return {"lines": lines}


def build_questionnaire_note(question_count: int) -> dict:
    intro = "为提升数据可比性与分析结果的科学性，本研究采用以下标准化统计处理方法对原始问卷数据进行系统规整："
    items = [
        "1．数据清洗：剔除无效作答、空白选项及关键信息缺失数据，保障分析数据集的完整性与可靠性。",
        "2．数据转换：按照问卷分析需求对原始选项、样本量和占比进行统一格式化处理，使其适配后续统计逻辑。",
        "3．数据聚合：根据题目主题和分析维度对数据进行归类整合，形成结构化分析单元，降低交叉解读难度。",
        "4．数据可视化：针对重点问题配置结果表格与对应图表，以直观呈现样本分布特征及不同选项之间的差异。",
    ]
    closing = f"通过上述标准化数据处理流程，可在{question_count}道题目的分析中有效强化不同维度数据间的可比性，确保研究结论具备更好的客观性与可信度。"
    return {"intro": intro, "items": items, "closing": closing}


def _option_code(index: int) -> str:
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    if 0 <= index < len(alphabet):
        return alphabet[index]
    return str(index + 1)


def _table_rows_to_options(table: dict, *, field: str) -> list[dict]:
    columns = table.get("columns")
    rows = table.get("rows")
    if not isinstance(columns, list) or not isinstance(rows, list):
        raise ValueError(f"invalid table structure: {field}")
    if len(columns) < 3:
        raise ValueError(f"table columns must have at least 3 fields: {field}")
    if columns[:3] != ["选项", "人数", "占比"]:
        raise ValueError(f"table columns must start with ['选项','人数','占比']: {field}")

    options: list[dict] = []
    for idx, row in enumerate(rows):
        if not isinstance(row, list) or len(row) < 3:
            raise ValueError(f"table row must have at least 3 cells: {field}[{idx}]")
        text = str(row[0]).strip()
        count = row[1]
        pct = str(row[2]).strip()
        if not text:
            raise ValueError(f"table option text missing: {field}[{idx}][0]")
        options.append(
            {
                "code": _option_code(idx),
                "text": text,
                "count": count,
                "pct": pct,
            }
        )
    if not options:
        raise ValueError(f"table rows must not be empty: {field}")
    return options


@dataclass(frozen=True)
class BridgeInput:
    content_v1: dict
    template_type: str
    template_doc: Path


def build_legacy_payload(source: BridgeInput) -> dict:
    content = source.content_v1
    meta = content.get("meta", {})
    if not isinstance(meta, dict):
        raise ValueError("content_v1.meta must be an object")

    report_title = _require_non_empty_str(meta.get("report_title"), field="meta.report_title")
    product = _require_non_empty_str(meta.get("product"), field="meta.product")
    region = _require_non_empty_str(meta.get("region"), field="meta.region")
    survey_period_display = _require_non_empty_str(
        meta.get("survey_period_display"),
        field="meta.survey_period_display",
    )
    sample_size = _require_int(meta.get("sample_size"), field="meta.sample_size")
    question_count = _require_int(meta.get("question_count"), field="meta.question_count")
    report_date = _require_non_empty_str(meta.get("report_date"), field="meta.report_date")
    service_unit = _require_non_empty_str(meta.get("service_unit"), field="meta.service_unit")

    sections = content.get("sections", {})
    if not isinstance(sections, dict):
        raise ValueError("content_v1.sections must be an object")

    preface = sections.get("preface", {}).get("content", [])
    project_background = sections.get("project_background", {}).get("content", [])
    if not isinstance(preface, list) or not preface:
        raise ValueError("sections.preface.content must be a non-empty list")
    if not isinstance(project_background, list) or not project_background:
        raise ValueError("sections.project_background.content must be a non-empty list")

    ra = sections.get("result_analysis", {})
    if not isinstance(ra, dict):
        raise ValueError("sections.result_analysis must be an object")

    ra_intro = ra.get("intro", "")
    if not isinstance(ra_intro, str):
        raise ValueError("sections.result_analysis.intro must be a string")
    overview_charts = ra.get("overview_charts", [])
    if not isinstance(overview_charts, list) or len(overview_charts) != 2:
        raise ValueError("sections.result_analysis.overview_charts must contain exactly 2 charts")

    legacy_overview_charts: list[dict] = []
    for idx, chart in enumerate(overview_charts):
        if not isinstance(chart, dict):
            raise ValueError(f"overview_charts[{idx}] must be an object")
        legacy_overview_charts.append(
            {
                "chart_ref": _require_non_empty_str(chart.get("chart_ref"), field=f"overview_charts[{idx}].chart_ref"),
                "title": _require_non_empty_str(chart.get("title"), field=f"overview_charts[{idx}].title"),
                "chart_type": _require_non_empty_str(chart.get("chart_type"), field=f"overview_charts[{idx}].chart_type"),
                "render_mode": "image",
                "categories": chart.get("categories", []),
                "values": chart.get("values", []),
            }
        )

    dimensions = ra.get("dimensions", [])
    if not isinstance(dimensions, list) or not dimensions:
        raise ValueError("sections.result_analysis.dimensions must be a non-empty list")

    legacy_sections: list[dict] = []
    for dim_idx, dim in enumerate(dimensions):
        if not isinstance(dim, dict):
            raise ValueError(f"dimensions[{dim_idx}] must be an object")
        section_number = _require_non_empty_str(dim.get("section_number"), field=f"dimensions[{dim_idx}].section_number")
        title = _require_non_empty_str(dim.get("title"), field=f"dimensions[{dim_idx}].title")
        dim_intro = dim.get("intro", "")
        if not isinstance(dim_intro, str):
            raise ValueError(f"dimensions[{dim_idx}].intro must be a string")
        items = dim.get("items", [])
        if not isinstance(items, list) or not items:
            raise ValueError(f"dimensions[{dim_idx}].items must be a non-empty list")

        subtopics: list[dict] = []
        visual_groups: list[dict] = []
        for item_idx, item in enumerate(items):
            if not isinstance(item, dict):
                raise ValueError(f"dimensions[{dim_idx}].items[{item_idx}] must be an object")
            qref = _require_non_empty_str(item.get("question_ref"), field=f"dimensions[{dim_idx}].items[{item_idx}].question_ref")
            subtitle = _require_non_empty_str(item.get("subtitle"), field=f"dimensions[{dim_idx}].items[{item_idx}].subtitle")
            question = _require_non_empty_str(item.get("question"), field=f"dimensions[{dim_idx}].items[{item_idx}].question")
            analysis = _require_non_empty_str(item.get("analysis"), field=f"dimensions[{dim_idx}].items[{item_idx}].analysis")
            table = item.get("table", {})
            if not isinstance(table, dict):
                raise ValueError(f"dimensions[{dim_idx}].items[{item_idx}].table must be an object")
            options = _table_rows_to_options(table, field=f"dimensions[{dim_idx}].items[{item_idx}].table")
            visual_groups.append(
                {
                    "question_ref": qref,
                    "table_data": {
                        "question_ref": qref,
                        "question": question,
                        "options": options,
                    },
                }
            )
            subtopics.append(
                {
                    "subtitle": subtitle,
                    "question_refs": [qref],
                    "paragraphs": [analysis],
                }
            )

        legacy_sections.append(
            {
                "section_number": section_number,
                "section_title": title,
                "section_intro": [dim_intro] if dim_intro.strip() else [],
                "visual_groups": visual_groups,
                "subtopics": subtopics,
            }
        )

    summary = sections.get("summary", {})
    if not isinstance(summary, dict):
        raise ValueError("sections.summary must be an object")
    key_issue_items = summary.get("key_issue_items", [])
    key_issue_analysis = summary.get("key_issue_analysis", [])
    if not isinstance(key_issue_items, list) or len(key_issue_items) != 2:
        raise ValueError("sections.summary.key_issue_items must contain exactly 2 items")
    if not isinstance(key_issue_analysis, list) or len(key_issue_analysis) != 2:
        raise ValueError("sections.summary.key_issue_analysis must contain exactly 2 paragraphs")

    legacy_key_issue_items: list[dict] = []
    for idx, item in enumerate(key_issue_items):
        if not isinstance(item, dict):
            raise ValueError(f"key_issue_items[{idx}] must be an object")
        legacy_key_issue_items.append(
            {
                "question_ref": _require_non_empty_str(item.get("question_ref"), field=f"key_issue_items[{idx}].question_ref"),
                "heading": _require_non_empty_str(item.get("heading"), field=f"key_issue_items[{idx}].heading"),
                "chart_title": _require_non_empty_str(item.get("chart_title"), field=f"key_issue_items[{idx}].chart_title"),
                "chart_type": _require_non_empty_str(item.get("chart_type"), field=f"key_issue_items[{idx}].chart_type"),
                "paragraph": _require_non_empty_str(key_issue_analysis[idx], field=f"key_issue_analysis[{idx}]"),
                "categories": item.get("categories", []),
                "values": item.get("values", []),
            }
        )

    overall_analysis = summary.get("overall_analysis", [])
    recommendations = summary.get("recommendations", [])
    if not isinstance(overall_analysis, list) or not overall_analysis:
        raise ValueError("sections.summary.overall_analysis must be a non-empty list")
    if not isinstance(recommendations, list) or not recommendations:
        raise ValueError("sections.summary.recommendations must be a non-empty list")

    attachments = content.get("attachments", {})
    if attachments is None:
        attachments = {}
    if not isinstance(attachments, dict):
        raise ValueError("content_v1.attachments must be an object")

    attachment1_name = str(attachments.get("attachment1_name") or "问卷调查附件")
    attachment2_name = str(attachments.get("attachment2_name") or "问卷调查明细表")
    attachment_questions = attachments.get("questions", [])
    if not isinstance(attachment_questions, list) or not attachment_questions:
        raise ValueError("content_v1.attachments.questions must be a non-empty list")

    legacy_attachment_questions: list[dict] = []
    for idx, q in enumerate(attachment_questions):
        if not isinstance(q, dict):
            raise ValueError(f"attachments.questions[{idx}] must be an object")
        qref = _require_non_empty_str(q.get("question_ref"), field=f"attachments.questions[{idx}].question_ref")
        question = _require_non_empty_str(q.get("question"), field=f"attachments.questions[{idx}].question")
        options = q.get("options", [])
        if not isinstance(options, list) or not options:
            raise ValueError(f"attachments.questions[{idx}].options must be a non-empty list")
        legacy_options: list[dict] = []
        for opt_idx, opt in enumerate(options):
            if not isinstance(opt, dict):
                raise ValueError(f"attachments.questions[{idx}].options[{opt_idx}] must be an object")
            legacy_options.append(
                {
                    "code": _require_non_empty_str(opt.get("code"), field=f"attachments.questions[{idx}].options[{opt_idx}].code"),
                    "text": _require_non_empty_str(opt.get("text"), field=f"attachments.questions[{idx}].options[{opt_idx}].text"),
                    "count": opt.get("count"),
                    "pct": str(opt.get("pct") or "").strip(),
                }
            )
        legacy_attachment_questions.append(
            {
                "question_ref": qref,
                "question": question,
                "options": legacy_options,
            }
        )

    disclaimer_items = [
        "（1）本次调研项目以随机选取对象进行面对面调研，本次调研只对本次样本数据负责。",
        f"（2）承接单位调研项目，是针对{product}这一品种调研，并非指定厂家指定品种。",
        "（3）本次调研只针对调研区域数据负责，不代表全国调研数据。",
    ]

    project_dimension_titles = [sec.get("section_title", "") for sec in legacy_sections if sec.get("section_title")]
    project_execution = build_project_execution(
        region=region,
        sample_size=sample_size,
        survey_period_display=survey_period_display,
        question_count=question_count,
        project_dimensions=project_dimension_titles,
    )

    return {
        "meta": {
            "product": product,
            "region": region,
            "survey_period_display": survey_period_display,
            "sample_size": sample_size,
            "template_type": source.template_type,
            "template_doc": str(source.template_doc),
        },
        "header_text": report_title,
        "report_title": report_title,
        "service": {
            "unit": service_unit,
            "date": report_date,
            "settlement": build_settlement(sample_size),
        },
        "preface": [str(item).strip() for item in preface if str(item).strip()],
        "project_background": [str(item).strip() for item in project_background if str(item).strip()],
        "project_execution": project_execution,
        "questionnaire_note": build_questionnaire_note(question_count),
        "result_analysis": {
            "intro": [ra_intro.strip()] if ra_intro.strip() else [],
            "overview_charts": legacy_overview_charts,
            "sections": legacy_sections,
        },
        "summary": {
            "key_issue_items": legacy_key_issue_items,
            "overall_analysis": [str(p).strip() for p in overall_analysis if str(p).strip()],
            "recommendations": [str(p).strip() for p in recommendations if str(p).strip()],
        },
        "attachments": {
            "attachment1_name": attachment1_name,
            "attachment1_questions": legacy_attachment_questions,
            "attachment2_name": attachment2_name,
        },
        "disclaimer": {
            "title": "免责申明",
            "items": disclaimer_items,
            "unit": service_unit,
            "date": report_date,
        },
    }

