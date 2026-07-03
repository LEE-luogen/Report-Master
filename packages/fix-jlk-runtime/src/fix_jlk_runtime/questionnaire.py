"""Questionnaire parsing for fix-jlk-runtime v2.

v2 currently does not own the spreadsheet → questionnaire pipeline.
The existing content-service ``scripts/parse_questionnaire.py`` is the
authoritative parser (it handles the openpyxl sheet conventions from
the external Fix-JLK Skill). This module exists for two reasons:

1. **Boundary marker** — it documents where the Runtime's
   responsibility starts (validated questionnaire dict) and where
   upstream parsing stops (raw xlsx / sheet rows).
2. **Standalone export entry point** — the exported Skill CLI needs
   a single import to bridge the parser into the Runtime envelope.
   The CLI (Task 6) will reuse this function.

The parser is dependency-free: only the standard library. It accepts
already-extracted sheet rows and returns a normalised questionnaire
dict. The dict is consumed by ``content.build_envelope`` indirectly
(via the producer) — the Runtime itself does not read questionnaire
fields; it only validates the envelope.
"""

from __future__ import annotations

from typing import Any

__all__ = ["parse_sheet", "normalise_questions"]


def normalise_questions(questions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return a copy of ``questions`` with stable field paths.

    The external Skill uses several slightly different field names
    (``question_number`` vs ``number`` vs ``question_ref``). We
    normalise to the v2 contract:

    * ``question_ref``   — string ``"q01"`` / ``"q02"`` / ...
    * ``number``         — int 1..N
    * ``question``       — the question text
    * ``options``        — list of ``{code, text, count, pct}``
    """
    out: list[dict[str, Any]] = []
    for q in questions:
        ref = q.get("question_ref") or _ref_from_number(q.get("number"))
        out.append(
            {
                "question_ref": ref,
                "number": int(q.get("number") or _number_from_ref(ref)),
                "question": q.get("question", ""),
                "options": list(q.get("options", [])),
            }
        )
    return out


def _ref_from_number(n: Any) -> str:
    if not n:
        return ""
    return f"q{int(n):02d}"


def _number_from_ref(ref: str) -> int:
    if not ref or not ref.startswith("q"):
        return 0
    try:
        return int(ref[1:])
    except ValueError:
        return 0


def parse_sheet(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Parse a list of sheet rows into a normalised questionnaire dict.

    Each ``row`` is expected to be a dict with at least
    ``question_number`` / ``question`` / ``options`` keys (matching the
    openpyxl convention used by the content-service). The function
    returns::

        {
            "questions": [...],   # list of normalised questions
            "row_count": N,        # total rows seen
        }
    """
    questions: list[dict[str, Any]] = []
    for row in rows:
        ref = row.get("question_ref") or _ref_from_number(row.get("question_number"))
        options = row.get("options", [])
        questions.append(
            {
                "question_ref": ref,
                "number": int(row.get("question_number") or _number_from_ref(ref)),
                "question": row.get("question", ""),
                "options": options,
            }
        )
    return {
        "questions": normalise_questions(questions),
        "row_count": len(rows),
    }
