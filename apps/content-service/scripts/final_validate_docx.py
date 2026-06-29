#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZipFile

from docx import Document

try:
    from .build_payload import prose_quality_issues
    from .expression_data import (
        BOILERPLATE_PATTERNS,
        LETTER_OPTION_PATTERNS,
        MAX_ANALYSIS_CHARS,
        MIN_ANALYSIS_CHARS,
        SUGGESTION_PATTERNS,
        count_cleaned_chars,
    )
except ImportError:
    from build_payload import prose_quality_issues
    from expression_data import (
        BOILERPLATE_PATTERNS,
        LETTER_OPTION_PATTERNS,
        MAX_ANALYSIS_CHARS,
        MIN_ANALYSIS_CHARS,
        SUGGESTION_PATTERNS,
        count_cleaned_chars,
    )


EXPECTED_FONT = "宋体"

# DOCX-specific degraded wording — these phrases mean an earlier programmatic
# fallback leaked into the final document. They're separate from the 4.x
# preflight forbidden lists because they're a post-render regression guard,
# not a content-quality rule.
DEGRADED_WORDING_PATTERNS = [
    r"当前题目",
    r"尾部反馈",
    r"当前反馈",
    r"该题目",
]

# Single source of truth: reuse the same forbidden-pattern groups the 4.x
# preflight uses, then add the DOCX-only degraded wording set. NEVER inline a
# fresh `\b[ABCD]\.` here — B1 already established that \b under-matches on
# Chinese-adjacent input. expression_data uses (?<![A-Za-z])[ABCD]\.
FORBIDDEN_ANALYSIS_PATTERNS = (
    LETTER_OPTION_PATTERNS
    + SUGGESTION_PATTERNS
    + BOILERPLATE_PATTERNS
    + DEGRADED_WORDING_PATTERNS
)

NUMERIC_PERCENT_PATTERN = r"\d+(?:\.\d+)?[%％]"


class FinalValidationError(ValueError):
    pass


def _clean_text(text: str) -> str:
    return re.sub(r"[\s\u200b]+", "", str(text or ""))


def _visible_paragraph_texts(doc: Document) -> list[str]:
    return [paragraph.text.strip() for paragraph in doc.paragraphs if paragraph.text.strip()]


def _find_text_index(texts: list[str], target: str, start: int = 0) -> int:
    for index in range(start, len(texts)):
        if texts[index] == target:
            return index
    raise FinalValidationError(f"Missing required paragraph: {target}")


def _find_text_prefix_index(texts: list[str], prefix: str, start: int = 0) -> int:
    for index in range(start, len(texts)):
        if texts[index].startswith(prefix):
            return index
    raise FinalValidationError(f"Missing required paragraph prefix: {prefix}")

def _section_heading_text(section: dict) -> str:
    return f"{section.get('section_number', '').strip()} {section.get('section_title', '').strip()}".strip()


def _subtopic_heading_text(index: int, subtopic: dict) -> str:
    return f"（{index}） {subtopic.get('subtitle', '').strip()}".strip()



def _validate_result_sections(texts: list[str], payload: dict) -> None:
    result_start = _find_text_index(texts, "问卷结果分析")
    try:
        result_end = _find_text_index(texts, "调研结果", result_start + 1)
    except FinalValidationError:
        result_end = _find_text_index(texts, "5.1问卷重点问题分析", result_start + 1)

    expected_section_count = len(payload.get("result_analysis", {}).get("sections", []))
    actual = [
        text
        for text in texts[result_start + 1:result_end]
        if re.match(r"^4\.\d+\S*", text)
    ]
    if len(actual) != expected_section_count:
        raise FinalValidationError(
            f"Result-analysis section count mismatch. expected={expected_section_count}, actual={len(actual)}"
        )
    expected = [
        _section_heading_text(section)
        for section in payload["result_analysis"]["sections"]
    ]
    if actual != expected:
        raise FinalValidationError(f"Result-analysis section headings mismatch. expected={expected}, actual={actual}")


