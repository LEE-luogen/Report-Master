"""Kangcai content producer.

Generates structured content conforming to jiangsu-kangcai-content-v1 schema.
Uses the report-payload semantic approach instead of AI draft JSON.
"""
from __future__ import annotations

import re
from typing import Any

from scripts.profile_registry import ProfileEntry, register_profile


def _normalize_space(text: str) -> str:
    """Normalize whitespace in text."""
    return re.sub(r"\s+", " ", str(text)).strip()


def _build_question_table(question: dict[str, Any]) -> dict[str, Any]:
    """Build a table from question options.

    Returns {"headers": [...], "rows": [[...], ...]}.
    """
    headers = ["分类", "评价标准", "患者人数", "占比"]
    rows = []
    for option in question.get("options", []):
        text = _normalize_space(option.get("text", ""))
        count_raw = option.get("count", "")
        try:
            count = str(int(float(str(count_raw))))
        except (ValueError, TypeError):
            count = str(count_raw)
        pct = _normalize_space(str(option.get("pct", "")))
        rows.append([text, text, count, pct])
    return {"headers": headers, "rows": rows}


def _build_dimensions(questionnaire: dict[str, Any]) -> list[dict[str, Any]]:
    """Build dimensions from questionnaire data.

    Groups questions into dimensions based on question numbering.
    Each dimension contains questions with tables and insights.
    """
    questions = questionnaire.get("questions", [])
    if not questions:
        return []

    # Group questions by dimension (every 5 questions = 1 dimension)
    dimensions = []
    dim_size = 5
    for dim_idx in range(0, len(questions), dim_size):
        dim_questions = questions[dim_idx : dim_idx + dim_size]
        dim_ref = f"d{len(dimensions) + 1:02d}"
        dim_name = f"维度{len(dimensions) + 1}"

        built_questions = []
        for q_idx, question in enumerate(dim_questions):
            q_number = question.get("number", dim_idx + q_idx + 1)
            q_ref = f"q{q_number:02d}"
            q_text = _normalize_space(question.get("question", ""))
            table = _build_question_table(question)

            built_questions.append(
                {
                    "question_ref": q_ref,
                    "source_number": q_number,
                    "display_number": q_idx + 1,
                    "analysis_title": f"题目{q_number}分析",
                    "question_text": q_text,
                    "table": table,
                    "insights": [f"针对题目{q_number}的分析洞察。"],
                }
            )

        dimensions.append(
            {
                "dimension_ref": dim_ref,
                "name": dim_name,
                "questions": built_questions,
            }
        )

    return dimensions


def _extract_overview_from_content(content: dict[str, Any]) -> str:
    """Extract overview text from markdown content if available."""
    paragraphs = content.get("overview", []) or content.get("preface", [])
    if paragraphs:
        text = "\n".join(str(p) for p in paragraphs if str(p).strip())
        if text.strip():
            return text.strip()
    return ""


def _extract_background_from_content(content: dict[str, Any]) -> list[str]:
    """Extract background paragraphs from markdown content if available."""
    paragraphs = content.get("background", []) or content.get("project_background", [])
    if paragraphs:
        return [str(p).strip() for p in paragraphs if str(p).strip()]
    return []


def _extract_objectives_from_content(content: dict[str, Any]) -> list[str]:
    """Extract objectives from markdown content if available."""
    # Try to find objectives in various possible sections
    for key in ["objectives", "goals", "purpose"]:
        paragraphs = content.get(key, [])
        if paragraphs:
            return [str(p).strip() for p in paragraphs if str(p).strip()]
    # Fallback: extract from summary recommendations if present
    summary = content.get("summary", {})
    recs = summary.get("recommendations", [])
    if recs:
        return [str(r).strip() for r in recs if str(r).strip()]
    return []


