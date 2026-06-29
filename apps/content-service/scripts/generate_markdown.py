#!/usr/bin/env python3
"""Generate report_content.md using OpenAI API.

This module constructs a prompt based on the SKILL.md contract,
questionnaire data, and dimension structure, then calls OpenAI
to generate a complete report_content.md markdown string.

Centralised generation knobs (do NOT hardcode these elsewhere):
  - DRAFT_TEMPERATURE: temperature for the initial full-document draft.
    0.3 keeps the model close to the structural template / target band and
    cuts borderline-character-count failures vs the previous 0.7 setting.
  - REPAIR_TEMPERATURE: temperature for P2 single-paragraph rewrites
    (used by repair_policy in B5). Even lower so the rewrite stays close
    to the questionnaire facts.

If you change them, update the SKILL.md GENERATED CONTRACT block too
(B8 CI enforces the contract).
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path


def _load_env_file_if_present() -> None:
    """Auto-load .env from the content-service root when present.

    Lightweight inline loader (no python-dotenv dependency).  Only sets
    keys that are NOT already in os.environ, so explicit shell exports
    or process env always win over .env defaults.
    """
    # Walk up from this file to find the content-service root (where .env sits).
    here = Path(__file__).resolve().parent
    for candidate_dir in (here, here.parent):
        env_path = candidate_dir / ".env"
        if not env_path.is_file():
            continue
        try:
            for raw_line in env_path.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#"):
                    continue
                if "=" not in line:
                    continue
                key, _, value = line.partition("=")
                key = key.strip()
                value = value.strip().strip('"').strip("'")
                if key and key not in os.environ:
                    os.environ[key] = value
        except OSError:
            # Don't let .env IO failure crash startup.
            pass
        return


_load_env_file_if_present()


# Temperature constants are SSOT-owned by ``scripts.repair_config``.
# Re-export them here for backward compatibility with existing tests
# (e.g. test_service_api.test_draft_temperature_locked_at_0_3) and
# for callers that ``from scripts.generate_markdown import DRAFT_TEMPERATURE``.
try:
    from .repair_config import DRAFT_TEMPERATURE, REPAIR_TEMPERATURE
except ImportError:
    from repair_config import DRAFT_TEMPERATURE, REPAIR_TEMPERATURE

try:
    from .cluster_dimensions import cluster_dimensions, detect_template_type
    from .build_payload import (
        fixed_dimensions_to_ai,
        load_dimension_library,
        normalize_space,
        resolve_theme,
    )
except ImportError:
    from cluster_dimensions import cluster_dimensions, detect_template_type
    from build_payload import (
        fixed_dimensions_to_ai,
        load_dimension_library,
        normalize_space,
        resolve_theme,
    )


def _format_questionnaire_for_prompt(questionnaire: dict) -> str:
    """Format questionnaire data as a readable string for the AI prompt."""
    lines = []
    for q in questionnaire.get("questions", []):
        number = q.get("number", "?")
        question_text = normalize_space(q.get("question", ""))
        total = q.get("total", "")
        lines.append(f"题目 {number}: {question_text}")
        if total:
            lines.append(f"  有效样本: {total}")
        for opt in q.get("options", []):
            text = normalize_space(opt.get("text", ""))
            count = opt.get("count", "")
            pct = opt.get("pct", "")
            lines.append(f"  - {text}: {count}人 ({pct})")
        lines.append("")
    return "\n".join(lines)


def _format_dimension_structure(grouped: dict) -> str:
    """Format the dimension structure for the AI prompt."""
    lines = ["维度结构:"]
    for section in grouped.get("sections", []):
        sn = section["section_number"]
        title = section.get("section_title", "")
        intro = section.get("section_intro", "")
        lines.append(f"\n{sn} {title}")
        if intro:
            lines.append(f"  引言: {intro}")
        for st in section.get("subtopics", []):
            refs = st.get("question_refs", [])
            subtitle = st.get("subtitle", "")
            lines.append(f"  - 小标题: {subtitle} (对应题目: {', '.join(refs)})")
    return "\n".join(lines)


def _build_system_prompt() -> str:
    """Build the system prompt with SKILL.md rules."""
    return """你是一名专业的医药问卷分析报告撰写者。你的任务是根据患者问卷统计数据，生成符合严格格式要求的 report_content.md 文件。

