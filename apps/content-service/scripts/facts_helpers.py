"""Shared deterministic fact builders — SSOT for P1 (pad_policy) + P3 (fallback_policy).

This module is the single source of truth for:
  * Numeric / type validators: ``safe_pct`` / ``safe_count``
  * Question-type detection: ``detect_question_type``
  * Neutral per-option fact generation: ``build_neutral_option_facts``
  * Role-restricted rank facts: ``build_rank_facts``
  * Single-choice top-2 aggregate fact: ``build_aggregate_facts``

All helpers are PURE: no global state, no IO, return strings only.
Inputs are validated by ``safe_pct`` / ``safe_count`` / ``detect_question_type``
before any fact is produced — invalid inputs are silently dropped.

Contract (B4 hardening, locked-in):
  - 数值校验：pct 必须是有限数值且 0 ≤ x ≤ 100；
              count 必须非 bool 的非负整数。
  - 题型识别：仅按题干显式「（单选）」/「（多选）」标注判定；
              其他一律 ``"unknown"``，禁止启发式推断。
  - 排名标签：「最高」只贴 pct 严格大于次值的第一名（并列不贴）；
              「最低」只贴 pct 严格小于倒数第二的末位 **且** 总选项 ≥ 3
              （并列不贴；仅 2 项时不贴）。
  - 合计事实：仅在 ``detect_question_type == "single"`` 且 top-2 pct 之和 > 50%
              时生成。多选 / 未知一律跳过。
  - 字母标签：所有事实禁用 A/B/C/D 字母与「选项A」等形式。
  - 主观副词：所有事实禁用「仅」「仅有」等修饰。

输出字符串与 B4 实现逐字一致 —— pad_policy.unused_facts_for_question 的
现有测试套件（B4 30 个 + B3 24 个）必须零回归。
"""
from __future__ import annotations

import math
import re
from typing import Any


# ──────────────────────────── Validators ────────────────────────────


def safe_pct(value: object) -> float | None:
    """Return finite pct in [0, 100], else None.

    Accepts ``"41.00%"`` / ``"41"`` / ``41`` / ``41.0``.  Rejects ``inf``,
    ``nan``, negative, > 100, non-numeric strings, ``None``, ``bool``.
    """
    if isinstance(value, bool):  # bool is int subclass — reject
        return None
    try:
        s = str(value).strip().rstrip("%").strip()
        if not s:
            return None
        x = float(s)
    except (ValueError, TypeError):
        return None
    if not math.isfinite(x) or x < 0 or x > 100:
        return None
    return x