def _extract_insights_from_content(content: dict[str, Any], q_number: int) -> list[str]:
    """Extract insights for a specific question from markdown content."""
    # Try to find analysis sections that mention this question
    result_analysis = content.get("result_analysis", [])
    insights: list[str] = []
    for section in result_analysis:
        subtopics = section.get("subtopics", [])
        for subtopic in subtopics:
            refs = subtopic.get("question_refs", [])
            # Match by question number (e.g., q01 -> 1)
            for ref in refs:
                try:
                    ref_num = int(ref.replace("q", "").replace("Q", ""))
                    if ref_num == q_number:
                        paragraphs = subtopic.get("paragraphs", [])
                        for p in paragraphs:
                            text = str(p).strip()
                            if text:
                                insights.append(text)
                except (ValueError, TypeError):
                    continue
    return insights if insights else []


def _extract_summary_from_content(content: dict[str, Any]) -> dict[str, Any]:
    """Extract summary fields from markdown content if available."""
    summary = content.get("summary", {})
    return {
        "overall": _first_nonempty(
            summary.get("overall", []),
            summary.get("overall_analysis", []),
        ),
        "strengths": _to_list(summary.get("strengths", [])),
        "gaps": _to_list(summary.get("gaps", [])),
        "recommendations": _to_list(summary.get("recommendations", [])),
        "outlook": _to_list(summary.get("outlook", [])),
    }


def _first_nonempty(*candidates: Any) -> str:
    for c in candidates:
        if isinstance(c, list):
            for item in c:
                text = str(item).strip()
                if text:
                    return text
        elif isinstance(c, str) and c.strip():
            return c.strip()
    return ""


def _to_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    return []


def kangcai_preflight(
    meta: dict,
    content: dict,
    *,
    questionnaire: dict | None = None,
    sample_size: int | None = None,
    survey_period: str | None = None,
) -> dict:
    """Kangcai-specific preflight.

    Checks Kangcai contract requirements only:
      - basic metadata (product, region) present
      - survey_period present (front matter or kwarg)
      - questionnaire has questions
      - sample_size is either provided explicitly or derivable from
        question totals; if neither, fail with VALIDATION_ERROR so the
        problem surfaces here, not during Word rendering

    Does NOT check Fix-JLK specific requirements (key_issue_question_refs,
    5.1 analysis, chart requirements, attachments).
    """
    try:
        from error_codes import ErrorCode, ErrorItem
    except ImportError:
        from scripts.error_codes import ErrorCode, ErrorItem

    errors: list[str] = []
    errors_structured: list[dict] = []
    checks: list[dict] = []

    def record(
        name: str,
        passed: bool,
        message: str = "",
        *,
        code: str | None = None,
        field: str | None = None,
    ) -> None:
        checks.append({"name": name, "status": "passed" if passed else "failed", "message": message})
        if passed:
            return
        if message:
            errors.append(message)
        if code:
            item = ErrorItem(code=code, message=message or name).to_dict()
            if field:
                item["field"] = field
            errors_structured.append(item)

    # Basic metadata checks
    product = meta.get("product") or meta.get("品种")
    record(
        "product",
        bool(product),
        "缺少 product（front matter 中需提供 product 或 品种）",
        code=ErrorCode.MISSING_METADATA,
        field="meta.product",
    )

    region = meta.get("region") or meta.get("地区")
    record(
        "region",
        bool(region),
        "缺少 region（front matter 中需提供 region 或 地区）",
        code=ErrorCode.MISSING_METADATA,
        field="meta.region",
    )

    # survey_period must be present so the renderer can produce a date line.
    survey_period_value = survey_period or meta.get("survey_period") or meta.get("调研时间")
    record(
        "survey_period",
        bool(survey_period_value),
        "缺少 survey_period（front matter 或参数中需提供调研时间段）",
        code=ErrorCode.MISSING_METADATA,
        field="meta.survey_period",
    )

    # Questionnaire check
    questions = (questionnaire.get("questions", []) if questionnaire else []) or []
    record(
        "questionnaire",
        len(questions) > 0,
        "问卷数据缺少题目",
        code=ErrorCode.MISSING_METADATA,
        field="questionnaire.questions",
    )

    # sample_size: explicit input wins; otherwise we MUST be able to derive
    # it from the question totals. Failing here is correct — we do not want
    # the Word renderer to discover this gap downstream.
    derived = _derive_sample_size_from_questionnaire(questionnaire)
    effective_sample = sample_size if sample_size is not None else derived
    record(
        "sample_size",
        effective_sample is not None and effective_sample > 0,
        "无法确定 sample_size：请显式传入 sample_size，或确保问卷题目的 total 字段不为空",
        code=ErrorCode.MISSING_METADATA,
        field="meta.sample_size",
    )

    result = {
        "status": "failed" if errors else "passed",
        "errors": errors,
        "errors_structured": errors_structured,
        "warnings": [],
        "checks": checks,
        "derived": {
            "sample_size": effective_sample,
            "sample_size_source": (
                "explicit" if sample_size is not None
                else ("questionnaire_total" if derived is not None else None)
            ),
        },
    }
    if errors:
        from scripts.build_payload import PreflightError
        raise PreflightError(errors, result, errors_structured=errors_structured)
    return result