def _validate_analysis_paragraphs(texts: list[str], payload: dict) -> None:
    result_start = _find_text_index(texts, "问卷结果分析")
    result_end = _find_text_index(texts, "调研结果", result_start + 1)
    for text in texts[result_start + 1:result_end]:
        for pattern in FORBIDDEN_ANALYSIS_PATTERNS:
            if re.search(pattern, text):
                if pattern in DEGRADED_WORDING_PATTERNS:
                    raise FinalValidationError("Forbidden degraded analysis wording in result-analysis section.")
                raise FinalValidationError("Forbidden old-style analysis text in result-analysis section.")
        if 200 <= len(text) <= 350 and not re.search(NUMERIC_PERCENT_PATTERN, text):
            raise FinalValidationError("Analysis paragraph lacks numeric percentage in result-analysis section.")

    for section in payload["result_analysis"]["sections"]:
        for subtopic in section.get("subtopics", []):
            for paragraph in subtopic.get("paragraphs", []):
                if paragraph not in texts:
                    raise FinalValidationError(f"Missing result-analysis paragraph for subtitle: {subtopic.get('subtitle', '')}")
                for pattern in FORBIDDEN_ANALYSIS_PATTERNS:
                    if re.search(pattern, paragraph):
                        if pattern in DEGRADED_WORDING_PATTERNS:
                            raise FinalValidationError(f"Forbidden degraded analysis wording after subtitle: {subtopic.get('subtitle', '')}")
                        raise FinalValidationError(f"Forbidden old-style analysis text after subtitle: {subtopic.get('subtitle', '')}")
                if not re.search(NUMERIC_PERCENT_PATTERN, paragraph):
                    raise FinalValidationError(f"Analysis paragraph lacks numeric percentage after subtitle: {subtopic.get('subtitle', '')}")
                if count_cleaned_chars(paragraph) < MIN_ANALYSIS_CHARS or count_cleaned_chars(paragraph) > MAX_ANALYSIS_CHARS:
                    raise FinalValidationError(f"Analysis paragraph length invalid after subtitle: {subtopic.get('subtitle', '')}")
                quality_issues = prose_quality_issues(paragraph)
                if quality_issues:
                    raise FinalValidationError(
                        f"Analysis prose quality invalid after subtitle: {subtopic.get('subtitle', '')}: "
                        + "；".join(quality_issues)
                    )


def _analysis_opening(text: str) -> str:
    normalized = str(text or "").strip()
    match = re.match(r"^([^，。；;,.]{2,32})[，。；;,.]", normalized)
    if match:
        return match.group(1)
    return normalized[:16]


def _validate_analysis_opening_diversity(payload: dict) -> None:
    paragraphs = [
        paragraph
        for section in payload.get("result_analysis", {}).get("sections", [])
        for subtopic in section.get("subtopics", [])
        for paragraph in subtopic.get("paragraphs", [])
        if str(paragraph or "").strip()
    ]
    if len(paragraphs) < 4:
        return

    openings = [_analysis_opening(paragraph) for paragraph in paragraphs]
    if all(paragraph.startswith("从当前题目反馈分布看") for paragraph in paragraphs):
        raise FinalValidationError("Result-analysis paragraphs reuse the same legacy opening phrase.")

    max_count = max(openings.count(opening) for opening in set(openings))
    if max_count / len(openings) > 0.5:
        raise FinalValidationError("Result-analysis paragraph openings are too repetitive.")


def _attachment_question_text(display_index: int, question_text: str) -> str:
    cleaned = re.sub(r"^\s*\d+\s*[\.．、]\s*", "", str(question_text).strip())
    return f"（{display_index}） {cleaned}"


def _validate_attachment1(texts: list[str], payload: dict) -> None:
    attachment_name = payload.get("attachments", {}).get("attachment1_name", "问卷调查附件")
    expected_heading = f"附件1：{attachment_name}"
    start = next((i for i, text in enumerate(texts) if text.startswith("附件1：")), None)
    if start is None:
        raise FinalValidationError("Missing attachment 1 heading.")
    if texts[start] != expected_heading:
        raise FinalValidationError(f"Attachment 1 heading mismatch. expected={expected_heading}, actual={texts[start]}")
    end = _find_text_index(texts, "附件2：问卷调查明细表", start + 1)
    body = texts[start + 1:end]
    if any(re.match(r"^\d+[\.．、]", text) for text in body):
        raise FinalValidationError("Attachment 1 contains raw numeric question prefixes.")

    position = 0
    for display_index, question in enumerate(payload["attachments"]["attachment1_questions"], start=1):
        expected_question = _attachment_question_text(display_index, question.get("question", ""))
        if position >= len(body) or body[position] != expected_question:
            raise FinalValidationError(f"Attachment 1 question order mismatch at item {display_index}.")
        position += 1
        expected_options = [f"{option.get('code', '')}. {option.get('text', '')}" for option in question.get("options", [])]
        actual_options = body[position:position + len(expected_options)]
        if actual_options != expected_options:
            raise FinalValidationError(f"Attachment 1 option order mismatch at item {display_index}.")
        position += len(expected_options)


