"""Centralised preflight checks for report content + questionnaire.

Migrated from the standalone Skill's ``scripts/preflight_content.py``.
After the warning-first refactor:

  * **Errors (blockers):** structural issues, binding failures, meta
    conflicts, numeric self-consistency, factual citation errors,
    missing chapters/questions.
  * **Warnings (advisory):** content length, item count, label quality,
    quantification coverage, repeated filler, banned medical wording.

Warning-first invariants:
  * ``passed`` is driven **only** by ``not errs``.
  * Warnings use stable codes from :mod:`jskc_runtime.quality_policy`.
  * Every warning includes ``code``, ``severity``, ``location``,
    ``actual``, ``expected``, ``fix``, and ``message``.
  * Quality thresholds come from :data:`QUALITY_RANGES` (SSOT).
"""
from __future__ import annotations

import re
from typing import Any

from .facts_generator import has_numeric_tokens
from .quality_policy import (
    AI_NUMERIC_POLLUTION,
    CATEGORY_LABEL_REVIEW,
    CONTENT_COUNT_REVIEW,
    CONTENT_LENGTH_REVIEW,
    QUANTIFICATION_REVIEW,
    WORDING_REVIEW,
    QUALITY_RANGES,
)
from .question_binding import bind

# ---------------------------------------------------------------------------
BANNED_PHRASES = (
    "充分证明疗效", "疗效稳定可靠", "安全性极高",
    "符合临床指南", "无风险", "强效降压",
    "打造标杆性药品", "彻底治愈", "100%有效", "零副作用",
)

# Numeric tolerances (blockers)
PCT_VS_COUNT_TOL = 1.0       # |pct - count/total*100| <= 1.0pp
PCT_SUM_TOL_SINGLE = 1.5     # |sum(pct) - 100| <= 1.5pp for single-choice
COUNT_SUM_TOL_SINGLE = 1     # |sum(count) - total| <= 1 person for single-choice


def _char_len(s: str) -> int:
    return len((s or "").strip())


def _err(loc: str, actual: Any, expected: str, fix: str, **extra) -> dict:
    e = {
        "location": loc,
        "actual": actual,
        "expected": expected,
        "fix": fix,
        "message": f"{loc}：{actual!r}；{expected}；{fix}",
    }
    e.update(extra)
    return e


def _warn(loc: str, actual: Any, expected: str, fix: str, code: str, **extra) -> dict:
    w = {
        "code": code,
        "severity": "review_required",
        "location": loc,
        "actual": actual,
        "expected": expected,
        "fix": fix,
        "message": f"{loc}：{actual!r}；{expected}；{fix}",
    }
    w.update(extra)
    return w


# ---------------------------------------------------------------------------
# Citation validation (works on a single bound question) — ERRORS
# ---------------------------------------------------------------------------
PCT_RE = re.compile(r"(\d{1,3}(?:\.\d{1,2})?)\s*%")
COUNT_RE = re.compile(r"(\d{2,6})\s*(?:人|位|名)")
SOFT_QUANT = (
    "近七成", "近六成", "近八成", "近九成", "近半数", "近一半",
    "超过半数", "超过六成", "超过七成", "超过八成", "超过九成",
    "约半数", "约六成", "约七成", "约八成", "约九成",
    "过半", "多数", "大部分", "少数", "极少数",
)


def _pct_floats(binding: dict) -> list[float]:
    out = []
    for opt in binding.get("options", []):
        m = PCT_RE.match(str(opt.get("pct", "")).strip())
        if m:
            try:
                out.append(round(float(m.group(1)), 2))
            except Exception:
                pass
    return out


def _count_ints(binding: dict) -> list[int]:
    return [
        int(o["count"])
        for o in binding.get("options", [])
        if isinstance(o.get("count"), (int, float)) and not isinstance(o.get("count"), bool)
    ]


def _subset_sums(values: list[float]) -> set:
    sums = {0.0}
    for v in values:
        sums = sums | {round(s + v, 2) for s in sums}
    return sums


def _subset_int_sums(values: list[int]) -> set:
    sums = {0}
    for v in values:
        sums = sums | {s + v for s in sums}
    return sums