def _derive_sample_size_from_questionnaire(questionnaire: dict | None) -> int | None:
    """Derive a single sample size from the questionnaire option totals.

    Each questionnaire question has a ``total`` field (string or int). When all
    non-empty totals agree, return that integer; otherwise return ``None`` so
    the caller can decide whether to fail loud or use an explicit value.
    """
    if not questionnaire:
        return None
    totals: list[int] = []
    for q in questionnaire.get("questions", []) or []:
        raw = q.get("total")
        if raw in (None, "", 0):
            continue
        try:
            totals.append(int(str(raw).strip()))
        except (ValueError, TypeError):
            continue
    if not totals:
        return None
    # Use the max — questions with skip logic may have lower totals; the
    # overall sample size is bounded above by the maximum question total.
    return max(totals)


def _format_kangcai_survey_period(survey_period: str) -> str:
    """Normalise a survey period string for display.

    Accepts inputs like:
      - "2026年5月1日——2026年5月31日"  → "2026年5月1日-5月31日"
      - "2026-05-01——2026-05-31"     → unchanged minus the double dash
      - "2026年5月"                   → unchanged
    The goal is to drop the literal "——" (full-width double dash) used in
    the upstream contract so the rendered Word file looks human.
    """
    if not survey_period:
        return ""
    text = str(survey_period).strip()
    if "——" in text:
        text = text.replace("——", "-")
    return text