def _expected_result_table_questions(payload: dict) -> list[str]:
    qmap = {
        question.get("question_ref"): question.get("question", "")
        for question in payload.get("attachments", {}).get("attachment1_questions", [])
    }
    expected: list[str] = []
    seen: set[str] = set()
    for section in payload.get("result_analysis", {}).get("sections", []):
        for subtopic in section.get("subtopics", []):
            for question_ref in subtopic.get("question_refs", []):
                question = qmap.get(question_ref)
                if question and question_ref not in seen:
                    expected.append(question)
                    seen.add(question_ref)
    return expected


def _validate_result_tables(doc: Document, payload: dict) -> None:
    expected = [_clean_text(question) for question in _expected_result_table_questions(payload)]
    allowed = {
        _clean_text(question.get("question", ""))
        for question in payload.get("attachments", {}).get("attachment1_questions", [])
    }
    actual: list[str] = []
    for table in doc.tables:
        if not table.rows or not table.rows[0].cells:
            continue
        first_cell = _clean_text(table.cell(0, 0).text)
        if first_cell in allowed:
            actual.append(first_cell)

    if actual != expected:
        raise FinalValidationError(
            f"Result-analysis table questions mismatch. expected={expected}, actual={actual}"
        )


def _body_items_between_result_and_summary(docx_path: Path) -> list[tuple[str, str]]:
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    with ZipFile(docx_path) as zipped:
        root = ET.fromstring(zipped.read("word/document.xml"))
    body = root.find("w:body", ns)
    if body is None:
        return []

    def text_of(element) -> str:
        return "".join(node.text or "" for node in element.findall(".//w:t", ns)).strip()

    raw_items: list[tuple[str, str]] = []
    for child in list(body):
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            text = text_of(child)
            if text:
                raw_items.append(("p", text))
        elif tag == "tbl":
            raw_items.append(("tbl", text_of(child)))

    start = next((idx for idx, item in enumerate(raw_items) if item == ("p", "问卷结果分析")), None)
    end = next((idx for idx, item in enumerate(raw_items) if idx > (start or 0) and item == ("p", "调研结果")), None)
    if start is None or end is None:
        raise FinalValidationError("Cannot locate result-analysis XML range.")
    return raw_items[start + 1:end]


def _validate_result_table_blocks(docx_path: Path, payload: dict) -> None:
    qmap = {
        question.get("question_ref"): question.get("question", "")
        for question in payload.get("attachments", {}).get("attachment1_questions", [])
    }
    items = _body_items_between_result_and_summary(docx_path)
    cursor = 0
    first_section = next(iter(payload.get("result_analysis", {}).get("sections", [])), None)
    if first_section:
        first_heading = _section_heading_text(first_section)
        while cursor < len(items) and items[cursor] != ("p", first_heading):
            cursor += 1

    for section in payload.get("result_analysis", {}).get("sections", []):
        heading = _section_heading_text(section)
        if cursor >= len(items) or items[cursor] != ("p", heading):
            raise FinalValidationError(f"Missing result-analysis section block: {heading}")
        cursor += 1

        for subtopic_index, subtopic in enumerate(section.get("subtopics", []), start=1):
            subtitle = _clean_text(_subtopic_heading_text(subtopic_index, subtopic))
            if cursor >= len(items) or _clean_text(items[cursor][1]) != subtitle:
                raise FinalValidationError(f"Missing result-analysis subtopic block: {subtitle}")
            cursor += 1

            expected_questions = [_clean_text(qmap.get(ref, "")) for ref in subtopic.get("question_refs", []) if qmap.get(ref)]
            actual_questions: list[str] = []
            while cursor < len(items) and items[cursor][0] == "tbl":
                table_text = _clean_text(items[cursor][1])
                matched = next((question for question in expected_questions if table_text.startswith(question)), "")
                if matched:
                    actual_questions.append(matched)
                cursor += 1
            if actual_questions != expected_questions:
                raise FinalValidationError(
                    f"Result-analysis table block mismatch after {subtitle}. "
                    f"expected={expected_questions}, actual={actual_questions}"
                )
            if not actual_questions:
                raise FinalValidationError(f"Missing result-analysis table after subtopic: {subtitle}")

            expected_paragraphs = [_clean_text(text) for text in subtopic.get("paragraphs", [])]
            if not expected_paragraphs or cursor >= len(items) or _clean_text(items[cursor][1]) != expected_paragraphs[0]:
                raise FinalValidationError(f"Missing analysis paragraph after tables for subtopic: {subtitle}")
            cursor += 1


