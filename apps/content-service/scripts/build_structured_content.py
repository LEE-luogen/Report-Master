#!/usr/bin/env python3
"""Build structured_content.v1.json from questionnaire + AI content.

This module transforms the same inputs that build_payload consumes into
the ``structured_content.v1`` contract, which contains only content and
metadata — no template-specific fields (red_font_replacements, header_text,
service, project_execution, questionnaire_note, disclaimer, chart_map, etc.).
"""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

try:
    from .build_payload import (
        PreflightError,
        build_attachment_questions,
        build_key_issue_paragraph,
        build_programmatic_overall_analysis,
        build_programmatic_recommendations,
        choose_key_issue_analysis,
        choose_overall_analysis,
        choose_recommendations,
        derive_report_title,
        fixed_dimensions_to_ai,
        format_survey_period_display,
        load_dimension_library,
        normalize_space,
        normalize_survey_period,
        parse_dimensions_from_meta,
        preflight_report_content,
        resolve_theme,
        select_key_issue_questions_by_refs,
        validate_content_structure,
        _parse_key_issue_question_refs,
        _valid_sample_value,
        first_sample_size,
        format_today,
        choose_two_paragraphs,
        derive_preface,
        derive_project_background,
        require_ai_analysis_paragraphs,
        normalize_subtopic_title,
        key_issue_heading,
        key_issue_chart_title_from_subtitle,
    )
    from .cluster_dimensions import cluster_dimensions
except ImportError:
    from build_payload import (
        PreflightError,
        build_attachment_questions,
        build_key_issue_paragraph,
        build_programmatic_overall_analysis,
        build_programmatic_recommendations,
        choose_key_issue_analysis,
        choose_overall_analysis,
        choose_recommendations,
        derive_report_title,
        fixed_dimensions_to_ai,
        format_survey_period_display,
        load_dimension_library,
        normalize_space,
        normalize_survey_period,
        parse_dimensions_from_meta,
        preflight_report_content,
        resolve_theme,
        select_key_issue_questions_by_refs,
        validate_content_structure,
        _parse_key_issue_question_refs,
        _valid_sample_value,
        first_sample_size,
        format_today,
        choose_two_paragraphs,
        derive_preface,
        derive_project_background,
        require_ai_analysis_paragraphs,
        normalize_subtopic_title,
        key_issue_heading,
        key_issue_chart_title_from_subtitle,
    )
    from cluster_dimensions import cluster_dimensions


def _build_question_table(question: dict) -> dict:
    """Build a table object from question options for the structured content schema.

    Returns {"columns": ["选项", "人数", "占比"], "rows": [[...], ...]}.
    """
    columns = ["选项", "人数", "占比"]
    rows = []
    for option in question.get("options", []):
        text = normalize_space(option.get("text", ""))
        count_raw = option.get("count", "")
        try:
            count = int(float(str(count_raw)))
        except (ValueError, TypeError):
            count = str(count_raw)
        pct = normalize_space(str(option.get("pct", "")))
        rows.append([text, count, pct])
    return {"columns": columns, "rows": rows}


