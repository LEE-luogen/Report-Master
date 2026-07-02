"""Render the final Word report from kangcai-report-template.docx + payload.

Migrated from the standalone Skill's ``scripts/render_from_template.py``.
Behaviour is preserved verbatim. Prototypes are cloned via
:func:`copy.deepcopy`; we never construct paragraphs or tables from
scratch — every dynamic element inherits its OOXML ``pPr/rPr/tblPr``
from the master.
"""
from __future__ import annotations

import copy
import re
from pathlib import Path
from typing import Any

from docx import Document
from docx.oxml.ns import qn

from . import TEMPLATE_PATH

ANCHORS = {
    "overview":        "{{block.overview}}",
    "background":      "{{block.background}}",
    "objectives":      "{{repeat.objectives}}",
    "survey_info":     "{{block.survey_info}}",
    "dimensions":      "{{repeat.dimensions}}",
    "overall":         "{{block.overall}}",
    "strengths":       "{{repeat.strengths}}",
    "gaps":            "{{repeat.gaps}}",
    "recommendations": "{{repeat.recommendations}}",
    "outlook":         "{{repeat.outlook}}",
}

PROTO_BEGIN_MARK = "<!--PROTOTYPES:BEGIN-->"
PROTO_END_MARK = "<!--PROTOTYPES:END-->"
PROTO_NAMES = (
    "dimension_heading",
    "dimension_intro",
    "question_heading",
    "question_intro",
    "question_table",
    "analysis_paragraph",
    "strength_item",
    "gap_item",
    "recommendation_item",
    "outlook_item",
)


# ---------------------------------------------------------------------------
def _all_text(elem) -> str:
    return "".join(t.text or "" for t in elem.findall('.//' + qn('w:t')))


def _set_paragraph_text(p_elem, new_text: str) -> None:
    """Overwrite the paragraph's text while preserving the first run's rPr."""
    runs = p_elem.findall(qn('w:r'))
    if not runs:
        from docx.oxml import OxmlElement
        r = OxmlElement('w:r')
        t = OxmlElement('w:t')
        t.text = new_text
        t.set(qn('xml:space'), 'preserve')
        r.append(t)
        p_elem.append(r)
        return
    first = runs[0]
    for extra in runs[1:]:
        p_elem.remove(extra)
    ts = first.findall(qn('w:t'))
    for t in ts:
        first.remove(t)
    from docx.oxml import OxmlElement
    new_t = OxmlElement('w:t')
    new_t.text = new_text
    new_t.set(qn('xml:space'), 'preserve')
    first.append(new_t)


def _is_marker_paragraph(p_elem, text: str) -> bool:
    if p_elem.tag != qn('w:p'):
        return False
    return _all_text(p_elem).strip() == text


# ---------------------------------------------------------------------------
def _extract_prototypes(body) -> dict[str, list]:
    """Walk the prototype envelope, deep-copy each prototype block,
    then remove the envelope from the body so it never appears in output.
    """
    children = list(body)
    begin_idx = end_idx = None
    for i, ch in enumerate(children):
        if _is_marker_paragraph(ch, PROTO_BEGIN_MARK):
            begin_idx = i
        elif _is_marker_paragraph(ch, PROTO_END_MARK):
            end_idx = i
            break
    if begin_idx is None or end_idx is None:
        raise RuntimeError("template missing PROTOTYPES envelope")
    proto: dict[str, list] = {}
    i = begin_idx + 1
    while i < end_idx:
        ch = children[i]
        if ch.tag == qn('w:p'):
            text = _all_text(ch).strip()
            m = re.match(r"<!--PROTO:([a-z_]+)-->$", text)
            if m:
                name = m.group(1)
                collected = []
                j = i + 1
                end_marker = f"<!--/PROTO:{name}-->"
                while j < end_idx:
                    nxt = children[j]
                    if nxt.tag == qn('w:p') and _all_text(nxt).strip() == end_marker:
                        break
                    collected.append(copy.deepcopy(nxt))
                    j += 1
                proto[name] = collected
                i = j + 1
                continue
        i += 1

    for j in range(end_idx, begin_idx - 1, -1):
        body.remove(children[j])

    missing = [n for n in PROTO_NAMES if n not in proto]
    if missing:
        raise RuntimeError(f"prototypes missing: {missing}")
    return proto