## 核心规则

### Markdown 标题层级硬契约
- 顶层报告章节（前言/项目背景/问卷结果分析/调研结果）使用 `##`
- 4.x 维度章节使用 `###`，格式如 `### 4.1 维度名称`
- 单题小标题使用 `####`，只写语义名称（如 `#### 初次知晓药品的途径`）
- 5.x 子章节使用 `###`，格式如 `### 5.1 问卷重点问题分析`
- 禁止使用 `#` 一级标题
- 禁止把小标题写成 `### 4.1.1 ...` 格式

### Front Matter 必填字段
```yaml
---
product: （品种名）
region: （地区名）
survey_period: （调研时间段）
theme: （主题名）
valid_count: （有效问卷数）
key_issue_question_refs: '["q01", "q02"]'
---
```

### 正文章节要求

#### 前言（2 段，约 400 字）
- 第 1 段：疾病/品类背景 → 产品价值 → 区域与对象 → 调研目的
- 第 2 段：分析层面说明 → 应用价值

#### 项目背景（2 段）
- 第 1 段：宏观背景/区域特征
- 第 2 段：现有数据缺口/调研必要性

#### 问卷结果分析
- 每个 4.x 维度下，每道题一个 `####` 小标题 + 1 段分析正文
- **字数口径**：长度按**清洗后正文**计算——**所有空白字符均不计数**，包括半角空格、全角空格（U+3000）、制表符、换行；与下游 preflight 计数完全一致
- 硬边界：250–400 字（任何超出都会被 preflight 拒绝）
- **目标带**：300–350 字（请按此长度写作，留 ≥50 字的安全余量，避免擦边失败）
- 分析正文必须包含：
  - 数字百分比（如 39.13%）
  - 分析判断词（说明/表明/反映/提示）
  - 收束词（整体看/后续/需/仍）
- **绝对禁止**在正文中出现 A./B./C./D./选项A/选项B 等字母标签或"A/B/C/D"之类的列举写法；只允许用选项的中文语义表述（如"医生推荐"、"非常了解"），不得使用字母代号
- **禁止建议性语言**：4.x 分析正文中不得出现"建议"二字；建议归 5.3 章节
- 单句不超过 110 字

#### 调研结果
- 5.1 问卷重点问题分析：2 段，每段 250-350 字，顺序与 key_issue_question_refs 一致
- 5.2 调研结果总结：3-5 段，总字数不超过 700 字，必须点名品种或地区
- 5.3 建议：1 段导语（40-120 字）+ 2-4 条阿拉伯数字编号建议
  - 每条建议 80-180 字
  - 必须包含具体载体（提醒卡/药盒/二维码/随访表/患者手册/记录表/短视频/沟通群/宣传册/流程单/闹钟/药师/门诊/药店/台账/贴）
  - 禁止使用"药企方面""临床层面"等主体罗列式模板

### 禁止的程序化句式
- "呈现出较明确的反馈集中趋势"
- "该环节已经成为影响……"
- "更适合作为后续患者教育和随访沟通的重点切入点"

### 语言风格
- 正式、客观的报告文风
- 不写营销文案或空泛套话
- 必须点名具体产品和地区"""


def _build_user_prompt(
    questionnaire: dict,
    metadata: dict,
    dimension_structure: str,
    questionnaire_text: str,
) -> str:
    """Build the user prompt with questionnaire data and metadata."""
    product = metadata.get("product", "")
    region = metadata.get("region", "")
    theme = metadata.get("theme", "")
    survey_period = metadata.get("survey_period", "")
    sample_size = metadata.get("sample_size", "")
    service_unit = metadata.get("service_unit", "")
    key_issue_refs = metadata.get("key_issue_question_refs", [])

    key_issue_json = json.dumps(key_issue_refs, ensure_ascii=False)

    return f"""请根据以下信息生成完整的 report_content.md 文件。

