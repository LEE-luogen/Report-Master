"""Parse a Kangcai patient questionnaire workbook into normalized JSON.

Migrated verbatim from the standalone Skill's ``scripts/parse_questionnaire.py``.
The percent parsing semantics (B-fix-1, 调整 4) are preserved: strings
with explicit ``%`` are emitted as-is (``1%`` → ``1.00%``, never
``100.00%``); numeric Excel cells with ``%`` number_format are multiplied
by 100; values outside [0,100] are NOT clamped — preflight emits the
hard error.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

ZERO_WIDTH = ("\u200b", "\u200c", "\u200d", "\ufeff")
ALLOWED_LABELS = list("ABCDEFGHIJ")


def _norm(value: Any) -> str:
    if value is None:
        return ""
    s = str(value)
    for z in ZERO_WIDTH:
        s = s.replace(z, "")
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _to_int(value: Any) -> int | None:
    if value in (None, ""):
        return None
    try:
        f = float(value)
        return int(f) if f.is_integer() else int(round(f))
    except Exception:
        s = _norm(value)
        m = re.match(r"-?\d+", s)
        return int(m.group(0)) if m else None


def _to_pct(value: Any, number_format: str | None = None) -> str:
    """Parse a percentage cell into '<v>.<vv>%' WITHOUT silent normalization.

    Rules (调整 4：禁止静默截断或修正超过 100%):
      * empty -> ''
      * str with trailing '%': strip '%', float() the rest, **emit as-is**
        (so '1%' -> '1.00%', not '100.00%').
      * str without '%': float() the string;
          - 0 <= v <= 1  -> v * 100 (treat as decimal fraction)
          - otherwise    -> v (treat as percent value)
      * numeric value:
          - if number_format ends with '%' (Excel percent format):
              v * 100  (openpyxl reads `35.99%` cells as 0.3599)
          - else if 0 <= v <= 1: v * 100 (heuristic for decimal fractions)
          - else: v as-is
      * NaN / un-parseable -> ''

    The returned string is rounded to 2 decimals. **The function never clamps
    to [0,100]**; values outside that range are handed to preflight for an
    explicit error.
    """
    if value in (None, ""):
        return ""

    # Numeric path
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        f = float(value)
        is_pct_format = bool(number_format) and "%" in str(number_format)
        if is_pct_format:
            f = f * 100.0
        elif 0 <= f <= 1 and ("%" not in str(number_format or "")):
            # Defensive: caller didn't pass format; treat decimals as fractions.
            f = f * 100.0
        return f"{f:.2f}%"

    # String path
    s = _norm(value)
    if not s:
        return ""
    if s.endswith("%"):
        body = s[:-1].strip()
        try:
            f = float(body)
        except Exception:
            return ""
        return f"{f:.2f}%"
    # No '%' in the string.
    try:
        f = float(s)
    except Exception:
        return ""
    if 0 <= f <= 1:
        f = f * 100.0
    return f"{f:.2f}%"


def _split_question_cell(value: Any) -> tuple[int | None, str]:
    """`12.您是否…？` -> (12, '您是否…？')"""
    s = _norm(value)
    if not s:
        return None, ""
    m = re.match(r"^(\d+)\s*[.、．]\s*(.+)$", s)
    if not m:
        return None, s
    return int(m.group(1)), m.group(2).strip()


def _split_option_cell(value: Any) -> tuple[str, str]:
    """`A.很满意` -> ('A','很满意'). Returns ('','') for non-options."""
    s = _norm(value)
    if not s:
        return "", ""
    m = re.match(r"^([A-Ja-j])\s*[.、．]\s*(.+)$", s)
    if not m:
        return "", ""
    return m.group(1).upper(), m.group(2).strip()


def _find_total_col(ws, header_row: int) -> int | None:
    for col in range(2, ws.max_column + 1):
        if _norm(ws.cell(header_row, col).value) == "总计":
            return col
    return None


def parse_sheet(path: Path | str) -> dict:
    """Parse the first sheet of a Kangcai workbook into normalized JSON.

    Output schema (matches plan section 4.1 / 6 stage 3)::

      {
        "source_file": "...",
        "sheet": "...",
        "question_count": int,
        "sample_size": int|None,
        "questions": [...]
      }
    """
    path = Path(path)
    wb = load_workbook(path, data_only=True)
    ws = wb[wb.sheetnames[0]]

    questions: list[dict] = []
    sample_size: int | None = None
    row = 1
    # The workbook may or may not have a header row; we just scan column A.
    while row <= ws.max_row:
        q_num, q_text = _split_question_cell(ws.cell(row, 1).value)
        if q_num is None and not q_text:
            row += 1
            continue
        if q_num is None:
            # Skip headers / banners that look like text but aren't questions.
            row += 1
            continue

        count_row = row + 1
        pct_row = row + 2

        total_col = _find_total_col(ws, row)
        total_value = ws.cell(count_row, total_col).value if total_col else None
        total_int = _to_int(total_value)

        # The first question's total drives sample_size.
        if sample_size is None and total_int is not None:
            sample_size = total_int

        options: list[dict] = []
        for col in range(2, ws.max_column + 1):
            if col == total_col:
                continue
            label, opt_text = _split_option_cell(ws.cell(row, col).value)
            if not label or not opt_text:
                continue
            count = _to_int(ws.cell(count_row, col).value)
            pct_cell = ws.cell(pct_row, col)
            pct = _to_pct(pct_cell.value, pct_cell.number_format)
            options.append({
                "label": label,
                "text": opt_text,
                "count": count if count is not None else 0,
                "pct": pct,
            })

        if not options:
            # No options recognised; skip but advance.
            row += 1
            continue

        questions.append({
            "question_ref": f"q{len(questions) + 1:02d}",
            "number": q_num,
            "display_number": len(questions) + 1,
            "text": q_text,
            "total": total_int,
            "options": options,
        })
        row += 3

    return {
        "source_file": str(path),
        "sheet": ws.title,
        "question_count": len(questions),
        "sample_size": sample_size,
        "questions": questions,
    }