# ---------------------------------------------------------------------------
def _replace_cover(body, cover: dict[str, Any]) -> None:
    mapping = {
        "{{cover.theme_short}}": cover.get("theme_short", ""),
        "{{cover.region}}": cover.get("region", ""),
        "{{cover.period}}": cover.get("period", ""),
        "{{cover.service_provider}}": cover.get("service_provider", ""),
        "{{cover.product}}": cover.get("product", ""),
        "{{cover.brand}}": cover.get("brand", ""),
    }
    for t in body.findall('.//' + qn('w:t')):
        if t.text and "{{cover." in t.text:
            new = t.text
            for k, v in mapping.items():
                new = new.replace(k, str(v))
            t.text = new


# ---------------------------------------------------------------------------
def _clone_paragraph_with_text(proto_p, text: str):
    p = copy.deepcopy(proto_p)
    _set_paragraph_text(p, text)
    return p


def _clone_table_with_rows(proto_tbl, header_row_data, body_rows_data):
    new_tbl = copy.deepcopy(proto_tbl)
    trs = new_tbl.findall(qn('w:tr'))
    if not trs:
        raise RuntimeError("prototype table has no rows")
    header_tr = trs[0]
    proto_data_tr = trs[1] if len(trs) > 1 else trs[0]

    def _set_tr_cells(tr, values):
        tcs = tr.findall(qn('w:tc'))
        for col, tc in enumerate(tcs):
            value = str(values[col]) if col < len(values) else ""
            ps = tc.findall(qn('w:p'))
            if not ps:
                continue
            first_p = ps[0]
            _set_paragraph_text(first_p, value)
            for extra in ps[1:]:
                tc.remove(extra)

    _set_tr_cells(header_tr, header_row_data)

    for tr in trs[1:]:
        new_tbl.remove(tr)
    for row in body_rows_data:
        new_tr = copy.deepcopy(proto_data_tr)
        _set_tr_cells(new_tr, row)
        new_tbl.append(new_tr)
    return new_tbl


# ---------------------------------------------------------------------------
def _find_anchor_index(body, anchor_text: str) -> int | None:
    for i, ch in enumerate(list(body)):
        if ch.tag != qn('w:p'):
            continue
        if _all_text(ch).strip() == anchor_text:
            return i
    return None


def _insert_elements_at(body, idx: int, elements: list) -> None:
    target = list(body)[idx]
    for el in elements:
        target.addprevious(el)


def _remove_anchor(body, anchor_text: str) -> None:
    idx = _find_anchor_index(body, anchor_text)
    if idx is None:
        return
    body.remove(list(body)[idx])


def _render_block(body, anchor_text: str, elements: list) -> None:
    idx = _find_anchor_index(body, anchor_text)
    if idx is None:
        raise RuntimeError(f"anchor missing in template: {anchor_text}")
    _insert_elements_at(body, idx, elements)
    _remove_anchor(body, anchor_text)