## 元数据
- 品种: {product}
- 地区: {region}
- 主题: {theme}
- 调研时间: {survey_period}
- 有效样本数: {sample_size}
- 服务商: {service_unit}
- 重点问题题号: {key_issue_json}

## {dimension_structure}

## 问卷原始数据
{questionnaire_text}

## 输出要求
请直接输出完整的 report_content.md 内容，包含 YAML front matter 和所有章节。
不要输出任何解释或说明，只输出 markdown 内容。"""


def _build_label_to_text_map(questionnaire: dict) -> dict[str, str]:
    """Build a mapping from option labels (A, B, C, …) to semantic text."""
    mapping: dict[str, str] = {}
    for q in questionnaire.get("questions", []):
        for opt in q.get("options", []):
            label = opt.get("label", "").strip()
            text = normalize_space(opt.get("text", ""))
            if label and text:
                mapping[label] = text
    return mapping


def _sanitize_letter_options(markdown: str, questionnaire: dict) -> str:
    """Remove residual A/B/C/D letter-option patterns from AI output.

    Catches patterns like:
    - "A. 医生推荐" / "A、医生推荐" / "A:医生推荐" → "医生推荐"
    - "选项A" / "选项 A" → corresponding option text
    - "A/B/C/D" or "A、B、C、D" standalone enumerations → removed
    """
    label_map = _build_label_to_text_map(questionnaire)
    if not label_map:
        return markdown

    # Replace "选项A" / "选项 A" → option text
    for label, text in label_map.items():
        markdown = re.sub(rf"选项\s*{re.escape(label)}", text, markdown)

    # Replace "A. xxx" / "A、xxx" / "A:xxx" / "A：xxx" → "xxx"
    # Only when the label is immediately followed by punctuation + text
    for label, text in label_map.items():
        markdown = re.sub(
            rf"(?<![A-Za-z]){re.escape(label)}[.、:：]\s*",
            "",
            markdown,
        )

    # Remove standalone letter enumerations like "A/B/C/D" or "A、B、C、D"
    letter_pattern = r"(?<![A-Za-z])[A-D](?:\s*[、/]\s*(?<![A-Za-z])[A-D])+"
    markdown = re.sub(letter_pattern, "各选项", markdown)

    return markdown


def _finalize_markdown(
    markdown: str,
    questionnaire: dict,
    *,
    product: str,
    region: str,
    survey_period: str,
    sample_size: int | None,
    theme: str | None,
    key_issue_question_refs: list[str] | None,
) -> str:
    """Apply post-generation cleanup that both sync and stream paths share.

    Steps (must stay in sync with the contract documented in SKILL.md):
      1. trim leading / trailing whitespace
      2. strip residual A/B/C/D letter-option patterns
      3. remove leading / trailing markdown code fence
      4. inject minimal YAML front matter if the model forgot to emit one
    """
    markdown = markdown.strip()
    markdown = _sanitize_letter_options(markdown, questionnaire)

    if markdown.startswith("```markdown"):
        markdown = markdown[len("```markdown"):].strip()
    if markdown.startswith("```"):
        markdown = markdown[3:].strip()
    if markdown.endswith("```"):
        markdown = markdown[:-3].strip()

    if not markdown.startswith("---"):
        key_issue_json = json.dumps(key_issue_question_refs or [], ensure_ascii=False)
        front_matter = f"""---
product: {product}
region: {region}
survey_period: {survey_period}
theme: {theme or ''}
valid_count: {sample_size or ''}
key_issue_question_refs: '{key_issue_json}'
---