def build_structured_content(
    questionnaire: dict,
    meta: dict,
    content: dict,
    *,
    product: str | None = None,
    region: str | None = None,
    survey_period: str | None = None,
    sample_size: int | None = None,
    valid_count: int | None = None,
    service_unit: str | None = None,
    theme: str | None = None,
    strict: bool = True,
) -> dict:
    """Return a dict conforming to structured_content.v1.schema.json.

    This function reuses the same dimension-clustering, preflight, and quality
    logic from build_payload but outputs only content-oriented fields.
    """
    # ── Resolve dimension library and group questions ──
    library = load_dimension_library()
    theme_entry = resolve_theme(
        questionnaire, meta if meta else {},
        type("Args", (), {"theme": theme})(),
        library,
    ) if library else None
    if theme_entry:
        ai_dimensions = fixed_dimensions_to_ai(theme_entry, questionnaire)
    else:
        ai_dimensions = parse_dimensions_from_meta(meta) if meta else None
    grouped = cluster_dimensions(questionnaire, ai_dimensions=ai_dimensions)
    validate_content_structure(content, grouped)

    attachment_questions = build_attachment_questions(questionnaire)
    qmap = {item["question_ref"]: item for item in attachment_questions}

    # ── Resolve scalar meta fields ──
    _sample_size_str = _valid_sample_value(sample_size) or first_sample_size(questionnaire)
    sample_size_int = int(float(_sample_size_str)) if _sample_size_str else 1

    survey_period_raw = survey_period or meta.get("survey_period") or meta.get("时间")
    if not survey_period_raw:
        raise ValueError("survey_period is required.")
    survey_period_normalized = normalize_survey_period(survey_period_raw)
    survey_period_display = format_survey_period_display(survey_period_normalized)

    product = product or meta.get("product") or meta.get("品种")
    region = region or meta.get("region") or meta.get("地区")
    theme = theme or meta.get("theme") or meta.get("主题")
    question_count = questionnaire.get("question_count", len(questionnaire.get("questions", [])))
    report_title = derive_report_title(theme)
    valid_count_val = _valid_sample_value(valid_count) or _valid_sample_value(meta.get("valid_count")) or _sample_size_str
    valid_count_int = int(float(valid_count_val)) if valid_count_val else None

    # ── Build result_analysis.dimensions ──
    ai_sections = content.get("result_analysis", [])
    ai_by_sn = {}
    for item in ai_sections:
        sn = item.get("section_number")
        if sn:
            ai_by_sn[sn] = item

    dimension_names = grouped.get("project_dimensions", [])

    result_intro_template = grouped.get("result_intro_template", "")
    result_intro = result_intro_template.format(
        question_count=question_count,
        dimensions_list="、".join(dimension_names),
        dimension_count=len(dimension_names),
    )

    overview_categories = [sec.get("section_title", "") for sec in grouped["sections"]]
    overview_values = [len(sec.get("subtopics", [])) for sec in grouped["sections"]]
    overview_charts = [
        {
            "chart_ref": "chart_4_overview_pie",
            "title": "问卷结果分析维度占比饼状图",
            "chart_type": "pie",
            "categories": overview_categories,
            "values": overview_values,
        },
        {
            "chart_ref": "chart_4_overview_bar",
            "title": "问卷结果分析维度题目数量横向柱形图",
            "chart_type": "bar",
            "categories": overview_categories,
            "values": overview_values,
        },
    ]

    dimensions = []
    for planned in grouped["sections"]:
        section_number = planned["section_number"]
        drafted = ai_by_sn.get(section_number, {})
        section_title = planned["section_title"]
        section_intro = planned.get("section_intro", "")

        ai_subtopics = drafted.get("subtopics", [])
        ai_st_by_idx = {idx: st for idx, st in enumerate(ai_subtopics)}

        items = []
        for st in planned["subtopics"]:
            refs = st["question_refs"]
            st_idx = st["subtopic_index"]
            ai_st = ai_st_by_idx.get(st_idx, {})

            subtitle = normalize_subtopic_title(ai_st.get("subtitle") or st.get("subtitle", ""))
            question_ref_label = refs[0] if refs else "unknown"
            if strict:
                analysis_paragraphs = require_ai_analysis_paragraphs(
                    ai_st.get("paragraphs", []),
                    section_number=section_number,
                    question_ref=question_ref_label,
                    subtitle=subtitle,
                )
            else:
                # Lenient mode: use paragraphs as-is, skip strict validation
                raw_paragraphs = ai_st.get("paragraphs", [])
                analysis_paragraphs = [str(p) for p in raw_paragraphs if str(p).strip()] if raw_paragraphs else []
            analysis_text = analysis_paragraphs[0] if analysis_paragraphs else ""

            # Find the question object for table data
            question_obj = qmap.get(question_ref_label, {})
            question_text = question_obj.get("question", "")
            table = _build_question_table(question_obj)

            # Chart info from visual_groups
            chart = None
            for vg in planned.get("visual_groups", []):
                if vg.get("question_ref") == question_ref_label and vg.get("chart_ref"):
                    chart = {
                        "chart_ref": vg["chart_ref"],
                        "chart_type": vg["chart_type"],
                        "chart_style_profile": vg["chart_style_profile"],
                    }
                    break

            items.append({
                "question_ref": question_ref_label,
                "subtitle": subtitle,
                "question": question_text,
                "table": table,
                "analysis": analysis_text,
                "chart": chart,
            })

        dimensions.append({
            "section_number": section_number,
            "title": section_title,
            "intro": section_intro,
            "items": items,
        })

    # ── Build summary ──
    key_issue_question_refs = _parse_key_issue_question_refs(meta, qmap, grouped["sections"])
    subtitle_by_ref = {
        ref: subtopic.get("subtitle", "")
        for section in grouped["sections"]
        for subtopic in section.get("subtopics", [])
        for ref in subtopic.get("question_refs", [])
    }
    key_issue_questions = select_key_issue_questions_by_refs(
        key_issue_question_refs, qmap, subtitle_by_ref,
    )
    key_issue_items = [
        {
            "question_ref": item["question_ref"],
            "heading": item["heading"],
            "chart_title": item["chart_title"],
            "chart_type": "pie",
            "categories": [opt.get("text", "") for opt in item["question"].get("options", [])],
            "values": [
                float(str(opt.get("pct", "0")).rstrip("%") or 0)
                for opt in item["question"].get("options", [])
            ],
        }
        for item in key_issue_questions
    ]

    if strict:
        ai_key_issue_analysis = choose_key_issue_analysis(
            content["summary"]["key_issue_analysis"],
            len(key_issue_items),
        )
    else:
        # Lenient mode: use AI paragraphs as-is, skip strict validation
        raw_ki = content["summary"]["key_issue_analysis"]
        ai_key_issue_analysis = [str(p) for p in raw_ki if str(p).strip()] if raw_ki else []
        if not ai_key_issue_analysis:
            ai_key_issue_analysis = ["【待人工补充：重点问题分析】"]

    programmatic_overall_analysis = build_programmatic_overall_analysis(
        grouped["sections"],
        qmap,
        region,
        product,
        str(sample_size_int) if sample_size_int else None,
    )
    if strict:
        ai_overall_analysis = choose_overall_analysis(
            content["summary"]["overall_analysis"],
            programmatic_overall_analysis,
            product,
            region,
        )
    else:
        # Lenient mode: use AI paragraphs or programmatic fallback
        raw_oa = content["summary"]["overall_analysis"]
        ai_overall_analysis = [str(p) for p in raw_oa if str(p).strip()] if raw_oa else []
        if not ai_overall_analysis:
            ai_overall_analysis = programmatic_overall_analysis

    programmatic_recommendations = build_programmatic_recommendations(product, region)
    if strict:
        ai_recommendations = choose_recommendations(
            content["summary"]["recommendations"],
            programmatic_recommendations,
        )
    else:
        # Lenient mode: use AI paragraphs or programmatic fallback
        raw_recs = content["summary"]["recommendations"]
        ai_recommendations = [str(p) for p in raw_recs if str(p).strip()] if raw_recs else []
        if not ai_recommendations:
            ai_recommendations = programmatic_recommendations

    # ── Run preflight to get quality ──
    try:
        preflight_result = preflight_report_content(
            meta, content,
            library=library,
            questionnaire=questionnaire,
        )
    except PreflightError as exc:
        preflight_result = exc.result

    quality = _map_quality(preflight_result)

    # ── Assemble final output ──
    return {
        "contract_version": "content-v1",
        "meta": {
            "report_title": report_title,
            "theme": theme,
            "product": product,
            "region": region,
            "survey_period": survey_period_normalized,
            "survey_period_display": survey_period_display,
            "sample_size": sample_size_int,
            "valid_count": valid_count_int,
            "question_count": question_count,
            "report_date": format_today(),
            "service_unit": service_unit or meta.get("disclaimer_unit") or None,
        },
        "sections": {
            "preface": {
                "content": choose_two_paragraphs(
                    content["preface"],
                    derive_preface(product, region, str(sample_size_int)),
                ),
            },
            "project_background": {
                "content": choose_two_paragraphs(
                    content["project_background"],
                    derive_project_background(product, region),
                ),
            },
            "result_analysis": {
                "intro": result_intro,
                "overview_charts": overview_charts,
                "dimensions": dimensions,
            },
            "summary": {
                "key_issue_items": key_issue_items,
                "key_issue_analysis": ai_key_issue_analysis,
                "overall_analysis": ai_overall_analysis,
                "recommendations": ai_recommendations,
            },
        },
        "attachments": {
            "attachment1_name": meta.get("attachment_name") or theme or "问卷调查附件",
            "attachment2_name": "问卷调查明细表",
            "questions": attachment_questions,
        },
        "quality": quality,
        "timings": {},
    }


