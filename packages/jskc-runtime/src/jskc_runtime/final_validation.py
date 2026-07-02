"""Final validation of a rendered Kangcai report (payload-driven).

Migrated from the standalone Skill's ``scripts/final_validate_docx.py``.
Behaviour is preserved verbatim; only imports changed.
"""
from __future__ import annotations

import re
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn

LEFTOVER_TOKENS = ("{{", "}}", "<!--PROTO", "<!--/PROTO", "<!--PROTOTYPES")
NULL_TOKENS = ("None", "null", "nan", "N/A", "undefined")
BANNED_MEDICAL = (
    "充分证明疗效", "疗效稳定可靠", "安全性极高",
    "符合临床指南", "无风险", "强效降压",
    "打造标杆性药品", "彻底治愈", "100%有效", "零副作用",
)
EXPECTED_HEADER_FILL = "323E4F"
EXPECTED_DATA_FILL = "ADB9CA"
EXPECTED_FONT = "微软雅黑"

DIM_HEADING_RE = re.compile(r"^（[一二三四五六七八九十]+）.+$")
Q_HEADING_RE = re.compile(r"^(\d+)\.\S.*$")


def _err(loc, actual, expected, fix) -> dict:
    return {"location": loc, "actual": actual, "expected": expected, "fix": fix,
            "message": f"{loc}：{actual!r}；{expected}；{fix}"}


def _all_text(doc) -> str:
    return "".join(t.text or "" for t in doc.element.body.findall('.//' + qn('w:t')))


def _table_to_rows(tbl) -> list[list[str]]:
    rows = []
    for tr in tbl.rows:
        rows.append([c.text.strip() for c in tr.cells])
    return rows


# ---------------------------------------------------------------------------
def _walk_dimension_region(doc):
    """Yield (kind, obj) tuples for elements between '样本统计与关键分析' and '总结'.

    kind in {"para", "table"}; obj is a python-docx Paragraph or Table.
    """
    body = doc.element.body
    in_region = False
    tbl_iter = iter(doc.tables)
    para_iter = iter(doc.paragraphs)
    for child in body:
        if child.tag == qn('w:p'):
            try:
                p = next(para_iter)
            except StopIteration:
                break
            text = (p.text or "").strip()
            if text == "样本统计与关键分析":
                in_region = True
                continue
            if text == "总结":
                in_region = False
                break
            if in_region:
                yield ("para", p)
        elif child.tag == qn('w:tbl'):
            try:
                tbl = next(tbl_iter)
            except StopIteration:
                tbl = None
            if in_region and tbl is not None:
                yield ("table", tbl)


