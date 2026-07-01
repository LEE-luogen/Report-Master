"""Strict question binding between a parsed questionnaire and a theme.

Migrated from the standalone Skill's ``scripts/question_binding.py``.
Binding MUST use the theme's ``source_question_number`` to look up the
question in the questionnaire — never the parser-assigned ``question_ref``
position. Only ``exact`` and ``normalized`` matches are accepted; fuzzy
similarity is only used to populate suggestion candidates in errors.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any

ZERO_WIDTH = ("\u200b", "\u200c", "\u200d", "\ufeff")

# Punctuation unification table (\u4e2d\u6587\u6807\u70b9 \u2192 ASCII)
PUNCT_MAP = {
    "\uff08": "(", "\uff09": ")",
    "\uff0c": ",",
    "\u3002": ".",
    "\uff1a": ":",
    "\uff1b": ";",
    "\uff1f": "?",
    "\uff01": "!",
    "\u201c": '"', "\u201d": '"',
    "\u2018": "'", "\u2019": "'",
    "\u2014": "-", "\u2013": "-",
    "\u3001": ",",
    "\u300a": "<", "\u300b": ">",
    "\u3010": "[", "\u3011": "]",
    "\u300c": "[", "\u300d": "]",
    "\u300e": "[", "\u300f": "]",
    "\u3000": " ",  # full-width space
    "\t": " ",
}

# Recognised question-number prefix patterns for stripping.
# Group 1 = number, Group 2 = separator, then actual question text follows.
# Matches: "1.", "1\uff0e", "1\u3001", "1)", "1,", "1: ", "1\uff1a", "\u7b2c1\u9898\uff1a", "\u7b2c1\u9898.", etc.
_QN_PREFIX_RE = re.compile(
    r"^(\d+)\s*([.\uff0e\u3001),,\uff0c:\uff1a])\s*"
    r"|^\u7b2c(\d+)\u9898\s*([.\uff0e\u3001),,\uff0c:\uff1a]?)\s*"
)


def _strip_question_number_prefix(text: str, expected_number: int) -> tuple[str, bool]:
    """If *text* begins with a question-number prefix matching *expected_number*,
    return the stripped text and ``True``. Otherwise return the original text
    and ``False``.

    Guards:
    - Only strips when the prefix number equals *expected_number*.
    - Does **not** strip when the number is immediately followed by a Chinese
      character or a digit **without** a separator character
      (e.g. ``1型糖尿病``, ``1.5mg`` are left intact).
    """
    m = _QN_PREFIX_RE.match(text)
    if not m:
        return text, False

    num_str = m.group(1) or m.group(3)  # group(1) for "N.", group(3) for "第N题"
    if num_str is None:
        return text, False
    try:
        num = int(num_str)
    except ValueError:
        return text, False

    if num != expected_number:
        return text, False

    # Post-match safety guards.
    is_di_form = m.group(3) is not None  # matched "第N题" variant
    after = text[m.end():]

    if is_di_form and not (m.group(4) or ""):
        # Bare "第N题" without trailing separator — guard against
        # "第1题型糖尿病" (next char is CJK without separator).
        if after:
            first_char = after[0]
            if first_char.isdigit() or ('\u4e00' <= first_char <= '\u9fff'):
                return text, False
    else:
        # "N." form or "第N题X" — after the separator, guard against
        # digits (e.g. "1.5mg") or CJK chars without spacing
        # (e.g. if someone had "1.型糖尿病").
        if after and after[0].isdigit():
            return text, False

    stripped = after.lstrip()
    return stripped if stripped else text, True


def normalize_text(value: Any) -> str:
    """NFKC + zero-width strip + whitespace collapse + punctuation unify."""
    if value is None:
        return ""
    s = str(value)
    for z in ZERO_WIDTH:
        s = s.replace(z, "")
    s = unicodedata.normalize("NFKC", s)
    s = "".join(PUNCT_MAP.get(ch, ch) for ch in s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def text_match_kind(a: str, b: str) -> str:
    """Return 'exact' | 'normalized' | 'none'."""
    if a == b:
        return "exact"
    if normalize_text(a) == normalize_text(b):
        return "normalized"
    return "none"


def _char_overlap(a: str, b: str) -> float:
    sa, sb = set(a), set(b)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / max(len(sa), len(sb))


def _suggest(theme_text: str, candidates: list[dict], top: int = 3) -> list[dict]:
    """Best-effort suggestions for error messages only. Never used to bind."""
    norm_theme = normalize_text(theme_text)
    scored = []
    for q in candidates:
        scored.append((
            _char_overlap(norm_theme, normalize_text(q.get("text", ""))),
            q,
        ))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [
        {"number": q["number"], "text": q.get("text", ""), "overlap": round(score, 3)}
        for score, q in scored[:top]
    ]


def bind(theme: dict, questionnaire: dict) -> dict:
    """Return ``{'bindings': [...], 'errors': [...]}``.

    ``errors`` is a list of dicts with the standard preflight shape so the
    caller can merge them straight into ``content_preflight.json``.
    """
    by_number: dict[int, dict] = {
        q["number"]: q for q in questionnaire.get("questions", [])
    }

    bindings: list[dict] = []
    errors: list[dict] = []

    for tq in theme.get("questions", []):
        tref = tq["question_ref"]
        src_num = tq["source_question_number"]
        wq = by_number.get(src_num)
        if wq is None:
            suggestions = _suggest(tq["question_text"], list(by_number.values()))
            errors.append({
                "location": f"binding.{tref}",
                "actual": f"questionnaire has no number={src_num}",
                "expected": f"题号 {src_num}，题干『{tq['question_text']}』",
                "fix": "检查问卷题号是否与主题库 source_question_number 一致",
                "suggestions": suggestions,
                "message": (
                    f"binding.{tref}：问卷未找到题号 {src_num}；"
                    f"期望题干『{tq['question_text']}』；检查问卷与主题库的题号对齐"
                ),
            })
            continue

        q_text = wq.get("text", "")
        kind = text_match_kind(tq["question_text"], q_text)

        # If exact/normalized failed, try stripping a matching question-number
        # prefix from the questionnaire text (e.g. "1.您服用..." → "您服用...").
        prefix_stripped = False
        if kind == "none":
            stripped_text, was_stripped = _strip_question_number_prefix(q_text, src_num)
            if was_stripped and stripped_text != q_text:
                kind = text_match_kind(tq["question_text"], stripped_text)
                if kind != "none":
                    prefix_stripped = True
                    q_text = stripped_text

        if kind == "none":
            errors.append({
                "location": f"binding.{tref}.text",
                "actual": wq.get("text", ""),
                "expected": tq["question_text"],
                "fix": "对齐问卷题干与主题库题干（仅允许 exact 或 normalized 匹配）",
                "match_kind": "none",
                "message": (
                    f"binding.{tref}：题干不一致；"
                    f"问卷题号 {src_num} 题干『{wq.get('text','')}』；"
                    f"主题库题干『{tq['question_text']}』；仅允许 exact/normalized 匹配"
                ),
            })
            continue

        if prefix_stripped:
            binding_kind = "normalized"
        else:
            binding_kind = kind

        bindings.append({
            "theme_ref": tref,
            "theme_source_number": src_num,
            "display_number": tq["display_number"],
            "analysis_title": tq["analysis_title"],
            "dimension_id": tq["dimension_id"],
            "dimension_name": tq["dimension_name"],
            "theme_question_text": tq["question_text"],
            "questionnaire_number": wq["number"],
            "questionnaire_text": q_text,
            "text_match": binding_kind,
            "prefix_stripped": prefix_stripped,
            "options": wq.get("options", []),
            "total": wq.get("total"),
            "question_type": tq.get("question_type"),  # may be None
        })

    return {
        "theme": theme.get("theme"),
        "theme_question_count": len(theme.get("questions", [])),
        "binding_count": len(bindings),
        "passed": not errors,
        "errors": errors,
        "bindings": bindings,
    }