def _validate_citations(text: str, binding: dict, where: str) -> list[dict]:
    errs: list[dict] = []
    pct_vals = _pct_floats(binding)
    count_vals = _count_ints(binding)
    pct_pool = _subset_sums(pct_vals) if pct_vals else {0.0}
    count_pool = _subset_int_sums(count_vals) if count_vals else {0}

    for m in PCT_RE.finditer(text or ""):
        try:
            v = round(float(m.group(1)), 2)
        except Exception:
            continue
        if v == 0:
            continue
        if not any(abs(v - cand) <= 0.11 for cand in pct_pool):
            errs.append(_err(
                where, f"{v}%",
                "百分比必须等于真实选项值或选项子集合的合计（±0.11%）",
                "改用真实选项百分比，或改写为'近七成/超过六成'等概括",
            ))

    for m in COUNT_RE.finditer(text or ""):
        try:
            v = int(m.group(1))
        except Exception:
            continue
        total = binding.get("total") or 0
        if v < 10 or v == total:
            continue
        if v not in count_pool:
            errs.append(_err(
                where, f"{v}人",
                "人数必须等于真实选项的人数或子集合合计",
                "改用真实选项人数",
            ))
    return errs


def _has_data_token(text: str) -> bool:
    if PCT_RE.search(text or ""):
        return True
    if COUNT_RE.search(text or ""):
        return True
    return any(token in (text or "") for token in SOFT_QUANT)


# ---------------------------------------------------------------------------
# Quality checks — WARNINGS (advisory, not blocking)
# ---------------------------------------------------------------------------
def _check_length(text: str, range_key: str, where: str) -> list[dict]:
    lo, hi = QUALITY_RANGES[range_key]
    n = _char_len(text)
    if n < lo or n > hi:
        direction = "偏短" if n < lo else "偏长"
        return [_warn(
            where, f"长度={n}",
            f"建议字数范围 {lo}-{hi}（当前{n}字，{direction}）",
            "根据需要扩充或精简段落内容",
            code=CONTENT_LENGTH_REVIEW,
        )]
    return []


def _check_count(actual: int, range_key: str, where: str) -> list[dict]:
    lo, hi = (QUALITY_RANGES[range_key][0], QUALITY_RANGES[range_key][1])
    if isinstance(lo, int) and isinstance(hi, int) and not (lo <= actual <= hi):
        return [_warn(
            where, f"数量={actual}",
            f"建议 {lo}-{hi} 项（当前 {actual} 项）",
            "根据需要增减条目",
            code=CONTENT_COUNT_REVIEW,
        )]
    return []


def _check_banned(text: str, where: str) -> list[dict]:
    out = []
    for phrase in BANNED_PHRASES:
        if phrase in (text or ""):
            out.append(_warn(
                where, phrase, "避免使用绝对化医疗结论措辞",
                "改写为'本次样本结果显示……''受访患者反馈表明……'等表达",
                code=WORDING_REVIEW,
            ))
    return out


def _check_repeated_filler(text: str, where: str, warns: list) -> None:
    """Flag paragraphs where a filler sentence appears 3+ times."""
    sentences = re.split(r"[。；;]", text or "")
    counts: dict[str, int] = {}
    for s in sentences:
        s = s.strip()
        if len(s) < 10:
            continue
        counts[s] = counts.get(s, 0) + 1
    for s, n in counts.items():
        if n >= 3:
            warns.append(_warn(
                f"{where}.repeat_filler", s,
                f"同一句子重复 {n} 次",
                "去除重复填充句，确保文案逐段独立撰写",
                code=WORDING_REVIEW,
            ))
            break