def safe_count(value: object) -> int | None:
    """Return non-negative int, else None.

    Rejects ``True``/``False`` (bool is int subclass), negatives, floats,
    non-numeric strings, ``None``.
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, int) and value >= 0:
        return value
    if isinstance(value, str):
        s = value.strip()
        if s.isdigit():
            return int(s)
    return None


def detect_question_type(question: dict | None) -> str:
    """Detect single/multi from the question text annotation.

    Returns ``"single"``, ``"multi"``, or ``"unknown"``.  Source of truth
    is the Chinese ``（多选）`` / ``（单选）`` annotation in the question
    stem (also accepts half-width parentheses).  No other heuristic.
    """
    if not isinstance(question, dict):
        return "unknown"
    text = str(question.get("question") or "")
    if re.search(r"[（(]\s*多选\s*[)）]", text):
        return "multi"
    if re.search(r"[（(]\s*单选\s*[)）]", text):
        return "single"
    return "unknown"


# ──────────────────────────── Internal helpers ────────────────────────────

# B7.1: Pre-compiled LETTER_OPTION patterns for option-text filtering.
# When an option's text is a letter label (e.g. "选项A", "A."), treat it
# as empty so facts_helpers never injects labels into analysis paragraphs.
# Imported from expression_data SSOT — keep these in sync with
# expression_data.LETTER_OPTION_PATTERNS.
_LETTER_OPTION_RE: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?<![A-Za-z])[ABCD]\\."),
    re.compile(r"选项A"),
    re.compile(r"选项B"),
    re.compile(r"选项C"),
    re.compile(r"选项D"),
)


def _option_text(opt: dict) -> str:
    """Return cleaned option text; empty if missing or a letter label.

    B7.1: Option texts that consist solely of letter-option labels
    (e.g. ``"选项A"``, ``"选项B"``, standalone ``"A."``) are treated
    as empty so that no downstream fact builder injects them into
    4.x analysis paragraphs.  This prevents P1 (and P3) from
    introducing ``LETTER_OPTION`` preflight failures.
    """
    raw = str(opt.get("text") or "").strip()
    if not raw:
        return ""
    # Fast check: if the option text itself triggers a LETTER_OPTION
    # pattern, treat it as a label rather than a descriptive option.
    for pat in _LETTER_OPTION_RE:
        if pat.search(raw):
            return ""
    return raw


def _pct_str(opt: dict) -> str:
    """Return the canonical pct display string for use in facts.

    Uses the raw ``pct`` field (e.g. ``"41.00%"``) so output matches the
    questionnaire's display format.  Returns "" if pct is invalid.
    """
    if safe_pct(opt.get("pct")) is None:
        return ""
    raw = str(opt.get("pct") or "").strip()
    if not raw:
        return ""
    return raw if raw.endswith("%") else f"{raw}%"


def sorted_options(question: dict) -> list[dict]:
    """Sort options by pct desc (primary), count desc (tie-break).

    Options whose pct fails validation are placed at the end with
    sort-key pct=-1 so they don't pollute top/low classification.
    """
    def key(opt: dict) -> tuple:
        pct = safe_pct(opt.get("pct"))
        if pct is None:
            return (1, 0, 0)  # invalid → end
        cnt = safe_count(opt.get("count"))
        return (0, -pct, -(cnt or 0))

    items = list(question.get("options", []) or [])
    return sorted(items, key=key)


# ──────────────────────────── Fact builders ────────────────────────────


def build_neutral_option_facts(opt: dict) -> list[str]:
    """Generate neutral facts for one option (no rank labels, no adverbs).

    Always-generated when pct + text are valid:
      - "{text}占比{pct}"

    Optionally added when count is a valid positive integer (> 0):
      - "{count}人选择{text}"

    Returns [] when pct or text is missing/invalid.
    No letter labels (A/B/C/D), no subjective adverbs (仅/仅有).
    """
    text = _option_text(opt)
    pct = _pct_str(opt)
    if not text or not pct:
        return []
    facts = [f"{text}占比{pct}"]
    count = safe_count(opt.get("count"))
    if count is not None and count > 0:
        facts.append(f"{count}人选择{text}")
    return facts


def build_rank_facts(options: list[dict]) -> list[str]:
    """Generate rank-labelled facts (top/low) with tie + min-size guards.

    Rules (locked-in from B4):
      - 至少 2 个合法 pct 选项才考虑排名。
      - 第一名 pct **严格大于**第二名时，才贴「最高占比」；并列不贴。
      - 末位 pct **严格小于**倒数第二名、且**选项总数 ≥ 3**，才贴「最低占比」；
        并列或仅 2 个选项不贴（2 项时 top/low 二元对立，最低标签冗余）。

    ``options`` 必须已按 pct 降序排好（调用 sorted_options 后传入）。
    """
    valid = [(opt, safe_pct(opt.get("pct"))) for opt in options]
    valid = [(o, p) for o, p in valid if p is not None]
    if len(valid) < 2:
        return []

    facts: list[str] = []

    # Top fact — strict winner only
    top_opt, top_pct = valid[0]
    _, second_pct = valid[1]
    if top_pct > second_pct:
        text = _option_text(top_opt)
        pct = _pct_str(top_opt)
        if text and pct:
            facts.append(f"最高占比为{text}（{pct}）")

    # Low fact — only when ≥3 options AND strict last place
    if len(valid) >= 3:
        low_opt, low_pct = valid[-1]
        _, penult_pct = valid[-2]
        if low_pct < penult_pct:
            text = _option_text(low_opt)
            pct = _pct_str(low_opt)
            if text and pct:
                facts.append(f"最低占比为{text}（{pct}）")

    return facts


def build_aggregate_facts(question: dict, options: list[dict]) -> list[str]:
    """Generate top-2 aggregate fact, ONLY for explicit single-choice questions.

    Hard guard: 题干无 「（单选）」 标注一律视为 unknown，跳过合计。
    多选题中同一患者可重复选择，top-2 相加无业务含义，严禁生成。

    ``options`` 必须已按 pct 降序排好（调用 sorted_options 后传入）。
    """
    if detect_question_type(question) != "single":
        return []

    valid = [(opt, safe_pct(opt.get("pct"))) for opt in options]
    valid = [(o, p) for o, p in valid if p is not None]
    if len(valid) < 2:
        return []

    top_opt, top_pct = valid[0]
    second_opt, second_pct = valid[1]
    total = round(top_pct + second_pct, 1)
    if total <= 50 or total > 100:
        return []

    top_text = _option_text(top_opt)
    second_text = _option_text(second_opt)
    if not top_text or not second_text:
        return []

    total_str = str(int(total)) if total == int(total) else f"{total:.1f}"
    return [f"选择{top_text}和{second_text}的患者合计占比{total_str}%"]


__all__ = [
    "safe_pct",
    "safe_count",
    "detect_question_type",
    "sorted_options",
    "build_neutral_option_facts",
    "build_rank_facts",
    "build_aggregate_facts",
]