def _validate_dimensions_and_tables(doc, payload: dict) -> list[dict]:
    errs: list[dict] = []
    expected = []
    for dim in payload.get("dimensions", []) or []:
        expected.append(("dim_heading", f"{dim['dimension_id']}{dim['dimension_name']}"))
        if dim.get("intro"):
            expected.append(("dim_intro", dim["intro"]))
        for q in dim.get("questions", []) or []:
            expected.append(("q_heading", f"{q['display_number']}.{q['analysis_title']}", q))
            expected.append(("q_intro", q.get("intro", ""), q))
            expected.append(("q_table", q))
            if q.get("facts"):
                expected.append(("q_facts", q.get("facts"), q))
            for ins in q.get("insights", []) or []:
                expected.append(("q_insight", ins))

    walk = list(_walk_dimension_region(doc))
    cursor = 0

    def _next_para(skip_blank=True):
        nonlocal cursor
        while cursor < len(walk):
            kind, obj = walk[cursor]
            cursor += 1
            if kind != "para":
                continue
            text = (obj.text or "").strip()
            if skip_blank and not text:
                continue
            return text
        return None

    def _next_table():
        nonlocal cursor
        while cursor < len(walk):
            kind, obj = walk[cursor]
            cursor += 1
            if kind == "table":
                return obj
            if kind == "para" and (obj.text or "").strip():
                cursor -= 1
                return None
        return None

    for spec in expected:
        kind = spec[0]
        if kind == "dim_heading":
            want = spec[1]
            got = _next_para()
            if got != want:
                errs.append(_err("dim_heading", got, want, "维度标题与 payload 不符"))
        elif kind == "dim_intro":
            want = spec[1]
            got = _next_para()
            if got != want:
                errs.append(_err("dim_intro", got, want, "维度引言与 payload 不符"))
        elif kind == "q_heading":
            want, q = spec[1], spec[2]
            got = _next_para()
            if got != want:
                errs.append(_err(
                    f"q_heading.{q['ref']}", got, want,
                    "题目标题应为 '<display>.<analysis_title>'",
                ))
        elif kind == "q_intro":
            want, q = spec[1], spec[2]
            got = _next_para()
            if got != want:
                errs.append(_err(
                    f"q_intro.{q['ref']}", got, want,
                    "题目引言与 payload 不一致",
                ))
        elif kind == "q_table":
            q = spec[1]
            tbl = _next_table()
            if tbl is None:
                errs.append(_err(
                    f"q_table.{q['ref']}", "missing", "table",
                    "题目对应表格缺失",
                ))
                continue
            cells = _table_to_rows(tbl)
            expected_header = list(q.get("table_header", ["分类", "评价标准", "患者人数", "占比"]))
            if not cells or cells[0] != expected_header:
                errs.append(_err(
                    f"q_table.{q['ref']}.header", cells[0] if cells else None,
                    expected_header, "表头与 payload 不一致",
                ))
            expected_rows = q.get("rows", []) or []
            if len(cells) - 1 != len(expected_rows):
                errs.append(_err(
                    f"q_table.{q['ref']}.row_count",
                    len(cells) - 1, len(expected_rows),
                    "数据行数与选项数不一致",
                ))
            for j, expr in enumerate(expected_rows):
                if j + 1 >= len(cells):
                    break
                actual = cells[j + 1]
                want = [
                    str(expr.get("category", "")),
                    str(expr.get("criteria", "")),
                    str(expr.get("count", "")),
                    str(expr.get("pct", "")),
                ]
                if actual != want:
                    errs.append(_err(
                        f"q_table.{q['ref']}.row[{j}]", actual, want,
                        "表格数据行与 payload 不一致",
                    ))
        elif kind == "q_facts":
            want, q = spec[1], spec[2]
            got = _next_para()
            if got != want:
                errs.append(_err(
                    f"q_facts.{q['ref']}", got, want,
                    "事实段与 payload 不一致",
                ))
        elif kind == "q_insight":
            want = spec[1]
            got = _next_para()
            if got != want:
                errs.append(_err(
                    "q_insight", got, want,
                    "分析段落与 payload 不一致",
                ))
    return errs