def _document_xml_root(docx_path: Path):
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    with ZipFile(docx_path) as zipped:
        return ET.fromstring(zipped.read("word/document.xml")), ns


def _paragraph_text(element, ns: dict[str, str]) -> str:
    return "".join(node.text or "" for node in element.findall(".//w:t", ns)).strip()


def _validate_sample_size_text(texts: list[str], payload: dict) -> None:
    full_text = "\n".join(texts)
    if "None份" in full_text or "None名" in full_text or "nan份" in full_text:
        raise FinalValidationError("Rendered report contains invalid None/nan sample size text.")
    sample_size = str(payload.get("meta", {}).get("sample_size") or "").strip()
    if sample_size and f"{sample_size}份" not in full_text:
        raise FinalValidationError(f"Rendered report is missing sample size text: {sample_size}份")


def _validate_subtopic_numbering_xml(docx_path: Path) -> None:
    root, ns = _document_xml_root(docx_path)
    inside_ch4 = False
    for paragraph in root.findall(".//w:p", ns):
        text = _paragraph_text(paragraph, ns)
        if text == "问卷结果分析":
            inside_ch4 = True
        elif text == "调研结果":
            inside_ch4 = False
        if inside_ch4 and re.match(r"^（\d+）", text):
            if paragraph.find("./w:pPr/w:numPr", ns) is not None:
                raise FinalValidationError(f"Result-analysis subtopic keeps Word numbering: {text}")


def _validate_png_chart_layout(docx_path: Path, payload: dict) -> None:
    root, ns = _document_xml_root(docx_path)
    paragraphs = root.findall(".//w:p", ns)
    texts = [_paragraph_text(paragraph, ns) for paragraph in paragraphs]

    def index_of(target: str) -> int | None:
        for index, text in enumerate(texts):
            if text == target:
                return index
        return None

    result_idx = index_of("问卷结果分析")
    first_section = next(iter(payload.get("result_analysis", {}).get("sections", [])), {})
    section_idx = index_of(_section_heading_text(first_section)) if first_section else None
    key_start = index_of("5.1问卷重点问题分析")
    key_end = index_of("5.2调研结果总结")

    def drawings_between(start: int | None, end: int | None) -> tuple[int, int]:
        if start is None or end is None or end <= start:
            return 0, 0
        drawing_count = 0
        native_chart_refs = 0
        for paragraph in paragraphs[start + 1:end]:
            if paragraph.findall(".//w:drawing", ns):
                drawing_count += 1
            if paragraph.findall(".//c:chart", {"c": "http://schemas.openxmlformats.org/drawingml/2006/chart"}):
                native_chart_refs += 1
        return drawing_count, native_chart_refs

    result_drawings, result_chart_refs = drawings_between(result_idx, section_idx)
    key_drawings, key_chart_refs = drawings_between(key_start, key_end)
    if result_drawings != 2 or result_chart_refs != 0:
        raise FinalValidationError("Result-analysis overview charts must render as two PNG drawings, not native charts.")
    if payload.get("summary", {}).get("key_issue_items"):
        if key_drawings != 2 or key_chart_refs != 2:
            raise FinalValidationError("5.1 key issue charts must render as two native Office chart drawings.")

    with ZipFile(docx_path) as zipped:
        media = [name for name in zipped.namelist() if name.startswith("word/media/") and name != "word/media/"]
        chart_parts = [name for name in zipped.namelist() if re.match(r"word/charts/chart\d+\.xml$", name)]
    template_doc = payload.get("meta", {}).get("template_doc")
    if template_doc:
        with ZipFile(template_doc) as zipped:
            template_media = [name for name in zipped.namelist() if name.startswith("word/media/") and name != "word/media/"]
            template_chart_parts = [name for name in zipped.namelist() if re.match(r"word/charts/chart\d+\.xml$", name)]
        expected_chart_parts = sorted(template_chart_parts + ["word/charts/chart3.xml", "word/charts/chart4.xml"])
        if sorted(chart_parts) != expected_chart_parts:
            raise FinalValidationError("Rendered docx changed template chart part inventory.")
        if len(media) < len(template_media) + 2:
            raise FinalValidationError("Rendered docx is missing generated PNG chart media.")