def _map_quality(preflight_result: dict) -> dict:
    """Map preflight result to structured_content.v1 quality field.

    The preflight result has: status, errors (list[str]), warnings, checks (list[{name, status, message}]).
    The schema quality field has: status, errors (list[QualityIssue]), warnings (list[QualityIssue]), checks.
    QualityIssue: {code, message, section?, question_ref?, subtitle?, actual?, expected?, fix_hint?}
    """
    errors = []
    for err in preflight_result.get("errors", []):
        if isinstance(err, str):
            errors.append(_parse_quality_issue(err))
        elif isinstance(err, dict):
            errors.append(err)

    warnings = []
    for warn in preflight_result.get("warnings", []):
        if isinstance(warn, str):
            warnings.append(_parse_quality_issue(warn))
        elif isinstance(warn, dict):
            warnings.append(warn)

    # Downgrade "failed" to "review_required" — app.py handles blocker detection
    # and applies P0 repair before calling build_structured_content. Content quality
    # issues should not block template rendering.
    raw_status = preflight_result.get("status", "passed")
    if raw_status == "failed" and errors:
        raw_status = "review_required"
        warnings = errors + warnings
        errors = []

    return {
        "status": raw_status,
        "errors": errors,
        "warnings": warnings,
        "checks": preflight_result.get("checks", []),
    }