# ---------------------------------------------------------------------------
def render(payload: dict, template_path: Path | None = None, output_path: Path | str | None = None) -> None:
    """Render a Word document.

    Note: the parameter order mirrors the original Skill function signature
    (``payload, template_path, output_path``) so the migrated tests keep
    working unchanged. ``output_path`` is required at runtime.
    """
    if output_path is None:
        raise TypeError("render() requires output_path")
    tpath = Path(template_path) if template_path is not None else TEMPLATE_PATH
    out_path = Path(output_path)

    doc = Document(str(tpath))
    body = doc.element.body

    # 1. cache prototypes
    proto = _extract_prototypes(body)

    # 2. cover
    _replace_cover(body, payload.get("cover", {}))

    # 3. overview
    elems = [_clone_paragraph_with_text(proto["dimension_intro"][0], payload.get("overview", ""))]
    _render_block(body, ANCHORS["overview"], elems)

    # 4. background (2 paragraphs) — use analysis_paragraph proto for styling
    bg = payload.get("background", [])
    bg_label_template = proto["analysis_paragraph"][0]
    elems = []
    for i, para in enumerate(bg):
        prefix = "调研背景与目的：\t" if i == 0 else ""
        elems.append(_clone_paragraph_with_text(bg_label_template, prefix + (para or "")))
    _render_block(body, ANCHORS["background"], elems)

    # 5. objectives
    objs = payload.get("objectives", [])
    obj_template = proto["analysis_paragraph"][0]
    elems = [_clone_paragraph_with_text(obj_template, o) for o in objs]
    _render_block(body, ANCHORS["objectives"], elems)

    # 6. survey_info — three lines
    si = payload.get("survey_info", {})
    si_lines = [
        f"调研范围：{si.get('region','')}\t调研对象：服用{si.get('product','')}（{si.get('brand','')}）的患者",
        f"样本规模：有效样本{si.get('valid_count','')}例\t调研时间：{si.get('survey_period','')}",
        f"调研进程：{si.get('process','')}",
    ]
    si_template = proto["analysis_paragraph"][0]
    elems = [_clone_paragraph_with_text(si_template, line) for line in si_lines]
    _render_block(body, ANCHORS["survey_info"], elems)

    # 7. dimensions — repeat per dimension, then per question
    dim_elems = []
    for dim in payload.get("dimensions", []):
        heading_text = f"{dim['dimension_id']}{dim['dimension_name']}"
        dim_elems.append(_clone_paragraph_with_text(proto["dimension_heading"][0], heading_text))
        if dim.get("intro"):
            dim_elems.append(_clone_paragraph_with_text(proto["dimension_intro"][0], dim["intro"]))
        for q in dim.get("questions", []):
            qh = f"{q['display_number']}.{q['analysis_title']}"
            dim_elems.append(_clone_paragraph_with_text(proto["question_heading"][0], qh))
            dim_elems.append(_clone_paragraph_with_text(proto["question_intro"][0], q.get("intro", "")))
            header = q["table_header"]
            rows = [
                [r.get("category", ""), r.get("criteria", ""), r.get("count", ""), r.get("pct", "")]
                for r in q.get("rows", [])
            ]
            dim_elems.append(_clone_table_with_rows(proto["question_table"][0], header, rows))
            # Authoritative facts are rendered before AI interpretation.
            facts = q.get("facts", "")
            if facts:
                dim_elems.append(_clone_paragraph_with_text(proto["analysis_paragraph"][0], facts))
            for ins in q.get("insights", []):
                dim_elems.append(_clone_paragraph_with_text(proto["analysis_paragraph"][0], ins))
    _render_block(body, ANCHORS["dimensions"], dim_elems)

    # 8. summary.overall
    elems = [_clone_paragraph_with_text(proto["analysis_paragraph"][0], payload["summary"].get("overall", ""))]
    _render_block(body, ANCHORS["overall"], elems)

    # 9. strengths
    elems = []
    s_title, s_body = proto["strength_item"]
    for item in payload["summary"].get("strengths", []):
        elems.append(_clone_paragraph_with_text(s_title, item.get("title", "") + "："))
        elems.append(_clone_paragraph_with_text(s_body, item.get("body", "")))
    _render_block(body, ANCHORS["strengths"], elems)

    # 10. gaps
    elems = []
    g_title, g_body = proto["gap_item"]
    for item in payload["summary"].get("gaps", []):
        elems.append(_clone_paragraph_with_text(g_title, item.get("title", "") + "："))
        elems.append(_clone_paragraph_with_text(g_body, item.get("body", "")))
    _render_block(body, ANCHORS["gaps"], elems)

    # 11. recommendations
    elems = []
    r_title, r_body = proto["recommendation_item"]
    for i, item in enumerate(payload["summary"].get("recommendations", []), start=1):
        elems.append(_clone_paragraph_with_text(r_title, f"{i}.{item.get('title','')}"))
        actions = item.get("actions") or []
        elems.append(_clone_paragraph_with_text(r_body, "；".join(actions) + "。"))
    _render_block(body, ANCHORS["recommendations"], elems)

    # 12. outlook
    elems = []
    o_title, o_body = proto["outlook_item"]
    for i, item in enumerate(payload["summary"].get("outlook", []), start=1):
        elems.append(_clone_paragraph_with_text(o_title, f"{i}.{item.get('title','')}"))
        elems.append(_clone_paragraph_with_text(o_body, item.get("body", "")))
    _render_block(body, ANCHORS["outlook"], elems)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_path))