def _validate_key_issue_text(texts: list[str], payload: dict) -> None:
    start = _find_text_index(texts, "5.1问卷重点问题分析")
    end = _find_text_index(texts, "5.2调研结果总结", start + 1)
    body = texts[start + 1:end]
    old_headings = {
        str(item.get("heading", "")).strip()
        for item in payload.get("summary", {}).get("key_issue_items", [])
        if str(item.get("heading", "")).strip()
    }
    for text in body:
        stripped = text.strip()
        if stripped == "重点问题分析" or re.match(r"^\s*[12]\.\s*重点问题分析\s*$", stripped):
            raise FinalValidationError("5.1 contains generic fallback title: 重点问题分析")
        if stripped in old_headings:
            raise FinalValidationError("5.1 contains numbered issue title paragraphs.")


def _normalize_paragraphs(paragraphs: list[str]) -> list[str]:
    return [_clean_text(paragraph) for paragraph in paragraphs if str(paragraph).strip()]


def _validate_ai_summary_text(texts: list[str], payload: dict) -> None:
    overall_start = _find_text_index(texts, "5.2调研结果总结")
    rec_start = _find_text_index(texts, "5.3建议", overall_start + 1)
    attachment_start = _find_text_prefix_index(texts, "附件1", rec_start + 1)

    actual_overall = texts[overall_start + 1:rec_start]
    expected_overall = [str(item).strip() for item in payload.get("summary", {}).get("overall_analysis", []) if str(item).strip()]
    if _normalize_paragraphs(actual_overall) != _normalize_paragraphs(expected_overall):
        raise FinalValidationError("5.2 summary text does not match AI payload paragraphs.")

    actual_recommendations = texts[rec_start + 1:attachment_start]
    expected_recommendations = [str(item).strip() for item in payload.get("summary", {}).get("recommendations", []) if str(item).strip()]
    if _normalize_paragraphs(actual_recommendations) != _normalize_paragraphs(expected_recommendations):
        raise FinalValidationError("5.3 recommendations text does not match AI payload paragraphs.")

    joined_recommendations = "\n".join(actual_recommendations)
    for forbidden in ["药企方面", "临床层面：", "临床层面:"]:
        if forbidden in joined_recommendations:
            raise FinalValidationError("5.3 contains old template recommendation wording.")

    summary_groups = {
        "5.1": payload.get("summary", {}).get("key_issue_analysis", []),
        "5.2": expected_overall,
        "5.3": expected_recommendations,
    }
    for section_name, paragraphs in summary_groups.items():
        for index, paragraph in enumerate(paragraphs, start=1):
            issues = prose_quality_issues(str(paragraph))
            if issues:
                raise FinalValidationError(
                    f"{section_name} prose quality invalid at paragraph {index}: "
                    + "；".join(issues)
                )


def _validate_font_xml(docx_path: Path) -> None:
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    with ZipFile(docx_path) as zipped:
        root = ET.fromstring(zipped.read("word/document.xml"))

    for run in root.findall(".//w:r", ns):
        texts = [node.text or "" for node in run.findall("w:t", ns)]
        if not "".join(texts).strip():
            continue
        rpr = run.find("w:rPr", ns)
        fonts = rpr.find("w:rFonts", ns) if rpr is not None else None
        if fonts is None:
            raise FinalValidationError("A visible text run is missing explicit font settings.")
        values = [
            fonts.get(f"{{{ns['w']}}}ascii"),
            fonts.get(f"{{{ns['w']}}}hAnsi"),
            fonts.get(f"{{{ns['w']}}}eastAsia"),
        ]
        if any(value != EXPECTED_FONT for value in values):
            raise FinalValidationError(f"Unexpected font in visible text run: {values}")