# ---------------------------------------------------------------------------
# Question-level numeric self-consistency — ERRORS
# ---------------------------------------------------------------------------
def _check_numeric_consistency(binding: dict) -> tuple[list[dict], list[dict]]:
    """Return (errors, warnings). Warnings are for unconfigured question_type."""
    errs: list[dict] = []
    warns: list[dict] = []
    where = f"binding.{binding['theme_ref']}"
    options = binding.get("options", [])
    total = binding.get("total")
    qtype = binding.get("question_type")

    if not options:
        errs.append(_err(f"{where}.options", [], "至少 1 个选项", "检查问卷解析"))
        return errs, warns

    # Per-option range + pct ≈ count/total
    for i, opt in enumerate(options):
        loc = f"{where}.options[{i}]"
        m = PCT_RE.match(str(opt.get("pct", "")).strip())
        if not m:
            errs.append(_err(f"{loc}.pct", opt.get("pct"), "形如 '12.34%'", "检查解析输出"))
            continue
        try:
            pct_v = float(m.group(1))
        except Exception:
            errs.append(_err(f"{loc}.pct", opt.get("pct"), "可解析的百分数", "检查解析输出"))
            continue
        if pct_v < 0 or pct_v > 100:
            errs.append(_err(
                f"{loc}.pct", f"{pct_v}%",
                "百分比必须在 0%–100% 之间",
                "检查问卷数据；调整 4：禁止静默截断",
            ))
        cnt = opt.get("count")
        if total and isinstance(cnt, (int, float)) and not isinstance(cnt, bool):
            expected = (cnt / total) * 100.0
            if abs(pct_v - expected) > PCT_VS_COUNT_TOL:
                errs.append(_err(
                    f"{loc}", f"pct={pct_v}, count/total*100={expected:.2f}",
                    f"百分比与人数自洽（容差 ±{PCT_VS_COUNT_TOL}%）",
                    "校对问卷的人数与百分比",
                ))

    sum_pct = sum(
        float(PCT_RE.match(str(o.get("pct", "")).strip()).group(1))
        for o in options
        if PCT_RE.match(str(o.get("pct", "")).strip())
    )
    sum_count = sum(
        int(o["count"])
        for o in options
        if isinstance(o.get("count"), (int, float)) and not isinstance(o.get("count"), bool)
    )

    if qtype == "single":
        if abs(sum_pct - 100.0) > PCT_SUM_TOL_SINGLE:
            errs.append(_err(
                f"{where}.sum_pct", f"{sum_pct:.2f}%",
                f"单选题百分比合计必须 ≈100% (±{PCT_SUM_TOL_SINGLE}%)",
                "校对问卷题型或百分比",
            ))
        if total and abs(sum_count - total) > COUNT_SUM_TOL_SINGLE:
            errs.append(_err(
                f"{where}.sum_count", sum_count,
                f"单选题人数合计应等于 total={total} (±{COUNT_SUM_TOL_SINGLE})",
                "校对问卷人数",
            ))
    elif qtype == "multiple":
        pass
    else:
        warns.append({
            "code": "QUESTION_TYPE_REVIEW",
            "severity": "review_required",
            "location": f"{where}.question_type",
            "actual": qtype,
            "expected": "建议在 theme_library 中显式标注 'single' / 'multiple' 以启用合计硬校验",
            "fix": "在 data/theme_library.json 为该题配置 question_type",
            "message": f"{where}.question_type：未设置；建议标注 'single'/'multiple'",
            "sum_pct": round(sum_pct, 2),
            "sum_count": sum_count,
        })
    return errs, warns


# ---------------------------------------------------------------------------
def _check_meta_vs_body(content: dict, meta: dict, errs: list) -> None:
    """Catch hand-edited JSON where body text references a different
    region or period than what meta claims."""
    scan_fields = ["overview"] + [
        v for v in (content.get("background") or []) if isinstance(v, str)
    ]
    period = str(meta.get("survey_period") or "")
    region = str(meta.get("region") or "")

    if period:
        date_re = re.compile(r"\d{4}年\d{2}月\d{2}日[-~—]\d{2}月\d{2}日")
        for fld in scan_fields:
            for m in date_re.finditer(fld or ""):
                found = m.group(0)
                if found != period:
                    errs.append(_err(
                        "meta.survey_period vs body", found,
                        f"正文中出现的调研周期需与 meta.survey_period='{period}' 一致",
                        "统一元数据与正文，或使用 CLI --survey-period 自动替换",
                    ))
                    break

    if region:
        known = {"上海市","北京市","重庆市","天津市","江苏省","浙江省","广东省",
                 "山东省","河南省","四川省","南京市","苏州市","杭州市"}
        for fld in scan_fields:
            for cand in known:
                if cand == region:
                    continue
                if re.search(rf"(?<!\S){re.escape(cand)}(?!\S)", fld or ""):
                    errs.append(_err(
                        "meta.region vs body", cand,
                        f"正文中的地区 '{cand}' 需与 meta.region='{region}' 一致",
                        "统一元数据与正文，或使用 CLI --region 自动替换",
                    ))
                    break