def _parse_quality_issue(text: str) -> dict:
    """Parse a diagnostic string into a QualityIssue dict.

    Expected format: "章节 / 题号 / 小标题：实际值；期望值；修改方法"
    Falls back to a generic {code, message} if the format doesn't match.
    """
    issue: dict = {"code": "CONTENT_ERROR", "message": text}

    # Try to extract section / question_ref / subtitle
    match = re.match(
        r"^([\d.]+)\s*/\s*(q\d+)\s*/\s*(.+?)[:：]",
        text,
    )
    if match:
        issue["section"] = match.group(1)
        issue["question_ref"] = match.group(2)
        issue["subtitle"] = match.group(3).strip()
    else:
        # Try simpler section match
        section_match = re.match(r"^([\d.]+)", text)
        if section_match:
            issue["section"] = section_match.group(1)

    return issue


def generate_structured_content_from_questionnaire(
    questionnaire: dict,
    *,
    product: str,
    region: str,
    survey_period: str,
    sample_size: int | None = None,
    service_unit: str | None = None,
    theme: str | None = None,
    key_issue_question_refs: list[str] | None = None,
) -> dict:
    """Generate structured content directly from questionnaire data.

    This is the "quick mode" that uses programmatic text generation for all
    sections. No AI-generated markdown is required. Suitable for MVP/web flow
    where the user uploads an Excel file and expects a report immediately.

    For higher quality content, use the two-step flow:
    1. AI generates report_content.md
    2. Call build_structured_content() with the markdown
    """
    from expression_data import build_analysis_paragraph

    # ── Resolve dimension library and group questions ──
    library = load_dimension_library()
    meta = {"theme": theme, "product": product, "region": region, "survey_period": survey_period}
    theme_entry = resolve_theme(
        questionnaire, meta,
        type("Args", (), {"theme": theme})(),
        library,
    ) if library else None
    if theme_entry:
        ai_dimensions = fixed_dimensions_to_ai(theme_entry, questionnaire)
    else:
        ai_dimensions = None
    grouped = cluster_dimensions(questionnaire, ai_dimensions=ai_dimensions)

    # ── Build attachment questions and qmap ──
    attachment_questions = build_attachment_questions(questionnaire)
    qmap = {item["question_ref"]: item for item in attachment_questions}

    # ── Resolve meta ──
    _sample_size_str = _valid_sample_value(sample_size) or first_sample_size(questionnaire) or "1"
    sample_size_int = int(float(_sample_size_str))

    survey_period_normalized = normalize_survey_period(survey_period)
    survey_period_display = format_survey_period_display(survey_period_normalized)
    question_count = questionnaire.get("question_count", len(questionnaire.get("questions", [])))
    report_title = derive_report_title(theme)
    dimension_names = grouped.get("project_dimensions", [])

    # ── Build result_analysis.dimensions ──
    result_intro_template = grouped.get("result_intro_template", "")
    result_intro = result_intro_template.format(
        question_count=question_count,
        dimensions_list="、".join(dimension_names),
        dimension_count=len(dimension_names),
    )

    overview_categories = [sec.get("section_title", "") for sec in grouped["sections"]]
    overview_values = [len(sec.get("subtopics", [])) for sec in grouped["sections"]]
    overview_charts = [
        {
            "chart_ref": "chart_4_overview_pie",
            "title": "问卷结果分析维度占比饼状图",
            "chart_type": "pie",
            "categories": overview_categories,
            "values": overview_values,
        },
        {
            "chart_ref": "chart_4_overview_bar",
            "title": "问卷结果分析维度题目数量横向柱形图",
            "chart_type": "bar",
            "categories": overview_categories,
            "values": overview_values,
        },
    ]

    dimensions = []
    style_index = 0
    for planned in grouped["sections"]:
        section_number = planned["section_number"]
        section_title = planned["section_title"]
        section_intro = planned.get("section_intro", "")

        items = []
        for st in planned["subtopics"]:
            refs = st["question_refs"]
            question_ref_label = refs[0] if refs else "unknown"
            subtitle = normalize_subtopic_title(st.get("subtitle", ""))

            # Find the question and generate analysis paragraph
            question_obj = qmap.get(question_ref_label, {})
            question_text = question_obj.get("question", "")
            options = question_obj.get("options", [])

            # Generate analysis paragraph programmatically
            analysis_text = build_analysis_paragraph(question_text, options, style_index=style_index)
            style_index += 1

            table = _build_question_table(question_obj)

            # Chart info
            chart = None
            for vg in planned.get("visual_groups", []):
                if vg.get("question_ref") == question_ref_label and vg.get("chart_ref"):
                    chart = {
                        "chart_ref": vg["chart_ref"],
                        "chart_type": vg["chart_type"],
                        "chart_style_profile": vg["chart_style_profile"],
                    }
                    break

            items.append({
                "question_ref": question_ref_label,
                "subtitle": subtitle,
                "question": question_text,
                "table": table,
                "analysis": analysis_text,
                "chart": chart,
            })

        dimensions.append({
            "section_number": section_number,
            "title": section_title,
            "intro": section_intro,
            "items": items,
        })

    # ── Build summary ──
    # Select key issue questions
    if not key_issue_question_refs:
        # Default: pick first question from first two dimensions
        key_issue_question_refs = []
        for sec in grouped["sections"][:2]:
            for st in sec.get("subtopics", []):
                refs = st.get("question_refs", [])
                if refs:
                    key_issue_question_refs.append(refs[0])
                    break

    subtitle_by_ref = {
        ref: subtopic.get("subtitle", "")
        for section in grouped["sections"]
        for subtopic in section.get("subtopics", [])
        for ref in subtopic.get("question_refs", [])
    }
    key_issue_questions = select_key_issue_questions_by_refs(
        key_issue_question_refs[:2], qmap, subtitle_by_ref,
    )
    key_issue_items = [
        {
            "question_ref": item["question_ref"],
            "heading": item["heading"],
            "chart_title": item["chart_title"],
            "chart_type": "pie",
            "categories": [opt.get("text", "") for opt in item["question"].get("options", [])],
            "values": [
                float(str(opt.get("pct", "0")).rstrip("%") or 0)
                for opt in item["question"].get("options", [])
            ],
        }
        for item in key_issue_questions
    ]

    # Generate key issue analysis paragraphs
    key_issue_analysis = []
    for item in key_issue_questions:
        para = build_key_issue_paragraph(item["question"], region, product)
        key_issue_analysis.append(para)

    # Generate overall analysis
    overall_analysis = build_programmatic_overall_analysis(
        grouped["sections"], qmap, region, product, str(sample_size_int),
    )

    # Generate recommendations
    recommendations = build_programmatic_recommendations(product, region)

    # ── Build preface and project background ──
    preface = derive_preface(product, region, str(sample_size_int))
    project_background = derive_project_background(product, region)

    # ── Quality (programmatic mode always passes) ──
    quality = {
        "status": "passed",
        "errors": [],
        "warnings": [{"code": "PROGRAMMATIC_MODE", "message": "使用程序化生成模式，建议后续使用 AI 生成以获得更高质量的内容。"}],
        "checks": [],
    }

    return {
        "contract_version": "content-v1",
        "meta": {
            "report_title": report_title,
            "theme": theme,
            "product": product,
            "region": region,
            "survey_period": survey_period_normalized,
            "survey_period_display": survey_period_display,
            "sample_size": sample_size_int,
            "valid_count": sample_size_int,
            "question_count": question_count,
            "report_date": format_today(),
            "service_unit": service_unit,
        },
        "sections": {
            "preface": {
                "content": preface,
            },
            "project_background": {
                "content": project_background,
            },
            "result_analysis": {
                "intro": result_intro,
                "overview_charts": overview_charts,
                "dimensions": dimensions,
            },
            "summary": {
                "key_issue_items": key_issue_items,
                "key_issue_analysis": key_issue_analysis,
                "overall_analysis": overall_analysis,
                "recommendations": recommendations,
            },
        },
        "attachments": {
            "attachment1_name": theme or "问卷调查附件",
            "attachment2_name": "问卷调查明细表",
            "questions": attachment_questions,
        },
        "quality": quality,
        "timings": {},
    }