def generate_kangcai_content(
    questionnaire: dict[str, Any],
    meta: dict[str, Any],
    content: dict[str, Any],
    **kwargs: Any,
) -> dict[str, Any]:
    """Generate structured content for Kangcai profile.

    This producer generates content conforming to jiangsu-kangcai-content-v1 schema.
    Uses the report-payload semantic approach, enriched with any available
    AI draft content from the markdown.

    Args:
        questionnaire: Parsed questionnaire data
        meta: Report metadata from markdown frontmatter
        content: Parsed markdown content sections
        **kwargs: Additional parameters (product, region, survey_period, etc.)
    """
    product = kwargs.get("product") or meta.get("product") or ""
    region = kwargs.get("region") or meta.get("region") or ""
    survey_period = kwargs.get("survey_period") or meta.get("survey_period") or ""
    explicit_sample = kwargs.get("sample_size")
    derived_sample = _derive_sample_size_from_questionnaire(questionnaire)
    sample_size = explicit_sample if explicit_sample is not None else derived_sample
    theme = kwargs.get("theme") or meta.get("theme") or ""
    service_unit = kwargs.get("service_unit") or meta.get("service_unit") or "江苏康彩"

    survey_period_display = _format_kangcai_survey_period(survey_period)

    # Build report_meta — must include every field the renderer needs so
    # KangcaiRenderer never has to peek at envelope.meta.
    report_meta = {
        "theme": theme or f"{product}患者用药体验调研",
        "brand": "江苏康彩",
        "service_provider": service_unit,
        "product": product,
        "region": region,
        "survey_period": survey_period,
        "survey_period_display": survey_period_display,
        "sample_size": sample_size,
    }

    # Build dimensions from questionnaire, enriching with draft content if available
    dimensions = _build_dimensions(questionnaire)
    for dim in dimensions:
        for q in dim.get("questions", []):
            q_number = q.get("source_number", 0)
            insights = _extract_insights_from_content(content, q_number)
            if insights:
                q["insights"] = insights

    # Extract content from draft when available, fallback to defaults
    overview = _extract_overview_from_content(content)
    if not overview:
        overview = f"本报告旨在分析{product}患者用药体验，为产品优化提供数据支持。"

    background = _extract_background_from_content(content)
    if not background:
        background = [
            f"本次调研覆盖{region}地区，调研时间为{survey_period_display or survey_period}。",
            f"共收集有效问卷{sample_size or '多'}份，全面了解患者用药体验。",
        ]

    objectives = _extract_objectives_from_content(content)
    if not objectives:
        objectives = [
            f"了解{product}患者用药体验和满意度。",
            "分析患者用药过程中的痛点和需求。",
            "为产品优化和服务提升提供数据支持。",
        ]

    summary_data = _extract_summary_from_content(content)
    summary = {
        "overall": summary_data.get("overall") or f"综合分析{product}患者用药体验，整体表现良好。",
        "strengths": summary_data.get("strengths") or ["患者对产品疗效认可度较高。", "产品安全性得到患者信任。"],
        "gaps": summary_data.get("gaps") or ["部分患者反馈用药便利性有待提升。", "患者对产品信息获取渠道了解不足。"],
        "recommendations": summary_data.get("recommendations") or ["优化产品包装和用药指导。", "加强患者教育和用药指导服务。"],
        "outlook": summary_data.get("outlook") or ["持续关注患者需求，提升产品竞争力。", "加强医患沟通，提高患者用药依从性。"],
    }

    # Build content structure
    kangcai_content = {
        "report_meta": report_meta,
        "overview": overview,
        "background": background,
        "objectives": objectives,
        "dimensions": dimensions,
        "summary": summary,
        "survey_info": {
            "sample_size": sample_size,
            "survey_period": survey_period,
            "survey_period_display": survey_period_display,
            "region": region,
            "question_count": len(questionnaire.get("questions", []) or []),
        },
    }

    # Build envelope
    return {
        "contract_version": "report-content-envelope-v1",
        "profile_id": "jiangsu-kangcai-patient-questionnaire",
        "profile_version": "1.0.0",
        "content_schema": "jiangsu-kangcai-content-v1",
        "meta": {
            "report_title": f"{product}患者问卷调研报告",
            "product": product,
            "region": region,
            "survey_period": survey_period,
            "survey_period_display": survey_period_display,
            "sample_size": sample_size,
            "theme": theme or f"{product}患者用药体验调研",
            "service_provider": service_unit,
            "template_type": "kangcai-patient-questionnaire",
        },
        "content": kangcai_content,
        "quality": {
            "status": "passed",
            "errors": [],
            "warnings": [],
        },
    }


# Register the Kangcai profile
register_profile(
    ProfileEntry(
        profile_id="jiangsu-kangcai-patient-questionnaire",
        display_name="江苏康彩患者问卷报告",
        producer=generate_kangcai_content,
        content_schema="jiangsu-kangcai-content-v1",
        preflight=kangcai_preflight,
        markdown_generator=lambda *args, **kwargs: _kangcai_generate_markdown(
            *args, **kwargs
        ),
        markdown_stream_generator=lambda *args, **kwargs: _kangcai_stream_markdown(
            *args, **kwargs
        ),
    ),
    set_default=False,
)


# ──────────────────────────── Kangcai-specific markdown generation ────────────────────────────
#
# 康彩品类有自己的契约：不需要 Fix-JLK 的「重点问题/5.1/图表」要求，因此
# 不能直接复用 scripts.generate_markdown 的 prompt。下面是一套独立的康彩
# 流式生成器，沿用同一个 OpenAI streaming 客户端，但 prompt 与 finalize
# 都按康彩契约定义。