# ---------------------------------------------------------------------------
def run_preflight(content: dict, questionnaire: dict, theme: dict) -> dict:
    errs: list[dict] = []
    warns: list[dict] = []

    meta = content.get("meta", {}) or {}

    # Metadata basics — ERRORS
    for key, label in (
        ("theme", "meta.theme"),
        ("product", "meta.product"),
        ("brand", "meta.brand"),
        ("region", "meta.region"),
        ("survey_period", "meta.survey_period"),
        ("service_provider", "meta.service_provider"),
    ):
        if not str(meta.get(key) or "").strip():
            errs.append(_err(label, meta.get(key), "非空字符串", "补齐元数据"))
    vc = meta.get("valid_count")
    if not isinstance(vc, int) or vc <= 0:
        errs.append(_err("meta.valid_count", vc, "正整数", "填写有效样本量"))

    # Meta vs body drift — ERRORS
    _check_meta_vs_body(content, meta, errs)

    # Theme hit — ERRORS
    if meta.get("theme") != theme["theme"]:
        errs.append(_err(
            "meta.theme", meta.get("theme"),
            f"必须精确等于主题库中的 '{theme['theme']}'",
            "对齐主题名（不要做模糊匹配）",
        ))

    # ---- BINDING (must precede content checks) — ERRORS ----
    binding_report = bind(theme, questionnaire)
    errs.extend(binding_report["errors"])
    bindings_by_ref = {b["theme_ref"]: b for b in binding_report["bindings"]}

    # Numeric self-consistency per bound question — ERRORS / warnings
    for b in binding_report["bindings"]:
        e, w = _check_numeric_consistency(b)
        errs.extend(e)
        warns.extend(w)
        # Total vs meta.valid_count (warn if differs >0.5%)
        if isinstance(vc, int) and b.get("total"):
            diff = abs(b["total"] - vc) / max(vc, 1)
            if diff > 0.005:
                warns.append({
                    "code": "BINDING_TOTAL_REVIEW",
                    "severity": "review_required",
                    "location": f"binding.{b['theme_ref']}.total",
                    "actual": b["total"],
                    "expected": f"建议接近 meta.valid_count={vc}（差异 >0.5%）",
                    "fix": "确认问卷题目与 valid_count 是否同一样本",
                    "message": (
                        f"binding.{b['theme_ref']}.total：{b['total']}；"
                        f"建议接近 meta.valid_count={vc}（差异 >0.5%）"
                    ),
                })

    # ---- Content quality checks — WARNINGS (advisory) ----

    # Overview
    warns += _check_length(content.get("overview", ""), "overview", "overview")
    warns += _check_banned(content.get("overview", ""), "overview")
    _check_repeated_filler(content.get("overview", ""), "overview", warns)
    ov = content.get("overview", "") or ""
    if str(meta.get("region", "")) and meta["region"] not in ov:
        warns.append(_warn(
            "overview.region", ov,
            f"建议明确出现地区 '{meta['region']}'",
            "在概述中使用与元数据一致的地区全称",
            code=WORDING_REVIEW,
        ))
    if isinstance(vc, int) and str(vc) not in ov:
        warns.append(_warn(
            "overview.valid_count", ov,
            f"建议明确出现有效样本量 {vc}",
            "在概述中提及有效样本量",
            code=QUANTIFICATION_REVIEW,
        ))

    # Background
    bg = content.get("background") or []
    if not isinstance(bg, list) or len(bg) == 0:
        errs.append(_err("background", bg, "至少 1 段", "补充背景段落"))
    else:
        warns += _check_count(len(bg), "background_count", "background")
        for i, p in enumerate(bg):
            warns += _check_length(p, "background_para", f"background[{i}]")
            warns += _check_banned(p, f"background[{i}]")
            _check_repeated_filler(p, f"background[{i}]", warns)

    # Objectives
    obj = content.get("objectives") or []
    if not isinstance(obj, list) or len(obj) == 0:
        errs.append(_err("objectives", obj, "至少 1 条", "补充调研目标"))
    else:
        warns += _check_count(len(obj), "objectives_count", "objectives")
        for i, p in enumerate(obj):
            warns += _check_length(p, "objective", f"objectives[{i}]")

    # Question analysis — keyed by theme.question_ref
    theme_refs = [q["question_ref"] for q in theme["questions"]]
    analysis = content.get("question_analysis") or {}
    if set(analysis.keys()) != set(theme_refs):
        missing = sorted(set(theme_refs) - set(analysis.keys()))
        extra = sorted(set(analysis.keys()) - set(theme_refs))
        errs.append(_err(
            "question_analysis",
            {"missing": missing, "extra": extra},
            f"必须覆盖主题库全部 {len(theme_refs)} 题，且不得多余",
            "补齐缺失题目；删除多余题目",
        ))

    for ref in theme_refs:
        block = analysis.get(ref) or {}
        b = bindings_by_ref.get(ref)

        intro = block.get("intro", "") or ""
        if has_numeric_tokens(intro):
            warns.append(_warn(
                f"question_analysis.{ref}.intro", intro[:80],
                "AI 题目引言不得包含百分比、人数或题号",
                "删除数字，改写为定性引入；该段已被自动移除",
                code=AI_NUMERIC_POLLUTION,
            ))
            block["intro"] = ""
        warns += _check_length(block.get("intro", ""), "question_intro", f"question_analysis.{ref}.intro")
        warns += _check_banned(block.get("intro", ""), f"question_analysis.{ref}.intro")

        labels = block.get("category_labels") or []
        expected_n = len(b["options"]) if b else None
        if expected_n is None:
            pass  # binding missing — already reported
        elif not isinstance(labels, list) or len(labels) != expected_n:
            errs.append(_err(
                f"question_analysis.{ref}.category_labels",
                f"len={len(labels) if isinstance(labels, list) else labels}",
                f"数量必须等于选项数 {expected_n}",
                "调整分类标签数量",
            ))
        else:
            seen = set()
            for j, lab in enumerate(labels):
                n = _char_len(lab)
                lo, hi = QUALITY_RANGES["category_label"]
                if n < lo or n > hi:
                    warns.append(_warn(
                        f"question_analysis.{ref}.category_labels[{j}]", lab,
                        f"建议标签字数 {lo}-{hi}（当前 {n} 字）",
                        "调整标签长度或合并/拆分",
                        code=CATEGORY_LABEL_REVIEW,
                    ))
                if lab in seen:
                    warns.append(_warn(
                        f"question_analysis.{ref}.category_labels[{j}]", lab,
                        "分类标签必须唯一", "人工重命名重复标签",
                        code=CATEGORY_LABEL_REVIEW,
                    ))
                seen.add(lab)

        insights = block.get("insights") or []
        if not isinstance(insights, list):
            errs.append(_err(
                f"question_analysis.{ref}.insights",
                f"type={type(insights).__name__}",
                "字符串数组",
                "将 insights 改为字符串数组",
            ))
        else:
            # Boundary refactor: AI interpretation must not contain numbers,
            # percentages or question numbers. Drop polluted paragraphs and
            # continue with review_required, because programmatic facts are
            # authoritative and sufficient for rendering.
            cleaned = []
            polluted = []
            for j, ins in enumerate(insights):
                if has_numeric_tokens(ins):
                    polluted.append((j, ins))
                else:
                    cleaned.append(ins)
            if polluted:
                for j, ins in polluted:
                    warns.append(_warn(
                        f"question_analysis.{ref}.insights[{j}]", ins[:80],
                        "AI 解释段不得包含百分比、人数或题号",
                        "删除数字，改写为定性解释；该段已被自动移除",
                        code=AI_NUMERIC_POLLUTION,
                    ))
                block["insights"] = cleaned
                insights = cleaned

            if len(insights) == 0:
                warns.append(_warn(
                    f"question_analysis.{ref}.insights",
                    "len=0",
                    "AI 未提供任何无数字解释段",
                    "程序事实段仍将渲染；建议补充定性解释",
                    code=QUANTIFICATION_REVIEW,
                ))
            elif b is not None:
                warns += _check_count(len(insights), "insights_count", f"question_analysis.{ref}.insights")
                data_paras = 0
                for j, ins in enumerate(insights):
                    warns += _check_length(ins, "insight", f"question_analysis.{ref}.insights[{j}]")
                    warns += _check_banned(ins, f"question_analysis.{ref}.insights[{j}]")
                    _check_repeated_filler(ins, f"question_analysis.{ref}.insights[{j}]", warns)
                    if _has_data_token(ins):
                        data_paras += 1
                min_data = QUALITY_RANGES["insights_with_data_min"]
                if data_paras < min_data:
                    warns.append(_warn(
                        f"question_analysis.{ref}.insights",
                        f"含数据段数={data_paras}",
                        f"建议至少 {min_data} 段含概括性量化词",
                        "在定性解释中加入'近七成/超过六成'等概括",
                        code=QUANTIFICATION_REVIEW,
                    ))

    # Summary
    summary = content.get("summary") or {}
    warns += _check_length(summary.get("overall", ""), "overall", "summary.overall")
    warns += _check_banned(summary.get("overall", ""), "summary.overall")

    def _check_titled_list(items, count_key, where, body_key="body"):
        e = []
        w = []
        if not isinstance(items, list) or len(items) == 0:
            e.append(_err(where, items, "至少 1 项", "补充内容"))
            return e, w
        w += _check_count(len(items), count_key, where)
        for i, it in enumerate(items):
            if not isinstance(it, dict):
                e.append(_err(f"{where}[{i}]", it, "对象", "改为 {{title,{body_key}}} 形式"))
                continue
            if not str(it.get("title", "")).strip():
                e.append(_err(f"{where}[{i}].title", it.get("title"), "非空", "补齐 title"))
            body = it.get(body_key)
            if body_key == "body":
                if not str(body or "").strip():
                    e.append(_err(f"{where}[{i}].body", body, "非空", "补齐 body"))
                else:
                    w += _check_banned(body, f"{where}[{i}].body")
        return e, w

    e, w = _check_titled_list(summary.get("strengths"), "strengths_count", "summary.strengths")
    errs += e; warns += w

    e, w = _check_titled_list(summary.get("gaps"), "gaps_count", "summary.gaps")
    errs += e; warns += w

    recs = summary.get("recommendations") or []
    if not isinstance(recs, list) or len(recs) == 0:
        errs.append(_err("summary.recommendations", recs, "至少 1 组", "补充建议"))
    else:
        warns += _check_count(len(recs), "recommendations_count", "summary.recommendations")
        a_lo, a_hi = QUALITY_RANGES["recommendation_actions_count"]
        for i, r in enumerate(recs):
            if not isinstance(r, dict):
                errs.append(_err(f"summary.recommendations[{i}]", r, "对象", "改为 {title,actions}"))
                continue
            if not str(r.get("title", "")).strip():
                errs.append(_err(f"summary.recommendations[{i}].title", r.get("title"), "非空", "补 title"))
            actions = r.get("actions") or []
            if not isinstance(actions, list) or len(actions) == 0:
                errs.append(_err(
                    f"summary.recommendations[{i}].actions", actions,
                    "至少 1 条具体措施", "补充 actions",
                ))
            elif not (a_lo <= len(actions) <= a_hi):
                warns.append(_warn(
                    f"summary.recommendations[{i}].actions", f"数量={len(actions)}",
                    f"建议 {a_lo}-{a_hi} 条具体措施（当前 {len(actions)} 条）",
                    "根据需要增减措施条数",
                    code=CONTENT_COUNT_REVIEW,
                ))

    e, w = _check_titled_list(summary.get("outlook"), "outlook_count", "summary.outlook")
    errs += e; warns += w

    return {
        "passed": not errs,
        "error_count": len(errs),
        "warning_count": len(warns),
        "errors": errs,
        "warnings": warns,
        "binding": binding_report,
        "theme": theme["theme"],
        "question_count": len(theme.get("questions", [])),
    }
