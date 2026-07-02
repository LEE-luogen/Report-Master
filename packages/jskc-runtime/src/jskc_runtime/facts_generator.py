"""Authoritative fact paragraph generation for bound questions.

After the boundary refactor, **programs** own all question numbers,
options, counts and percentages; AI only supplies interpretation,
judgement and recommendations. This module builds the canonical fact
paragraph that is injected into the render payload and rendered before
any AI interpretation.
"""
from __future__ import annotations

import re
from typing import Any


def _pct_value(pct: Any) -> float | None:
    """Parse a percentage string/value into a float, or None."""
    if pct is None:
        return None
    s = str(pct).strip().replace("%", "")
    try:
        return float(s)
    except (ValueError, TypeError):
        return None


def _count_value(count: Any) -> int | None:
    """Parse a count into an int, or None."""
    if isinstance(count, bool):
        return None
    if isinstance(count, (int, float)):
        try:
            return int(count)
        except (ValueError, TypeError):
            return None
    if isinstance(count, str):
        s = count.strip()
        if not s:
            return None
        try:
            return int(float(s))
        except (ValueError, TypeError):
            return None
    return None


def generate_facts(binding: dict[str, Any]) -> str:
    """Return an authoritative fact paragraph for a bound question.

    The paragraph contains:
      * total respondents
      * each option's text, count and percentage
      * the highest and lowest items

    All numbers are derived from the binding's ``options`` list, which
    has already passed numeric self-consistency checks.
    """
    options = binding.get("options", []) or []
    total = binding.get("total")
    analysis_title = binding.get("analysis_title", "")

    parsed = []
    for opt in options:
        text = str(opt.get("text", "") or "").strip()
        count = _count_value(opt.get("count"))
        pct = _pct_value(opt.get("pct"))
        pct_str = f"{pct:.2f}%" if pct is not None else str(opt.get("pct", "") or "")
        count_str = str(count) if count is not None else str(opt.get("count", "") or "")
        parsed.append({
            "text": text,
            "count": count,
            "count_str": count_str,
            "pct": pct,
            "pct_str": pct_str,
        })

    if not parsed:
        return f"本题{analysis_title}暂无选项数据。"

    total_str = str(total) if total is not None else "—"

    # Sort by count desc for main distribution; tie-break by pct desc.
    sorted_opts = sorted(
        parsed,
        key=lambda o: (o["count"] if o["count"] is not None else 0, o["pct"] if o["pct"] is not None else 0.0),
        reverse=True,
    )

    parts = []
    for opt in sorted_opts:
        parts.append(f"{opt['text']}（{opt['count_str']}人，{opt['pct_str']}）")
    distribution = "；".join(parts)

    high = sorted_opts[0]
    low = sorted_opts[-1]

    para = (
        f"本题共{total_str}人作答。{analysis_title}方面，"
        f"各选项分布为：{distribution}。其中，{high['text']}占比最高（{high['pct_str']}），"
        f"{low['text']}占比最低（{low['pct_str']}）。"
    )
    return para


def has_numeric_tokens(text: str) -> bool:
    """Detect numeric tokens that AI interpretation must not contain.

    Matches:
      * percentages (e.g. 12.34%, 12.34 %)
      * counts with 人/位/名 (e.g. 123人, 1234人)
      * standalone digits that look like question numbers or counts
        (2+ digits, excluding years like 2024)
    """
    if not text:
        return False
    # Percentages
    if re.search(r"\d{1,3}(?:\.\d{1,2})?\s*%", text):
        return True
    # Counts with person unit
    if re.search(r"\d{2,6}\s*(?:人|位|名)", text):
        return True
    # Standalone 2+ digit numbers (not part of a year 20xx)
    if re.search(r"(?<!20)\b\d{2,6}\b(?!\s*年)", text):
        return True
    return False


# Reusable patterns for fact validation.
PCT_RE = re.compile(r"(\d{1,3}(?:\.\d{1,2})?)\s*%")
COUNT_RE = re.compile(r"(\d{2,6})\s*(?:人|位|名)")


def _pct_floats(binding: dict[str, Any]) -> list[float]:
    out = []
    for opt in binding.get("options", []) or []:
        m = PCT_RE.match(str(opt.get("pct", "")).strip())
        if m:
            try:
                out.append(round(float(m.group(1)), 2))
            except Exception:
                pass
    return out


def _count_ints(binding: dict[str, Any]) -> list[int]:
    out = []
    for opt in binding.get("options", []) or []:
        raw = opt.get("count")
        v = _count_value(raw)
        if v is not None:
            out.append(v)
    return out


def _subset_sums(values: list[float]) -> set[float]:
    sums = {0.0}
    for v in values:
        sums = sums | {round(s + v, 2) for s in sums}
    return sums


def _subset_int_sums(values: list[int]) -> set[int]:
    sums = {0}
    for v in values:
        sums = sums | {s + v for s in sums}
    return sums


def validate_facts(facts_text: str, binding: dict[str, Any]) -> list[dict]:
    """Validate that numeric citations in a fact paragraph are authoritative.

    Every percentage and count in ``facts_text`` must be derivable from the
    bound question's options (single value or subset sum). Returns a list of
    error dicts; empty list means the fact paragraph is clean.
    """
    errs: list[dict] = []
    pct_vals = _pct_floats(binding)
    count_vals = _count_ints(binding)
    pct_pool = _subset_sums(pct_vals) if pct_vals else {0.0}
    count_pool = _subset_int_sums(count_vals) if count_vals else {0}

    for m in PCT_RE.finditer(facts_text or ""):
        try:
            v = round(float(m.group(1)), 2)
        except Exception:
            continue
        if v == 0:
            continue
        if not any(abs(v - cand) <= 0.11 for cand in pct_pool):
            errs.append({
                "location": "facts",
                "actual": f"{v}%",
                "expected": "百分比必须等于真实选项值或选项子集合的合计",
                "fix": "使用权威绑定数据重新生成事实段",
            })

    for m in COUNT_RE.finditer(facts_text or ""):
        try:
            v = int(m.group(1))
        except Exception:
            continue
        total = binding.get("total") or 0
        if v < 10 or v == total:
            continue
        if v not in count_pool:
            errs.append({
                "location": "facts",
                "actual": f"{v}人",
                "expected": "人数必须等于真实选项的人数或子集合合计",
                "fix": "使用权威绑定数据重新生成事实段",
            })

    return errs