def _validate_summary(doc, payload: dict) -> list[dict]:
    errs: list[dict] = []
    summary = payload.get("summary", {}) or {}
    overall_text = summary.get("overall", "") or ""
    strengths = summary.get("strengths", []) or []
    gaps = summary.get("gaps", []) or []
    recommendations = summary.get("recommendations", []) or []
    outlooks = summary.get("outlook", []) or []

    after_summary: list[str] = []
    found_summary = False
    for p in doc.paragraphs:
        t = (p.text or "").strip()
        if t == "总结":
            found_summary = True
            continue
        if found_summary:
            after_summary.append(t)

    joint = "\n".join(after_summary)

    def _check_order(first, second, label_first, label_second):
        if first and second:
            pos1 = joint.find(first)
            pos2 = joint.find(second)
            if pos1 >= 0 and pos2 >= 0 and pos1 > pos2:
                errs.append(_err(
                    f"summary.order.{label_first}_vs_{label_second}",
                    f"'{label_first}' appears after '{label_second}'",
                    f"'{label_first}' must appear before '{label_second}'",
                    "检查总结章节顺序 (总体评价→核心优势→存在不足→针对性建议→未来展望)",
                ))

    def _check_list_order(items, prefix):
        prev_pos = -1
        for i, it in enumerate(items):
            needle = it.get("body", "") or it.get("title", "") or ""
            if not needle:
                continue
            pos = joint.find(needle)
            if pos >= 0:
                if pos < prev_pos:
                    errs.append(_err(
                        f"summary.order.{prefix}[{i}]",
                        f"'{needle[:30]}...' out of order",
                        f"items in '{prefix}' must respect payload order",
                        f"重排{prefix}项以匹配 payload 顺序",
                    ))
                prev_pos = pos

    _check_order(overall_text, strengths[0].get("body","") if strengths else "",
                 "overall", "strengths")
    if strengths and gaps:
        _check_order(strengths[-1].get("body",""), gaps[0].get("body",""),
                     "last_strength", "first_gap")
    if gaps and outlooks:
        _check_order(gaps[-1].get("body",""), outlooks[0].get("body",""),
                     "last_gap", "first_outlook")

    _check_list_order(strengths, "strengths")
    _check_list_order(gaps, "gaps")
    _check_list_order(outlooks, "outlook")

    if overall_text and overall_text not in joint:
        errs.append(_err("summary.overall", "missing", overall_text[:30],
                         "总体评价段落缺失"))
    for i, s in enumerate(strengths):
        body = s.get("body", "") or ""
        if body and body not in joint:
            errs.append(_err(f"summary.strengths[{i}]", "missing", body[:30],
                             "优势段落与 payload 不一致"))
    for i, g in enumerate(gaps):
        body = g.get("body", "") or ""
        if body and body not in joint:
            errs.append(_err(f"summary.gaps[{i}]", "missing", body[:30],
                             "不足段落与 payload 不一致"))
    for i, o in enumerate(outlooks):
        body = o.get("body", "") or ""
        if body and body not in joint:
            errs.append(_err(f"summary.outlook[{i}]", "missing", body[:30],
                             "展望段落与 payload 不一致"))
    for i, r in enumerate(recommendations):
        title = r.get("title", "") or ""
        if title and title not in joint:
            errs.append(_err(f"summary.recommendations[{i}]", "missing", title,
                             "建议标题与 payload 不一致"))

    return errs


