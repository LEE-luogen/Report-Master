"""Combine theme + questionnaire + content + bindings into a render payload.

Migrated from the standalone Skill's ``scripts/build_payload.py``.

Compared to the upstream Skill, this module enforces the strict
``category_labels`` guard requested by Phase 1: when a question's
analysis block does not provide a sufficient number of unique
``category_labels``, :func:`build` raises
:class:`jskc_runtime.errors.PayloadIntegrityError` instead of silently
falling back to ``分类N`` placeholders. This makes it impossible to
emit production output that bypasses :mod:`content_preflight`.

The previous behaviour (``f"分类{j+1}"`` fallback) is intentionally
removed; preflight produces the equivalent error before this code path
is reached, but the guard is duplicated here so that direct callers
(tests, ad-hoc integrations) cannot regress to a placeholder output.
"""
from __future__ import annotations

from typing import Any

from .errors import PayloadIntegrityError
from .facts_generator import generate_facts, validate_facts
from .question_binding import bind


def _validate_category_labels(qref: str, labels: list, expected: int) -> list[str]:
    """Strict guard: returns the validated label list or raises.

    Mirrors the constraint enforced by :func:`content_preflight.run_preflight`:
    labels must be a list of length ``expected`` containing non-empty
    strings. Length and duplicate-label quality findings are reported by
    preflight as non-blocking warnings.
    """
    if not isinstance(labels, list) or len(labels) != expected:
        raise PayloadIntegrityError(
            f"build_payload: question {qref} requires {expected} category_labels, "
            f"got {len(labels) if isinstance(labels, list) else labels!r}",
            location=f"question_analysis.{qref}.category_labels",
        )
    out: list[str] = []
    for j, lab in enumerate(labels):
        s = (str(lab) if lab is not None else "").strip()
        if not s:
            raise PayloadIntegrityError(
                f"build_payload: question {qref} category_labels[{j}] is empty",
                location=f"question_analysis.{qref}.category_labels[{j}]",
            )
        out.append(s)
    return out


def build(content: dict, questionnaire: dict, theme: dict) -> dict:
    meta = content.get("meta", {}) or {}
    analysis = content.get("question_analysis", {}) or {}

    binding_report = bind(theme, questionnaire)
    bindings_by_ref = {b["theme_ref"]: b for b in binding_report["bindings"]}

    cover = {
        "theme_short": meta.get("theme", ""),
        "region": meta.get("region", ""),
        "period": meta.get("survey_period", ""),
        "service_provider": meta.get("service_provider", ""),
        "product": meta.get("product", ""),
        "brand": meta.get("brand", ""),
    }
    survey_info = {
        "region": meta.get("region", ""),
        "product": meta.get("product", ""),
        "brand": meta.get("brand", ""),
        "valid_count": meta.get("valid_count", 0),
        "survey_period": meta.get("survey_period", ""),
        "process": "明确主题目标→确定问卷调研方式并分配任务→发放问卷→回收统计分析→解读结果形成报告",
    }

    dimensions = []
    for dim in theme["dimensions"]:
        questions: list[dict] = []
        for qref in dim["question_refs"]:
            tq = next(q for q in theme["questions"] if q["question_ref"] == qref)
            b = bindings_by_ref.get(qref)
            ablock = analysis.get(qref, {}) or {}
            options = b["options"] if b else []
            raw_labels = ablock.get("category_labels", []) or []
            # Strict guard — no '分类N' fallback may reach production output.
            if b is None:
                # binding failure: caller is expected to have stopped at
                # preflight. Surface the error explicitly.
                raise PayloadIntegrityError(
                    f"build_payload: question {qref} has no binding; preflight must reject before build",
                    location=f"binding.{qref}",
                )
            labels = _validate_category_labels(qref, raw_labels, len(options))
            rows = []
            for j, opt in enumerate(options):
                rows.append({
                    "category": labels[j],
                    "criteria": opt.get("text", ""),
                    "count": opt.get("count", 0),
                    "pct": opt.get("pct", ""),
                })
            facts = generate_facts(b)
            fact_errs = validate_facts(facts, b)
            if fact_errs:
                raise PayloadIntegrityError(
                    f"programmatic facts for {qref} contain non-authoritative numbers: "
                    + "; ".join(e["actual"] for e in fact_errs),
                    location=f"facts.{qref}",
                )
            questions.append({
                "ref": qref,
                "display_number": tq["display_number"],
                "source_number": tq["source_question_number"],
                "questionnaire_number": b["questionnaire_number"],
                "analysis_title": tq["analysis_title"],
                "question_text": tq["question_text"],
                "intro": ablock.get("intro", ""),
                "facts": facts,
                "table_header": ["分类", "评价标准", "患者人数", "占比"],
                "rows": rows,
                "insights": ablock.get("insights", []) or [],
            })
        dimensions.append({
            "dimension_id": dim["dimension_id"],
            "dimension_name": dim["dimension_name"],
            "intro": "",
            "questions": questions,
        })

    summary = content.get("summary", {}) or {}

    payload = {
        "meta": meta,
        "cover": cover,
        "overview": content.get("overview", ""),
        "background": list(content.get("background", []) or []),
        "objectives": list(content.get("objectives", []) or []),
        "survey_info": survey_info,
        "dimensions": dimensions,
        "summary": {
            "overall": summary.get("overall", ""),
            "strengths": list(summary.get("strengths", []) or []),
            "gaps": list(summary.get("gaps", []) or []),
            "recommendations": list(summary.get("recommendations", []) or []),
            "outlook": list(summary.get("outlook", []) or []),
        },
        "theme": {
            "theme": theme["theme"],
            "brand": theme["brand"],
            "product": theme["product"],
            "dimension_count": len(theme["dimensions"]),
            "question_count": len(theme["questions"]),
        },
        "binding_passed": binding_report["passed"],
    }
    return payload