def _format_kangcai_questionnaire(questionnaire: dict) -> str:
    lines: list[str] = []
    for q in questionnaire.get("questions", []) or []:
        number = q.get("number", "?")
        text = _normalize_space(q.get("question", ""))
        total = q.get("total", "")
        lines.append(f"题目 {number}: {text}")
        if total:
            lines.append(f"  有效样本: {total}")
        for opt in q.get("options", []) or []:
            opt_text = _normalize_space(opt.get("text", ""))
            count = opt.get("count", "")
            pct = opt.get("pct", "")
            lines.append(f"  - {opt_text}: {count}人 ({pct})")
        lines.append("")
    return "\n".join(lines)


def _build_kangcai_system_prompt() -> str:
    return """你是江苏康彩患者问卷调研报告撰写者。请根据问卷数据生成符合康彩契约的 markdown 报告。

## 康彩契约要点

### 标题层级
- 顶层报告章节（前言/项目背景/项目开展情况/问卷说明/问卷结果分析/调研结果总结）使用 `##`
- 维度章节使用 `###`，格式如 `### 维度1：满意度评价`
- 单题分析使用 `####`，如 `#### 题目1分析`
- 禁止使用 `#` 一级标题

### Front Matter 必填字段
```yaml
---
product: （品种名）
region: （地区名）
survey_period: （调研时间段）
theme: （主题名）
sample_size: （样本量）
---
```

### 正文章节要求

#### 前言（2-3 段）
- 介绍调研产品背景、患者用药体验的重要性
- 说明调研目的与价值

#### 项目背景（2-3 段）
- 描述疾病背景与产品定位
- 说明调研地区与时间

#### 项目开展情况（1-2 段）
- 简述调研方法、样本规模

#### 问卷说明（1-2 段）
- 概述问卷设计逻辑与覆盖范围

#### 问卷结果分析（核心章节）
- 按维度组织，每个维度一个 `###`
- 维度下每道题一个 `#### 题目N分析`，附数据洞察
- 分析正文必须包含具体百分比数字
- 使用「整体看/数据显示/反映出」等分析性表达

#### 调研结果总结
- 总体评价
- 优势亮点
- 改进空间
- 建议措施
- 未来展望

### 严格禁止
- 不得包含「重点问题分析」「5.1」等 Fix-JLK 专属章节
- 不得使用 A./B./C. 等字母选项标签，只能使用中文语义表述
- 不得出现营销文案或空泛套话
"""


def _build_kangcai_user_prompt(
    questionnaire: dict,
    *,
    product: str,
    region: str,
    survey_period: str,
    sample_size: int | None,
    service_unit: str | None,
    theme: str | None,
) -> str:
    questionnaire_text = _format_kangcai_questionnaire(questionnaire)
    return f"""请根据以下信息生成完整的 report_content.md 文件（康彩契约）。

## 元数据
- 品种: {product}
- 地区: {region}
- 主题: {theme or product + "患者用药体验调研"}
- 调研时间: {survey_period}
- 有效样本数: {sample_size or ""}
- 服务商: {service_unit or ""}

## 问卷原始数据
{questionnaire_text}

## 输出要求
请直接输出完整的 report_content.md 内容，包含 YAML front matter 和所有章节。
不要输出任何解释或说明，只输出 markdown 内容。
"""


def _finalize_kangcai_markdown(
    markdown: str,
    *,
    product: str,
    region: str,
    survey_period: str,
    sample_size: int | None,
    theme: str | None,
) -> str:
    markdown = markdown.strip()
    # 去除残留的 markdown 围栏
    if markdown.startswith("```markdown"):
        markdown = markdown[len("```markdown"):].strip()
    if markdown.startswith("```"):
        markdown = markdown[3:].strip()
    if markdown.endswith("```"):
        markdown = markdown[:-3].strip()
    # 模型若忘记写 front matter，补齐康彩必备字段（不含 key_issue_question_refs）
    if not markdown.startswith("---"):
        front = (
            "---\n"
            f"product: {product}\n"
            f"region: {region}\n"
            f"survey_period: {survey_period}\n"
            f"theme: {theme or ''}\n"
            f"sample_size: {sample_size or ''}\n"
            "---\n\n"
        )
        markdown = front + markdown
    return markdown