# ---------------------------------------------------------------------------
def validate(
    report_path: Path | str,
    *,
    payload: dict,
    theme_question_count: int,
    dimension_count: int,
    expected_brand: str | None = None,
    expected_region: str | None = None,
    expected_period: str | None = None,
    expected_valid_count: int | None = None,
) -> dict:
    doc = Document(str(report_path))
    body = doc.element.body
    errs: list[dict] = []

    if len(doc.sections) != 2:
        errs.append(_err("sections", len(doc.sections), "2", "重新基于模板生成"))

    tboxes = body.findall('.//' + qn('w:txbxContent'))
    if not tboxes:
        errs.append(_err("cover.textboxes", 0, ">=1 个文本框", "封面文本框丢失"))

    chart_count = len(body.findall('.//' + qn('c:chart')))
    embed_count = len(body.findall('.//' + qn('w:object')))
    if chart_count != 0:
        errs.append(_err("charts", chart_count, "0", "禁止图表"))
    if embed_count != 0:
        errs.append(_err("embedded_objects", embed_count, "0", "禁止嵌入对象"))

    text = _all_text(doc)
    for forbidden in ("目录", "重点问题分析", "附件", "结算表", "免责申明"):
        # 只匹配作为独立章节标题出现的禁用词，避免误伤正文中的合法短语
        # （例如"国家基本药物目录"）。中文字符边界用负向环视实现。
        if re.search(rf"(?<![\u4e00-\u9fa5]){re.escape(forbidden)}(?![\u4e00-\u9fa5])", text):
            errs.append(_err(f"section.{forbidden}", "present", "absent",
                             f"删除主模板中的'{forbidden}'章节"))

    dim_count = 0
    in_dim = False
    for p in doc.paragraphs:
        t = (p.text or "").strip()
        if t == "样本统计与关键分析":
            in_dim = True
            continue
        if t == "总结":
            in_dim = False
            break
        if in_dim and DIM_HEADING_RE.match(t):
            dim_count += 1
    if dim_count != dimension_count:
        errs.append(_err("dimensions.count", dim_count, dimension_count,
                         "维度数量与主题库不一致"))

    actual_tables = len(doc.tables)
    if actual_tables != theme_question_count:
        errs.append(_err("tables.count", actual_tables, theme_question_count,
                         "表格数与问卷题数不一致"))

    for ti, tbl in enumerate(doc.tables):
        cols = len(tbl.columns)
        if cols != 4:
            errs.append(_err(f"tables[{ti}].columns", cols, 4, "保持四列表格"))

    for ti, tbl in enumerate(doc.tables):
        rows = tbl.rows
        if not rows:
            errs.append(_err(f"tables[{ti}].rows", 0, ">=1", "表格无数据"))
            continue
        for ci, cell in enumerate(rows[0].cells):
            tcPr = cell._tc.find(qn('w:tcPr'))
            shd = tcPr.find(qn('w:shd')) if tcPr is not None else None
            fill = shd.get(qn('w:fill')) if shd is not None else None
            if (fill or "").upper() != EXPECTED_HEADER_FILL:
                errs.append(_err(f"tables[{ti}].header[{ci}].fill", fill,
                                 EXPECTED_HEADER_FILL, "表头填充颜色异常"))
        for ri, row in enumerate(rows[1:], start=1):
            for ci, cell in enumerate(row.cells):
                tcPr = cell._tc.find(qn('w:tcPr'))
                shd = tcPr.find(qn('w:shd')) if tcPr is not None else None
                fill = shd.get(qn('w:fill')) if shd is not None else None
                if (fill or "").upper() != EXPECTED_DATA_FILL:
                    errs.append(_err(f"tables[{ti}].data[{ri}][{ci}].fill",
                                     fill, EXPECTED_DATA_FILL, "数据行填充颜色异常"))

    yh_seen = 0
    scanned = 0
    for p in doc.paragraphs:
        if not p.text.strip():
            continue
        scanned += 1
        for r in p.runs:
            rPr = r._element.find(qn('w:rPr'))
            if rPr is None:
                continue
            rFonts = rPr.find(qn('w:rFonts'))
            if rFonts is None:
                continue
            ea = rFonts.get(qn('w:eastAsia')) or ""
            asc = rFonts.get(qn('w:ascii')) or ""
            if EXPECTED_FONT in ea or EXPECTED_FONT in asc:
                yh_seen += 1
                break
        if scanned >= 30:
            break
    if scanned > 0 and yh_seen < int(scanned * 0.6):
        errs.append(_err("main_font", f"{yh_seen}/{scanned} 段含微软雅黑",
                         f">= 60% 段落使用 {EXPECTED_FONT}", "保留主模板字体"))

    for tok in LEFTOVER_TOKENS:
        if tok in text:
            errs.append(_err(f"leftover.{tok}", "present", "absent", "渲染未替换"))
    for tok in NULL_TOKENS:
        if re.search(rf"\b{re.escape(tok)}\b", text):
            errs.append(_err(f"null.{tok}", "present", "absent",
                             "填充缺失数据时输出了占位符"))

    for phrase in BANNED_MEDICAL:
        if phrase in text:
            errs.append(_err(f"banned.{phrase}", "present", "absent",
                             "重写为合规表达"))

    leak_rules = [
        (expected_region, "上海市", "region"),
        (str(expected_valid_count) if expected_valid_count else None, "1859", "valid_count"),
        (expected_period, "2026年04月", "survey_period"),
        (expected_brand, "延诺林", "brand"),
    ]
    for actual_expected, master_token, label in leak_rules:
        if actual_expected and master_token not in str(actual_expected) and master_token in text:
            errs.append(_err(f"master_leak.{label}", master_token,
                             f"absent (expected {actual_expected})",
                             "模板对象化时未清除该主模板样例值"))

    errs.extend(_validate_dimensions_and_tables(doc, payload))
    errs.extend(_validate_summary(doc, payload))

    return {
        "passed": not errs,
        "error_count": len(errs),
        "errors": errs,
        "stats": {
            "sections": len(doc.sections),
            "paragraphs": len(doc.paragraphs),
            "tables": actual_tables,
            "dimensions_detected": dim_count,
        },
    }
