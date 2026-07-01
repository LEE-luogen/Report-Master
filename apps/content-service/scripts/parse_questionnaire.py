#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from openpyxl import load_workbook


def normalize_pct(value: object) -> str:
    text = "" if value is None else str(value).strip()
    if not text:
        return ""
    if text.endswith("%"):
        text = text[:-1].strip()
    try:
        number = float(text)
        if number <= 1:
            number *= 100
        return f"{number:.2f}%"
    except Exception:
        return f"{text}%"


def _clean_number(value: object) -> int | float | str:
    if value in (None, ""):
        return ""
    try:
        number = float(value)
        if number.is_integer():
            return int(number)
        return number
    except Exception:
        return str(value).strip()


def _find_total_col(ws, question_row: int) -> int | None:
    for col in range(1, ws.max_column + 1):
        value = ws.cell(question_row, col).value
        if str(value or "").strip() == "总计":
            return col
    return None


def parse_sheet(path: Path) -> dict:
    wb = load_workbook(path, data_only=True)
    ws = wb[wb.sheetnames[0]]
    questions = []
    row = 2
    while row <= ws.max_row:
        q_text = ws.cell(row, 1).value
        if not q_text:
            row += 1
            continue
        count_row = row + 1
        pct_row = row + 2
        options = []
        total_col = _find_total_col(ws, row)
        total_value = ws.cell(count_row, total_col).value if total_col else None
        for col in range(3, ws.max_column + 1):
            raw = ws.cell(row, col).value
            if raw in (None, "", "总计"):
                continue
            raw_text = str(raw).strip()
            label = raw_text.split(".", 1)[0].strip()
            if label not in list("ABCDEF"):
                continue
            text = raw_text.split(".", 1)[1].strip() if "." in raw_text else raw_text
            if not text or text == label:
                continue
            options.append(
                {
                    "label": label,
                    "text": text,
                    "count": _clean_number(ws.cell(count_row, col).value),
                    "pct": normalize_pct(ws.cell(pct_row, col).value),
                }
            )
        questions.append(
            {
                "number": len(questions) + 1,
                "question": str(q_text).strip(),
                "options": options,
                "total": _clean_number(total_value) or None,
            }
        )
        row += 3
    # 统计每题 total 的分布，用于前端样本数提醒（不覆盖用户输入）
    totals_info = _summarize_totals(questions)

    return {
        "source_file": str(path),
        "sheet": ws.title,
        "question_count": len(questions),
        "sample_size_detection": totals_info,
        "questions": questions,
    }


def _summarize_totals(questions: list[dict]) -> dict:
    totals = []
    for q in questions:
        total = q.get("total")
        if total is not None:
            try:
                totals.append(int(float(total)))
            except (TypeError, ValueError):
                pass

    if not totals:
        return {"status": "missing", "detected_value": None, "totals": [], "questions_with_total": 0, "questions_without_total": len(questions)}

    unique_totals = sorted(set(totals))
    questions_with_total = len(totals)
    questions_without_total = len(questions) - questions_with_total

    if len(unique_totals) == 1:
        status = "consistent"
    elif max(unique_totals) - min(unique_totals) <= max(1, min(unique_totals) * 0.05):
        status = "consistent"
    else:
        status = "variable"

    # 当存在异常大或异常小的离群值时标记为需核对
    if len(unique_totals) > 1 and (max(unique_totals) > min(unique_totals) * 1.5):
        status = "variable"

    return {
        "status": status,
        "detected_value": unique_totals[0] if status == "consistent" and unique_totals else None,
        "totals": unique_totals,
        "questions_with_total": questions_with_total,
        "questions_without_total": questions_without_total,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Parse questionnaire spreadsheet into normalized JSON.")
    parser.add_argument("input_file")
    parser.add_argument("-o", "--output", required=True)
    args = parser.parse_args()

    data = parse_sheet(Path(args.input_file))
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