def _kangcai_stream_markdown(
    questionnaire: dict,
    *,
    product: str,
    region: str,
    survey_period: str,
    sample_size: int | None = None,
    service_unit: str | None = None,
    theme: str | None = None,
    **_ignored: object,
):
    """康彩专属流式 markdown 生成器。

    与公共 ``stream_report_content_markdown`` 同构地 yield
    ``("delta", text)`` 与 ``("completed", final)``，但 prompt 与
    finalize 均按康彩契约定义，不引用 Fix-JLK 的重点问题/5.1。
    ``key_issue_question_refs`` 会被显式吸收并丢弃。
    """
    import os

    try:
        from scripts.generate_markdown import DRAFT_TEMPERATURE
    except ImportError:
        from generate_markdown import DRAFT_TEMPERATURE  # type: ignore

    api_key = os.environ.get("OPENAI_API_KEY", "")
    base_url = os.environ.get("OPENAI_BASE_URL", "https://api.deepseek.com")
    model = os.environ.get("OPENAI_MODEL", "deepseek-v4-pro")

    system_prompt = _build_kangcai_system_prompt()
    user_prompt = _build_kangcai_user_prompt(
        questionnaire,
        product=product,
        region=region,
        survey_period=survey_period,
        sample_size=sample_size,
        service_unit=service_unit,
        theme=theme,
    )

    try:
        from openai import OpenAI
    except ImportError:
        raise ValueError("openai Python 包未安装。请运行: pip install openai")

    client = OpenAI(api_key=api_key, base_url=base_url)

    try:
        stream = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=DRAFT_TEMPERATURE,
            max_tokens=16000,
            stream=True,
        )
    except Exception as exc:
        raise ValueError(f"OpenAI API 调用失败: {exc}") from exc

    raw_chunks: list[str] = []
    try:
        for event in stream:
            try:
                choices = getattr(event, "choices", None) or []
                if not choices:
                    continue
                delta = getattr(choices[0], "delta", None)
                text = None
                if delta is not None:
                    text = getattr(delta, "content", None)
                if text is None and isinstance(choices[0], dict):
                    text = choices[0].get("delta", {}).get("content")  # type: ignore[index]
                if text:
                    raw_chunks.append(text)
                    yield ("delta", text)
            except Exception:
                continue
    except Exception as exc:
        raise ValueError(f"OpenAI 流式响应中断: {exc}") from exc

    raw_markdown = "".join(raw_chunks)
    if not raw_markdown.strip():
        raise ValueError("OpenAI 流式响应为空，无可用草稿")
    final = _finalize_kangcai_markdown(
        raw_markdown,
        product=product,
        region=region,
        survey_period=survey_period,
        sample_size=sample_size,
        theme=theme,
    )
    if not final.strip():
        raise ValueError("OpenAI 流式响应为空，无可用草稿")
    yield ("completed", final)


def _kangcai_generate_markdown(
    questionnaire: dict,
    *,
    product: str,
    region: str,
    survey_period: str,
    sample_size: int | None = None,
    service_unit: str | None = None,
    theme: str | None = None,
    **_ignored: object,
) -> str:
    """康彩专属同步 markdown 生成器：聚合流式生成器。"""
    final = None
    for kind, payload in _kangcai_stream_markdown(
        questionnaire,
        product=product,
        region=region,
        survey_period=survey_period,
        sample_size=sample_size,
        service_unit=service_unit,
        theme=theme,
    ):
        if kind == "completed":
            final = payload
    if final is None:
        raise ValueError("OpenAI 流式响应未发出 completed 事件")
    return final