"""
        markdown = front_matter + markdown

    return markdown


def _build_prompts(
    questionnaire: dict,
    *,
    product: str,
    region: str,
    survey_period: str,
    sample_size: int | None,
    service_unit: str | None,
    theme: str | None,
    key_issue_question_refs: list[str] | None,
) -> tuple[str, str]:
    """Shared prompt construction used by both sync and stream entrypoints."""
    library = load_dimension_library()
    meta = {"theme": theme, "product": product, "region": region, "survey_period": survey_period}
    theme_entry = None
    if library and theme:
        theme_entry = resolve_theme(
            questionnaire, meta,
            type("Args", (), {"theme": theme})(),
            library,
        )

    ai_dimensions = None
    if theme_entry:
        ai_dimensions = fixed_dimensions_to_ai(theme_entry, questionnaire)

    grouped = cluster_dimensions(questionnaire, ai_dimensions=ai_dimensions)

    system_prompt = _build_system_prompt()
    dimension_structure = _format_dimension_structure(grouped)
    questionnaire_text = _format_questionnaire_for_prompt(questionnaire)

    metadata = {
        "product": product,
        "region": region,
        "theme": theme,
        "survey_period": survey_period,
        "sample_size": sample_size,
        "service_unit": service_unit,
        "key_issue_question_refs": key_issue_question_refs or [],
    }

    user_prompt = _build_user_prompt(
        questionnaire, metadata, dimension_structure, questionnaire_text,
    )
    return system_prompt, user_prompt


def stream_report_content_markdown(
    questionnaire: dict,
    *,
    product: str,
    region: str,
    survey_period: str,
    sample_size: int | None = None,
    service_unit: str | None = None,
    theme: str | None = None,
    key_issue_question_refs: list[str] | None = None,
):
    """Yield (kind, payload) tuples in strict order:

      ("delta", text)       — raw chunk delivered by the model (NOT cleaned).
      ("completed", final)  — final cleaned + front-mattered markdown string.

    A single ValueError is raised when the OpenAI SDK is missing or the
    upstream call fails.  Callers MUST surface the failure to the user
    instead of yielding a fake completion event.
    """
    api_key = os.environ.get("OPENAI_API_KEY", "")
    base_url = os.environ.get("OPENAI_BASE_URL", "https://api.deepseek.com")
    model = os.environ.get("OPENAI_MODEL", "deepseek-v4-pro")

    system_prompt, user_prompt = _build_prompts(
        questionnaire,
        product=product,
        region=region,
        survey_period=survey_period,
        sample_size=sample_size,
        service_unit=service_unit,
        theme=theme,
        key_issue_question_refs=key_issue_question_refs,
    )

    try:
        from openai import OpenAI
    except ImportError:
        raise ValueError(
            "openai Python 包未安装。请运行: pip install openai"
        )

    client = OpenAI(api_key=api_key, base_url=base_url)

    raw_chunks: list[str] = []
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
                # 单个事件解析失败不应该终止整个流
                continue
    except Exception as exc:
        raise ValueError(f"OpenAI 流式响应中断: {exc}") from exc

    raw_markdown = "".join(raw_chunks)
    if not raw_markdown.strip():
        raise ValueError("OpenAI 流式响应为空，无可用草稿")
    final = _finalize_markdown(
        raw_markdown,
        questionnaire,
        product=product,
        region=region,
        survey_period=survey_period,
        sample_size=sample_size,
        theme=theme,
        key_issue_question_refs=key_issue_question_refs,
    )
    if not final.strip():
        raise ValueError("OpenAI 流式响应为空，无可用草稿")
    yield ("completed", final)


def generate_report_content_markdown(
    questionnaire: dict,
    *,
    product: str,
    region: str,
    survey_period: str,
    sample_size: int | None = None,
    service_unit: str | None = None,
    theme: str | None = None,
    key_issue_question_refs: list[str] | None = None,
) -> str:
    """Generate report_content.md using OpenAI API (sync wrapper).

    Internally aggregates the shared streaming generator so the same
    cleanup / front-matter rules apply to both /generate-markdown and
    /generate-markdown-stream.
    """
    final = None
    for kind, payload in stream_report_content_markdown(
        questionnaire,
        product=product,
        region=region,
        survey_period=survey_period,
        sample_size=sample_size,
        service_unit=service_unit,
        theme=theme,
        key_issue_question_refs=key_issue_question_refs,
    ):
        if kind == "completed":
            final = payload
    if final is None:
        raise ValueError("OpenAI 流式响应未发出 completed 事件")
    return final