def _validate_disclaimer_heading_xml(docx_path: Path) -> None:
    root, ns = _document_xml_root(docx_path)
    for paragraph in root.findall(".//w:p", ns):
        if _paragraph_text(paragraph, ns) != "免责申明":
            continue
        jc = paragraph.find("./w:pPr/w:jc", ns)
        if jc is None or jc.get(f"{{{ns['w']}}}val") != "center":
            raise FinalValidationError("Disclaimer heading must be centered.")
        visible_runs = [
            run for run in paragraph.findall("w:r", ns)
            if "".join(node.text or "" for node in run.findall("w:t", ns)).strip()
        ]
        if not visible_runs:
            raise FinalValidationError("Disclaimer heading has no visible runs.")
        for run in visible_runs:
            rpr = run.find("w:rPr", ns)
            fonts = rpr.find("w:rFonts", ns) if rpr is not None else None
            sz = rpr.find("w:sz", ns) if rpr is not None else None
            bold = rpr.find("w:b", ns) if rpr is not None else None
            font_values = [
                fonts.get(f"{{{ns['w']}}}ascii") if fonts is not None else None,
                fonts.get(f"{{{ns['w']}}}hAnsi") if fonts is not None else None,
                fonts.get(f"{{{ns['w']}}}eastAsia") if fonts is not None else None,
            ]
            if any(value != EXPECTED_FONT for value in font_values):
                raise FinalValidationError(f"Disclaimer heading font must be {EXPECTED_FONT}.")
            if sz is None or sz.get(f"{{{ns['w']}}}val") != "32":
                raise FinalValidationError("Disclaimer heading must use 16pt font size.")
            if bold is None or bold.get(f"{{{ns['w']}}}val") == "0":
                raise FinalValidationError("Disclaimer heading must be bold.")
        return
    raise FinalValidationError("Missing disclaimer heading.")


def _validate_no_leaked_none_values(texts: list[str]) -> None:
    full_text = "\n".join(texts)
    for token in ["None", "nan", "null", "NaN", "NULL", "N/A", "undefined"]:
        if token in full_text:
            raise FinalValidationError(f"Rendered report contains leaked placeholder value: {token}")


def _validate_no_template_residue(docx_path: Path, payload: dict) -> None:
    visible_parts: list[str] = []
    with ZipFile(docx_path) as zipped:
        for name in zipped.namelist():
            if not re.match(r"word/(document|header\d+|footer\d+)\.xml$", name):
                continue
            xml = zipped.read(name).decode("utf-8", errors="replace")
            visible_parts.append(re.sub(r"<[^>]+>", "", xml))
    full_text = "\n".join(visible_parts)
    if "{{" in full_text or "}}" in full_text:
        raise FinalValidationError("Rendered report contains unresolved template placeholder.")

    product = str(payload.get("meta", {}).get("product", "") or "")
    region = str(payload.get("meta", {}).get("region", "") or "")
    if product and product != "厄贝沙坦氢氯噻嗪片" and "厄贝沙坦氢氯噻嗪片" in full_text:
        raise FinalValidationError("Rendered report contains stale template product data.")
    if region and region != "广东省" and "广东省" in full_text:
        raise FinalValidationError("Rendered report contains stale template region data.")


def _validate_survey_period_display_format(texts: list[str], payload: dict) -> None:
    survey_period_display = payload.get("meta", {}).get("survey_period_display", "")
    if not survey_period_display:
        return
    full_text = "\n".join(texts)
    for phrase in ["调研时间", "样本采集时间"]:
        pattern = re.compile(rf"{phrase}[：:][^\n]+")
        matches = pattern.findall(full_text)
        for match in matches:
            if "——" in match:
                raise FinalValidationError(f"{phrase} uses raw format with '——' instead of display format: {match}")


def _validate_service_provider_consistency(texts: list[str], payload: dict) -> None:
    service_unit = payload.get("service", {}).get("unit", "")
    disclaimer_unit = payload.get("disclaimer", {}).get("unit", "")
    if not service_unit or not disclaimer_unit:
        return
    if service_unit != disclaimer_unit:
        raise FinalValidationError(f"Service unit '{service_unit}' does not match disclaimer unit '{disclaimer_unit}'.")
    full_text = "\n".join(texts)
    if "项目名称" in full_text:
        raise FinalValidationError("Report still contains unreplaced placeholder '项目名称'.")


def _validate_51_text_chart_order(docx_path: Path, payload: dict) -> None:
    key_issue_items = payload.get("summary", {}).get("key_issue_items", [])
    if len(key_issue_items) < 2:
        return
    root, ns = _document_xml_root(docx_path)
    paragraphs = root.findall(".//w:p", ns)
    texts_in_doc = [_paragraph_text(p, ns) for p in paragraphs]

    start_idx = next((i for i, t in enumerate(texts_in_doc) if t == "5.1问卷重点问题分析"), None)
    end_idx = next((i for i, t in enumerate(texts_in_doc) if t == "5.2调研结果总结"), None)
    if start_idx is None or end_idx is None:
        return

    sequence: list[str] = []
    for i in range(start_idx + 1, end_idx):
        p = paragraphs[i]
        if p.findall(".//c:chart", {"c": "http://schemas.openxmlformats.org/drawingml/2006/chart"}):
            sequence.append("chart")
        elif p.findall(".//w:drawing", ns):
            continue
        else:
            text_in_p = _paragraph_text(p, ns)
            if text_in_p.strip():
                sequence.append("text")

    chart_count = sequence.count("chart")
    text_count = sequence.count("text")

    if chart_count != 2:
        raise FinalValidationError(f"5.1 section should contain exactly 2 native charts, found {chart_count}.")
    if text_count < 2:
        raise FinalValidationError(f"5.1 section should contain at least 2 text paragraphs, found {text_count}.")

    expected = ["text", "chart", "text", "chart"]
    actual = [s for s in sequence if s in ("text", "chart")]
    if actual != expected:
        raise FinalValidationError(
            f"5.1 section text/chart order must be text\u2192chart\u2192text\u2192chart, got: {'\u2192'.join(actual)}"
        )


def _validate_subtitle_formality(payload: dict) -> None:
    ORAL_INDICATORS = [
        r"^(您|你|我|他|她|它|咱们|大家)",
        r"是否",
        r"怎么会",
        r"什么$",
        r"多少",
        r"哪个",
        r"哪里",
        r"能不能",
        r"会不会",
        r"有没有",
    ]
    for section in payload.get("result_analysis", {}).get("sections", []):
        for subtopic in section.get("subtopics", []):
            subtitle = str(subtopic.get("subtitle", "")).strip()
            if not subtitle:
                continue
            if re.match(r"^(?:[（(]\d+[）)]\s*)?\d+(?:\.\d+){1,}", subtitle):
                raise FinalValidationError(f"副标题包含章节编号: '{subtitle}'")
            if re.search(r"(?:[-—–－_]{1,2}\s*)?q\d+\s*$", subtitle, re.IGNORECASE):
                raise FinalValidationError(f"副标题包含内部题号: '{subtitle}'")
            for pattern in ORAL_INDICATORS:
                if re.search(pattern, subtitle):
                    raise FinalValidationError(
                        f"口语化副标题: '{subtitle}'，应为归纳性短语如'漏服应对行为分析'"
                    )


def validate_docx(docx_path: Path, payload: dict) -> None:
    doc = Document(str(docx_path))
    texts = _visible_paragraph_texts(doc)
    _validate_sample_size_text(texts, payload)
    _validate_result_sections(texts, payload)
    _validate_analysis_paragraphs(texts, payload)
    _validate_analysis_opening_diversity(payload)
    _validate_subtitle_formality(payload)
    _validate_result_tables(doc, payload)
    _validate_result_table_blocks(docx_path, payload)
    _validate_key_issue_text(texts, payload)
    _validate_ai_summary_text(texts, payload)
    _validate_attachment1(texts, payload)
    _validate_subtopic_numbering_xml(docx_path)
    _validate_png_chart_layout(docx_path, payload)
    _validate_font_xml(docx_path)
    _validate_disclaimer_heading_xml(docx_path)
    _validate_no_leaked_none_values(texts)
    _validate_no_template_residue(docx_path, payload)
    _validate_survey_period_display_format(texts, payload)
    _validate_service_provider_consistency(texts, payload)
    _validate_51_text_chart_order(docx_path, payload)


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate final rendered JLK patient report docx.")
    parser.add_argument("docx")
    parser.add_argument("payload_json")
    args = parser.parse_args()

    docx_path = Path(args.docx)
    payload = json.loads(Path(args.payload_json).read_text(encoding="utf-8"))
    try:
        validate_docx(docx_path, payload)
    except FinalValidationError as exc:
        print(f"FINAL_VALIDATION_FAILED: {exc}", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
