from __future__ import annotations

import re
import json
import tempfile
import unittest
import copy
import concurrent.futures
import threading
import xml.etree.ElementTree as ET
from datetime import date, datetime
from pathlib import Path
from collections import Counter
from zipfile import ZipFile

from docx import Document

ROOT = Path(__file__).resolve().parents[1]

import sys

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.build_payload import (
    PreflightError,
    build_payload,
    build_programmatic_overall_analysis,
    build_programmatic_recommendations,
    choose_overall_analysis,
    choose_recommendations,
    derive_preface,
    derive_project_background,
    fixed_dimensions_to_ai,
    format_survey_period_display,
    load_dimension_library,
    normalize_survey_period,
    parse_markdown_content,
    preflight_report_content,
    resolve_theme,
    validate_payload,
)
from scripts.cluster_dimensions import EFFICACY_GROUPING, cluster_dimensions
from scripts.expression_data import (
    MAX_ANALYSIS_CHARS,
    MIN_ANALYSIS_CHARS,
    OPENING_STYLE_LIBRARY,
    build_analysis_paragraph,
    is_complete_analysis,
)
from scripts.final_validate_docx import FinalValidationError, validate_docx
from scripts.parse_questionnaire import parse_sheet
from scripts.render_from_template import TemplateRenderer


class Namespace:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


def analysis_opening(text: str) -> str:
    match = re.match(r"^([^，。；;,.]{2,32})[，。；;,.]", str(text or ""))
    if match:
        return match.group(1)
    return str(text or "")[:16]


def expected_result_table_questions(payload: dict) -> list[str]:
    qmap = {
        question["question_ref"]: question["question"]
        for question in payload["attachments"]["attachment1_questions"]
    }
    expected: list[str] = []
    seen: set[str] = set()
    for section in payload["result_analysis"]["sections"]:
        for subtopic in section["subtopics"]:
            for question_ref in subtopic["question_refs"]:
                if question_ref in qmap and question_ref not in seen:
                    expected.append(qmap[question_ref])
                    seen.add(question_ref)
    return expected


AI_KEY_ISSUE_PARAGRAPH_1 = (
    "血压控制相关重点问题反映出患者对厄贝沙坦氢氯噻嗪片真实使用效果的核心判断。"
    "从样本反馈看，正向评价集中度较高，说明多数患者能够在日常监测和自身感受中形成较稳定的控压认知，"
    "产品使用体验具备较好的患者基础。与此同时，少数患者仍然表现出对血压波动的谨慎感受，"
    "这类反馈提示后续沟通不能只停留在总体疗效呈现，还需要结合复诊记录、家庭监测和用药执行情况进行解释。"
    "对于区域样本而言，这一问题还能够帮助判断患者是否真正理解治疗目标，以及是否能够把血压变化与规范服药联系起来。"
    "综合判断，该问题的管理价值在于把已有正向体验转化为更稳定的长期信任，并识别需要持续随访的波动样本。"
)


AI_KEY_ISSUE_PARAGRAPH_2 = (
    "不良反应相关重点问题主要体现患者对长期用药耐受性的实际感知。"
    "当前反馈显示，多数患者并未将头晕头痛等不适视为持续用药的主要障碍，说明安全性体验整体较为平稳，"
    "也为后续维持治疗连续性提供了基础。需要关注的是，低频不适虽然没有形成普遍压力，"
    "但在个体患者中仍可能影响服药信心和复诊沟通质量，尤其当患者缺少明确解释时，轻微症状也可能被放大为停药顾虑。"
    "因此，报告需要把主流稳定体验和少数敏感反馈同时呈现，避免用平均判断掩盖个体管理需求。"
    "因此，该重点问题应被用于识别敏感人群和优化说明方式，使患者能够在理解风险边界的基础上保持规范用药。"
)


AI_ADHERENCE_KEY_ISSUE_1 = (
    "漏服应对问题集中反映了患者在真实用药场景中的执行稳定性。"
    "从反馈结构看，多数患者能够选择较为合理的补救方式，说明基础依从意识已经形成，"
    "但仍有部分患者存在跳过剂量、加倍补服或处理方式不确定等表现，这类行为虽然不是主流，"
    "却可能在长期治疗中累积为疗程中断和剂量波动风险。该问题的重点不在于简单评价患者是否听从医嘱，"
    "而在于识别患者面对突发漏服时是否具备清晰、可执行的处理规则。综合判断，后续分析应围绕标准化漏服指引和提醒支持展开，"
    "同时关注不同年龄和信息来源患者的理解差异，帮助患者把正确认知落实到具体行动之中。"
)


AI_ADHERENCE_KEY_ISSUE_2 = (
    "依从性提升需求体现了患者对长期用药支持体系的真实期待。"
    "样本反馈显示，健康教育资料、副作用解释和提醒工具等需求较为突出，说明患者并不只是被动接受治疗安排，"
    "而是希望获得更清晰、更连续的外部支持。对于心达康胶囊这类需要稳定服用的品种而言，"
    "依从性问题往往同时受到药物认知、用药体验和日常提醒方式影响，单一宣教很难完全解决。"
    "如果支持内容缺少场景化解释，患者即使知道需要规律服药，也可能在症状变化或生活节奏变化时出现执行松动。"
    "综合判断，该重点问题应作为后续患者管理优化的入口，通过分层教育、风险解释和提醒机制协同提升长期用药连续性。"
)


def efficacy_questionnaire() -> dict:
    questions = [
        "您服用厄贝沙坦氢氯噻嗪片后，血压控制效果如何？",
        "您服用厄贝沙坦氢氯噻嗪片期间，是否出现过头晕、头痛症状？",
        "您服用厄贝沙坦氢氯噻嗪片期间，是否出现过口渴、多尿情况？",
        "您通常通过什么渠道购买厄贝沙坦氢氯噻嗪片？",
        "您认为厄贝沙坦氢氯噻嗪片的价格对您的用药负担影响如何？",
        "您服用厄贝沙坦氢氯噻嗪片的剂量是否严格按照医嘱？",
        "您对厄贝沙坦氢氯噻嗪片的服药频率满意度如何？",
        "您服用厄贝沙坦氢氯噻嗪片期间，是否同时服用其他降压药物？",
        "您是否咨询过医生，确认厄贝沙坦氢氯噻嗪片与其他药物可同时服用？",
        "您所在地区的厄贝沙坦氢氯噻嗪片供应是否稳定？",
        "您服用厄贝沙坦氢氯噻嗪片期间，是否定期监测血压？",
        "您对厄贝沙坦氢氯噻嗪片药品包装的便利性评价如何？",
        "您对厄贝沙坦氢氯噻嗪片说明书中 “用法用量”“不良反应” 的标注清晰度评价如何？",
        "您认为当前获取的用药指导是否足够详细准确？",
    ]
    options = [
        ("A", "选项A", "700", "39.13%"),
        ("B", "选项B", "600", "33.54%"),
        ("C", "选项C", "300", "16.77%"),
        ("D", "选项D", "189", "10.56%"),
    ]
    data = []
    for i, q in enumerate(questions, start=1):
        data.append(
            {
                "number": i,
                "question": q,
                "total": "1789",
                "options": [{"label": a, "text": b, "count": c, "pct": d} for a, b, c, d in options],
            }
        )
    return {"question_count": len(data), "questions": data}


def adherence_questionnaire() -> dict:
    questions = [
        "您对心达康胶囊作用的了解程度如何？",
        "您获取心达康胶囊相关信息的主要来源是什么？",
        "您忘记服药后通常会怎么做？",
        "您是否会记录每日服药情况？",
        "您通常通过什么方式提醒自己服药？",
        "您是否能够坚持规律服用心达康胶囊？",
        "您是否愿意参加心达康胶囊相关健康教育活动？",
        "您希望获得哪些形式的健康教育支持？",
    ]
    options = [
        ("A", "非常了解", "410", "41.00%"),
        ("B", "比较了解", "360", "36.00%"),
        ("C", "一般了解", "180", "18.00%"),
        ("D", "不了解", "50", "5.00%"),
    ]
    data = []
    for i, q in enumerate(questions, start=1):
        data.append(
            {
                "number": i,
                "question": q,
                "total": "1000",
                "options": [{"label": a, "text": b, "count": c, "pct": d} for a, b, c, d in options],
            }
        )
    return {"question_count": len(data), "questions": data}


def result_analysis_markdown(questionnaire: dict, ai_dimensions: dict | None = None) -> str:
    grouped = cluster_dimensions(questionnaire, ai_dimensions=ai_dimensions)
    qmap = {
        f"q{int(question['number']):02d}": question
        for question in questionnaire["questions"]
    }
    lines = [
        "## 问卷结果分析",
        "",
        f"本次问卷从{grouped['dimension_count']}个维度展开统计分析。",
    ]
    style_index = 0
    for section in grouped["sections"]:
        lines.extend([
            "",
            f"### {section['section_number']}{section['section_title']}",
            "",
            section.get("section_intro", ""),
        ])
        for subtopic in section["subtopics"]:
            question_ref = subtopic["question_refs"][0]
            question = qmap[question_ref]
            lines.extend([
                "",
                f"#### {subtopic['subtitle']}",
                "",
                build_analysis_paragraph(question["question"], question["options"], style_index=style_index),
            ])
            style_index += 1
    return "\n".join(lines)


def sample_markdown() -> str:
    return f"""---
product: 厄贝沙坦氢氯噻嗪片
region: 北京市
time: 2025.10
attachment_name: 厄贝沙坦氢氯噻嗪片用药体验与疗效反馈患者调查问卷
survey_period: 2025年10月01日——2025年10月31日
valid_count: 1789
disclaimer_unit: 北京玖麟空科技有限公司
key_issue_question_refs: '["q01", "q02"]'
---

## 前言

高血压作为我国常见慢性非传染性疾病之一，其长期规范管理对于降低心脑血管并发症风险、改善患者生活质量具有重要意义。厄贝沙坦氢氯噻嗪片作为临床常用复方降压药物，在稳定控压、简化治疗方案及提升长期管理可执行性方面具有较明确的应用价值。随着患者对疗效感知、安全性体验和持续用药支持要求不断提高，仅依赖传统临床观察已难以全面反映真实使用场景中的需求差异。

本次调研聚焦北京市使用厄贝沙坦氢氯噻嗪片的患者群体，共收集有效问卷1789份，围绕药品疗效、安全性、用药行为、便利性、经济性、可及性及信息支持等核心维度展开系统分析，旨在从患者视角识别真实用药过程中的优势表现与待优化环节，同时关注区域化支持需求差异。通过对区域样本反馈的系统梳理，本报告将为企业后续优化患者教育内容、完善用药支持服务和提升产品应用沟通质量提供数据参考，也为临床端进一步加强慢病管理中的用药指导提供依据。

## 项目背景

随着人口老龄化加快和生活方式变化，高血压患病率持续维持在较高水平，患者对长期规范用药的依赖程度不断增强。厄贝沙坦氢氯噻嗪片作为复方降压药物，在真实临床应用中不仅承担控压作用，也直接影响患者对治疗便利性、耐受性与持续管理信心的判断。北京市患者就医渠道丰富、健康管理意识较强，为观察真实用药体验提供了较好的样本基础。

但现阶段围绕该药物在区域患者中的实际使用反馈、依从行为差异及服务支持需求，仍缺乏持续、细化的专项调研结果，导致产品优化与患者沟通改进缺少足够的本地化依据。本次调研因此聚焦患者真实用药场景，希望通过结构化问卷补足关键数据缺口，为后续产品服务优化和患者管理支持提供更具针对性的参考。

## 项目开展情况

本项目采用患者问卷方式开展。

## 问卷说明

本次分析采用结构化处理方式。

{result_analysis_markdown(efficacy_questionnaire())}

## 调研结果

### 5.1问卷重点问题分析

{AI_KEY_ISSUE_PARAGRAPH_1}

{AI_KEY_ISSUE_PARAGRAPH_2}

### 5.2调研结果总结

本次调研基于北京市患者样本开展，围绕厄贝沙坦氢氯噻嗪片的疗效感知、安全性体验、用药行为和信息支持等维度进行综合分析。整体来看，患者反馈说明该产品在真实使用场景中已经形成较稳定的使用基础。

从具体维度看，药品疗效和安全性反馈较为集中，表明多数患者能够感知到治疗方案的稳定性，同时没有把常见不适反应视为主要障碍。用药行为、监测习惯和联合用药咨询则反映出部分患者仍需要更清晰的执行提醒和风险解释。

综合判断，厄贝沙坦氢氯噻嗪片在北京市患者中具备较好的持续使用基础，后续应围绕剂量执行、监测记录、联合用药确认和说明书解读继续完善患者支持，使正向体验转化为更稳定的长期管理行为。

### 5.3建议

基于调研结果，为进一步提升厄贝沙坦氢氯噻嗪片的临床应用效果与患者用药体验，围绕剂量执行、监测管理和渠道安全提出以下针对性建议：

1. 针对血压偶尔波动、自行调剂量及监测不规律的重点群体，医生和药师需强化用药规范性教育，通过复诊宣讲、线上科普短视频、血压监测记录表等载体，强调剂量调整必须遵医嘱，并引导患者形成稳定记录习惯，便于后续精准优化治疗方案。

2. 围绕联合用药确认不足和复杂场景疑问，医疗机构可完善药师咨询与随访提醒机制，在门诊取药窗口、医患沟通群和患者手册中补充药物兼容性提示，推动患者在合并其他疾病治疗时主动咨询医生或药师，降低自行判断带来的用药风险。

3. 针对非正规购药和偶尔缺货对治疗连续性的潜在影响，渠道保障层面需加强正规路径引导，通过药店公示、社区宣传和供应预警台账等方式，提示患者选择医院药房、正规连锁药店或合规线上平台购药，并持续优化区域库存保障。
"""


def minimal_markdown(product: str = "心达康胶囊", region: str = "安徽省", include_key_issue: bool = True) -> str:
    key_issue = (
        f"""
## 调研结果

### 5.1问卷重点问题分析

{AI_ADHERENCE_KEY_ISSUE_1}

{AI_ADHERENCE_KEY_ISSUE_2}
"""
        if include_key_issue
        else ""
    )
    return f"""---
product: {product}
region: {region}
survey_period: 2026年5月13日至5月31日
valid_count: 1000
disclaimer_unit: 北京玖麟空科技有限公司
key_issue_question_refs: '["q03", "q08"]'
---
{result_analysis_markdown(adherence_questionnaire())}
{key_issue}

### 5.2调研结果总结

本次调研围绕{region}患者使用{product}的依从性表现展开，覆盖药物认知、信息获取、漏服处置、服药记录、提醒方式和健康教育需求等多个环节。整体结果说明患者已具备一定认知基础，但长期执行仍需要稳定支持。

从问卷结构看，漏服处理和提醒支持直接反映患者日常执行质量，健康教育需求则提示患者希望获得更清晰、更连续的外部帮助。相关结果表明，依从性提升不能只依赖一次性说明，而应结合具体场景提供可操作的提醒和解释。

综合判断，{product}在{region}患者中的依从性管理已有基础，但仍需围绕漏服补救、服药记录、提醒工具和健康教育载体持续优化，使患者能够把正确认知稳定转化为日常行为。

### 5.3建议

基于调研结果，为进一步提升{product}患者依从性管理质量，围绕漏服处置、提醒支持和健康教育提出以下建议：

1. 针对漏服后处置不稳定的患者，可通过门诊用药提醒卡、漏服补救流程单和药师口头提示，明确忘记服药后的处理边界，引导患者减少自行判断，提升异常场景下的用药安全性。

2. 围绕服药记录和提醒方式不足的问题，可推广分格药盒、手机闹钟模板和家庭协同提醒表，帮助患者把服药安排嵌入固定生活节奏，降低因忙碌、外出或记忆偏差导致的漏服风险。

3. 针对健康教育需求较高的人群，可通过患者手册、线上科普短视频和药师答疑二维码补充说明书之外的场景化解释，提升患者对心达康胶囊规范使用和持续管理价值的理解，并增强复诊沟通主动性。
"""


def valid_ai_recommendations() -> list[str]:
    return [
        "基于调研结果，为进一步提升厄贝沙坦氢氯噻嗪片的临床应用效果与患者用药体验，围绕剂量执行、监测管理和渠道安全提出以下针对性建议：",
        "1. 针对血压偶尔波动、自行调剂量及监测不规律的重点群体，医生和药师需强化用药规范性教育，通过复诊宣讲、线上科普短视频、血压监测记录表等载体，强调剂量调整必须遵医嘱，并引导患者形成稳定记录习惯，便于后续精准优化治疗方案。",
        "2. 围绕联合用药确认不足和复杂场景疑问，医疗机构可完善药师咨询与随访提醒机制，在门诊取药窗口、医患沟通群和患者手册中补充药物兼容性提示，推动患者在合并其他疾病治疗时主动咨询医生或药师，降低自行判断带来的用药风险。",
        "3. 针对非正规购药和偶尔缺货对治疗连续性的潜在影响，渠道保障层面需加强正规路径引导，通过药店公示、社区宣传和供应预警台账等方式，提示患者选择医院药房、正规连锁药店或合规线上平台购药，并持续优化区域库存保障。",
    ]


def dynamic_ai_dimensions() -> dict:
    return {
        "dimensions": [
            {
                "name": "药物认知与信息获取",
                "intro": "本维度用于观察患者对药物作用的了解程度及信息来源结构。",
                "subtopics": [
                    {"patterns": ["作用", "了解", "认知"], "subtitle": "药物认知情况分析"},
                    {"patterns": ["获取", "来源", "说明书"], "subtitle": "信息获取来源分析"},
                ],
                "charts": [
                    {"patterns": ["作用"], "chart_type": "pie", "chart_style_profile": "efficacy_pie"},
                ],
            },
            {
                "name": "用药行为与依从性",
                "intro": "本维度用于观察患者用药执行和坚持情况。",
                "subtopics": [
                    {"patterns": ["剂量", "服药", "忘记|漏服"], "subtitle": "剂量执行与漏服应对分析"},
                    {"patterns": ["监测", "记录"], "subtitle": "自我管理行为分析"},
                    {"patterns": ["提醒", "依从|坚持规律"], "subtitle": "依从与提醒支持分析"},
                ],
                "charts": [
                    {"patterns": ["剂量"], "chart_type": "bar3d", "chart_style_profile": "behavior_bar"},
                ],
            },
            {
                "name": "健康教育与支持需求",
                "intro": "本维度用于观察患者对健康教育的接受意愿。",
                "subtopics": [
                    {"patterns": ["讲座", "培训", "参加", "兴趣", "希望|获得"], "subtitle": "健康教育参与意愿分析"},
                ],
                "charts": [],
            },
        ]
    }


def dynamic_markdown() -> str:
    return minimal_markdown().replace(
        result_analysis_markdown(adherence_questionnaire()),
        result_analysis_markdown(adherence_questionnaire(), dynamic_ai_dimensions()),
    )


def copy_docx_with_document_xml_replace(source: Path, target: Path, old: str, new: str, count: int = 1) -> None:
    with ZipFile(source) as src, ZipFile(target, "w") as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename == "word/document.xml":
                data = data.decode("utf-8", "ignore").replace(old, new, count).encode("utf-8")
            dst.writestr(item, data)


def copy_docx_with_disclaimer_size(source: Path, target: Path, size: str) -> None:
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    with ZipFile(source) as src, ZipFile(target, "w") as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename == "word/document.xml":
                root = ET.fromstring(data)
                for paragraph in root.findall(".//w:p", ns):
                    text = "".join(node.text or "" for node in paragraph.findall(".//w:t", ns)).strip()
                    if text != "免责申明":
                        continue
                    for run in paragraph.findall(".//w:r", ns):
                        rpr = run.find("w:rPr", ns)
                        if rpr is None:
                            rpr = ET.SubElement(run, f"{{{ns['w']}}}rPr")
                        sz = rpr.find("w:sz", ns)
                        if sz is None:
                            sz = ET.SubElement(rpr, f"{{{ns['w']}}}sz")
                        sz.set(f"{{{ns['w']}}}val", size)
                data = ET.tostring(root, encoding="utf-8", xml_declaration=True)
            dst.writestr(item, data)


def chart_refs_between(docx_path: Path, start_text: str, end_text: str) -> list[str]:
    ns = {
        "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
        "c": "http://schemas.openxmlformats.org/drawingml/2006/chart",
        "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    }
    with ZipFile(docx_path) as zipped:
        root = ET.fromstring(zipped.read("word/document.xml"))
        rels = ET.fromstring(zipped.read("word/_rels/document.xml.rels"))
    relmap = {rel.attrib["Id"]: rel.attrib.get("Target", "") for rel in rels}
    inside = False
    refs: list[str] = []
    for paragraph in root.findall(".//w:body/w:p", ns):
        text = "".join(node.text or "" for node in paragraph.findall(".//w:t", ns)).strip()
        if text == start_text:
            inside = True
            continue
        if text == end_text:
            break
        if inside:
            for chart in paragraph.findall(".//c:chart", ns):
                refs.append(relmap.get(chart.attrib.get(f"{{{ns['r']}}}id"), ""))
    return refs


def chart_part_type(docx_path: Path, chart_target: str) -> str:
    chart_name = f"word/{chart_target}" if not chart_target.startswith("word/") else chart_target
    ns = {"c": "http://schemas.openxmlformats.org/drawingml/2006/chart"}
    with ZipFile(docx_path) as zipped:
        root = ET.fromstring(zipped.read(chart_name))
    chart_types = []
    for elem in root.iter():
        tag = elem.tag.rsplit("}", 1)[-1]
        if tag.endswith("Chart") and tag not in {"chart", "plotArea"}:
            chart_types.append(tag)
    return chart_types[0] if chart_types else ""


class PipelineTest(unittest.TestCase):
    def test_cluster_dimensions_uses_efficacy_template(self) -> None:
        grouped = cluster_dimensions(efficacy_questionnaire())
        self.assertEqual(grouped["template_type"], "用药体验与疗效反馈")
        self.assertEqual(grouped["dimension_count"], 7)
        self.assertEqual(len(grouped["project_dimensions"]), 7)
        self.assertIn("用药指导信息评价", grouped["project_dimensions"])
        self.assertEqual(grouped["sections"][0]["section_title"], "药品疗效")
        self.assertEqual(grouped["sections"][0]["section_intro"], "本维度用于观察患者对控压效果的主观感知。")
        self.assertGreater(len(grouped["sections"]), 0)
        section_1 = grouped["sections"][0]
        self.assertGreater(len(section_1["subtopics"]), 0)
        subtopic_1 = section_1["subtopics"][0]
        self.assertIn("subtopic_index", subtopic_1)
        self.assertIn("question_refs", subtopic_1)
        self.assertEqual(subtopic_1["subtitle"], "血压控制效果分析")
        self.assertGreater(len(subtopic_1["question_refs"]), 0)

    def test_choose_recommendations_uses_valid_ai_and_rejects_weak_or_forbidden_subjects(self) -> None:
        fallback = build_programmatic_recommendations("厄贝沙坦氢氯噻嗪片", "北京市")
        ai_recommendations = valid_ai_recommendations()
        self.assertEqual(choose_recommendations(ai_recommendations, fallback), ai_recommendations)
        with self.assertRaisesRegex(ValueError, "5\\.3"):
            choose_recommendations(["1. 补充场景化患者教育材料。"], fallback)
        forbidden_subject = ai_recommendations.copy()
        forbidden_subject[2] = forbidden_subject[2].replace("医疗机构可完善", "药企方面可完善")
        with self.assertRaisesRegex(ValueError, "5\\.3"):
            choose_recommendations(forbidden_subject, fallback)

    def test_choose_overall_analysis_requires_ai_draft(self) -> None:
        fallback = build_programmatic_overall_analysis([], {}, "北京市", "厄贝沙坦氢氯噻嗪片", "1789")
        valid = [
            "本次调研基于北京市患者样本开展，围绕厄贝沙坦氢氯噻嗪片的真实使用反馈进行综合分析，整体结果说明患者已经形成较稳定的用药基础。",
            "从具体维度看，疗效、安全性和用药行为反馈表明患者对治疗方案具有较明确的感知，同时部分执行环节仍需要持续提醒。",
            "综合判断，厄贝沙坦氢氯噻嗪片后续应围绕监测记录、复诊沟通和信息解释持续优化，使已有正向体验转化为长期管理行为。",
        ]
        self.assertEqual(choose_overall_analysis(valid, fallback, "厄贝沙坦氢氯噻嗪片", "北京市"), valid)
        with self.assertRaisesRegex(ValueError, "5\\.2"):
            choose_overall_analysis([], fallback, "厄贝沙坦氢氯噻嗪片", "北京市")
        with self.assertRaisesRegex(ValueError, "5\\.2"):
            choose_overall_analysis(fallback, fallback, "厄贝沙坦氢氯噻嗪片", "北京市")

    def test_build_payload_matches_template_slots(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            report_content = Path(temp_dir) / "content.md"
            report_content.write_text(sample_markdown(), encoding="utf-8")
            meta, content = parse_markdown_content(report_content)
            payload = build_payload(
                efficacy_questionnaire(),
                meta,
                content,
                Namespace(
                    product=None,
                    region=None,
                    time=None,
                    attachment_name=None,
                    survey_period=None,
                    sample_size=None,
                    valid_count=None,
                    disclaimer_unit=None,
                ),
            )
        validate_payload(payload)
        self.assertEqual(len(payload["preface"]), 2)
        self.assertEqual(len(payload["project_background"]), 2)
        for paragraph in payload["preface"]:
            self.assertNotRegex(paragraph, r"#+")
        for paragraph in payload["project_background"]:
            self.assertNotRegex(paragraph, r"#+")
        self.assertGreaterEqual(sum(len(p) for p in payload["preface"]), 380)
        self.assertLessEqual(sum(len(p) for p in payload["preface"]), 430)
        self.assertGreaterEqual(sum(len(p) for p in payload["project_background"]), 180)
        self.assertLessEqual(sum(len(p) for p in payload["project_background"]), 360)
        self.assertIn("北京市", "".join(payload["preface"]))
        self.assertIn("患者", "".join(payload["preface"]))
        self.assertIn("提供", payload["preface"][-1])
        self.assertIn("北京市", "".join(payload["project_background"]))
        self.assertIn("本次调研", "".join(payload["project_background"]))
        self.assertEqual(
            payload["project_execution"]["lines"],
            [
                "项目工具：调查问卷，14道选择题。其内容涵盖药品疗效、药品安全性、用药行为与习惯、用药便利性、药品经济性、药品可及性、用药指导信息评价7大维度，全面覆盖患者用药全流程关键节点。",
                "样本采集范围：北京市",
                "样本采集数量：本次共收集筛选到有效问卷1789份。",
                "样本采集时间：2025年10月01日-10月31日",
            ],
        )
        self.assertEqual(payload["questionnaire_note"]["intro"], "为提升数据可比性与分析结果的科学性，本研究采用以下标准化统计处理方法对原始问卷数据进行系统规整：")
        self.assertEqual(len(payload["questionnaire_note"]["items"]), 4)
        self.assertEqual(
            payload["result_analysis"]["intro"],
            ["本次调查采用问卷调查方式，共有14个问题，本报告从药品疗效、药品安全性、用药行为与习惯、用药便利性、药品经济性、药品可及性、用药指导信息评价等7个维度展开统计分析。"],
        )
        self.assertEqual(len(payload["result_analysis"]["overview_charts"]), 2)
        self.assertEqual(payload["result_analysis"]["overview_charts"][0]["chart_type"], "pie")
        self.assertEqual(payload["result_analysis"]["overview_charts"][1]["chart_type"], "bar")
        self.assertEqual(payload["result_analysis"]["overview_charts"][0]["render_mode"], "image")
        self.assertEqual(payload["result_analysis"]["overview_charts"][1]["render_mode"], "image")
        self.assertEqual(
            payload["result_analysis"]["overview_charts"][0]["categories"],
            ["药品疗效", "药品安全性", "用药行为与习惯", "用药便利性", "药品经济性", "药品可及性", "用药指导信息评价"],
        )
        self.assertEqual(payload["result_analysis"]["overview_charts"][0]["categories"], payload["result_analysis"]["overview_charts"][1]["categories"])
        self.assertEqual(payload["result_analysis"]["overview_charts"][0]["values"], [1, 2, 5, 2, 1, 1, 2])
        self.assertEqual(payload["result_analysis"]["overview_charts"][0]["values"], payload["result_analysis"]["overview_charts"][1]["values"])
        self.assertEqual(payload["result_analysis"]["sections"][0]["section_title"], "药品疗效")
        self.assertEqual(payload["result_analysis"]["sections"][0]["section_intro"], ["本维度用于观察患者对控压效果的主观感知。"])
        self.assertEqual(payload["result_analysis"]["sections"][0]["subtopics"][0]["subtitle"], "血压控制效果分析")
        self.assertEqual(payload["result_analysis"]["sections"][0]["visual_groups"][0]["chart_type"], "pie")
        self.assertEqual(len(payload["result_analysis"]["sections"][3]["visual_groups"]), 2)
        self.assertEqual(len(payload["result_analysis"]["sections"][4]["visual_groups"]), 1)
        self.assertEqual(len(payload["result_analysis"]["sections"][5]["visual_groups"]), 1)
        self.assertEqual(len(payload["result_analysis"]["sections"][6]["visual_groups"]), 2)
        self.assertIsNone(payload["result_analysis"]["sections"][3]["visual_groups"][0]["chart_ref"])
        self.assertEqual(
            payload["result_analysis"]["sections"][3]["visual_groups"][0]["table_data"]["question"],
            "您对厄贝沙坦氢氯噻嗪片的服药频率满意度如何？",
        )
        self.assertEqual(payload["report_title"], "问卷调研分析报告")
        self.assertEqual(payload["header_text"], "问卷调研分析报告")
        self.assertEqual(payload["meta"]["survey_period"], "2025年10月01日——2025年10月31日")
        self.assertEqual(payload["service"]["unit"], "北京玖麟空科技有限公司")
        self.assertRegex(payload["service"]["date"], r"^2025年11月\d{2}日$")
        service_dt = datetime.strptime(payload["service"]["date"], "%Y年%m月%d日").date()
        self.assertGreaterEqual(service_dt, date(2025, 11, 1))
        self.assertLessEqual(service_dt, date(2025, 11, 30))
        self.assertEqual(payload["disclaimer"]["unit"], payload["service"]["unit"])
        self.assertEqual(payload["disclaimer"]["date"], payload["service"]["date"])
        self.assertEqual(payload["summary"]["key_issue_analysis"], [AI_KEY_ISSUE_PARAGRAPH_1, AI_KEY_ISSUE_PARAGRAPH_2])
        self.assertNotEqual(payload["summary"]["key_issue_analysis"], payload["summary"]["key_issue_analysis_programmatic"])
        self.assertEqual(len(payload["summary"]["key_issue_items"]), 2)
        self.assertEqual(payload["summary"]["key_issue_items"][0]["heading"], "1. 血压控制现状与特征")
        self.assertEqual(payload["summary"]["key_issue_items"][1]["heading"], "2. 不良反应发生率")
        self.assertEqual(payload["summary"]["key_issue_items"][0]["chart_title"], "血压控制效果")
        self.assertEqual(payload["summary"]["key_issue_items"][1]["chart_title"], "头晕头痛不良反应")
        self.assertEqual(payload["summary"]["key_issue_items"][0]["chart_type"], "pie")
        self.assertEqual(payload["summary"]["key_issue_items"][1]["chart_type"], "pie")
        self.assertEqual([item["question_ref"] for item in payload["summary"]["key_issue_items"]], ["q01", "q02"])
        self.assertGreaterEqual(len(payload["summary"]["overall_analysis"]), 3)
        self.assertLessEqual(sum(len(paragraph) for paragraph in payload["summary"]["overall_analysis"]), 700)
        self.assertNotEqual(payload["summary"]["overall_analysis"], payload["summary"]["overall_analysis_programmatic"])
        self.assertIn("厄贝沙坦氢氯噻嗪片", "".join(payload["summary"]["overall_analysis"]))
        self.assertEqual(len(payload["summary"]["key_issue_analysis"]), 2)
        self.assertEqual(len(payload["summary"]["recommendations"]), 4)
        self.assertNotEqual(payload["summary"]["recommendations"], build_programmatic_recommendations("厄贝沙坦氢氯噻嗪片", "北京市"))
        subtopic_lookup = {
            subtopic["subtitle"]: subtopic["paragraphs"]
            for section in payload["result_analysis"]["sections"]
            for subtopic in section["subtopics"]
        }
        for subtitle in ["头晕头痛不良反应分析", "购药渠道分析", "药品供应稳定性分析"]:
            paragraphs = subtopic_lookup[subtitle]
            self.assertEqual(len(paragraphs), 1)
            self.assertGreaterEqual(len(paragraphs[0]), MIN_ANALYSIS_CHARS)
            self.assertLessEqual(len(paragraphs[0]), MAX_ANALYSIS_CHARS)
            self.assertNotRegex(paragraphs[0], r"[ABCD]\.")
            self.assertRegex(paragraphs[0], r"[%％]")
            self.assertNotIn("选项A", paragraphs[0])
            self.assertNotIn("选项B", paragraphs[0])
            self.assertNotIn("逐项分布", paragraphs[0])
            self.assertNotIn("当前题目", paragraphs[0])
            self.assertNotIn("尾部反馈", paragraphs[0])
            self.assertNotIn("当前反馈", paragraphs[0])
            self.assertTrue(any(marker in paragraphs[0] for marker in ["表明", "说明", "反映", "提示"]))
            self.assertTrue(any(marker in paragraphs[0] for marker in ["需", "仍", "可见", "整体", "进一步"]))

        analysis_paragraphs = [
            subtopic["paragraphs"][0]
            for section in payload["result_analysis"]["sections"]
            for subtopic in section["subtopics"]
        ]
        openings = [analysis_opening(paragraph) for paragraph in analysis_paragraphs]
        self.assertGreaterEqual(len(OPENING_STYLE_LIBRARY), 15)
        self.assertFalse(all(paragraph.startswith("从当前题目反馈分布看") for paragraph in analysis_paragraphs))
        self.assertGreaterEqual(len(set(openings)), int(len(openings) * 0.7))

    def test_preflight_returns_structured_result_and_rejects_bad_4x_analysis(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            report_content = Path(temp_dir) / "content.md"
            report_content.write_text(sample_markdown(), encoding="utf-8")
            meta, content = parse_markdown_content(report_content)

        result = preflight_report_content(
            meta,
            content,
            library=load_dimension_library(),
            questionnaire=efficacy_questionnaire(),
        )
        self.assertEqual(result["status"], "passed")
        self.assertIn("checks", result)
        self.assertEqual(result["errors"], [])

        bad_content = copy.deepcopy(content)
        bad_content["result_analysis"][0]["subtopics"][0]["paragraphs"] = ["过短的分析正文。"]
        with self.assertRaises(PreflightError) as ctx:
            preflight_report_content(
                meta,
                bad_content,
                library=load_dimension_library(),
                questionnaire=efficacy_questionnaire(),
            )
        self.assertEqual(ctx.exception.result["status"], "failed")
        self.assertTrue(any("4.1 / q01" in error for error in ctx.exception.errors))
        self.assertLessEqual(len(ctx.exception.result["checks"]), 40)

    def test_preflight_rejects_invalid_5_1_and_5_3_before_build_payload(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            report_content = Path(temp_dir) / "content.md"
            report_content.write_text(sample_markdown(), encoding="utf-8")
            meta, content = parse_markdown_content(report_content)

        bad_content = copy.deepcopy(content)
        bad_content["summary"]["key_issue_analysis"][0] = (
            "本段围绕重点问题展开数据描述，结合患者反馈梳理主要现象与管理背景，"
            "并从真实用药场景补充相关影响因素和后续关注方向。"
            * 8
        )[:280]
        bad_content["summary"]["recommendations"] = [
            bad_content["summary"]["recommendations"][0],
            "1. 针对患者用药执行不稳定的问题，应持续完善干预方式并明确执行步骤，帮助患者理解规范用药的重要性，形成稳定习惯并提升长期管理质量。" * 2,
            *bad_content["summary"]["recommendations"][2:],
        ]

        with self.assertRaises(PreflightError) as ctx:
            preflight_report_content(
                meta,
                bad_content,
                library=load_dimension_library(),
                questionnaire=efficacy_questionnaire(),
            )

        self.assertTrue(any("5.1" in error and "analytical judgment" in error for error in ctx.exception.errors))
        self.assertTrue(any("5.3" in error and "concrete tools or carriers" in error for error in ctx.exception.errors))

    def test_preflight_explains_level_3_subtopic_heading(self) -> None:
        markdown = sample_markdown().replace(
            "#### 血压控制效果分析",
            "### 4.1.1 血压控制效果分析",
            1,
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            report_content = Path(temp_dir) / "content.md"
            report_content.write_text(markdown, encoding="utf-8")
            meta, content = parse_markdown_content(report_content)

        with self.assertRaises(PreflightError) as ctx:
            preflight_report_content(
                meta,
                content,
                library=load_dimension_library(),
                questionnaire=efficacy_questionnaire(),
            )

        joined = "\n".join(ctx.exception.errors)
        self.assertIn("4.1.1 血压控制效果分析", joined)
        self.assertIn("use ####", joined)

    def test_parser_normalizes_decorated_level_4_subtopic_heading(self) -> None:
        markdown = sample_markdown().replace(
            "#### 血压控制效果分析",
            "#### 4.1.1 血压控制效果分析——q01",
            1,
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            report_content = Path(temp_dir) / "content.md"
            report_content.write_text(markdown, encoding="utf-8")
            _, content = parse_markdown_content(report_content)

        self.assertEqual(
            content["result_analysis"][0]["subtopics"][0]["subtitle"],
            "血压控制效果分析",
        )

    def test_preflight_explains_unsupported_level_1_heading(self) -> None:
        markdown = sample_markdown().replace("## 前言", "# 前言", 1)
        with tempfile.TemporaryDirectory() as temp_dir:
            report_content = Path(temp_dir) / "content.md"
            report_content.write_text(markdown, encoding="utf-8")
            meta, content = parse_markdown_content(report_content)

        with self.assertRaises(PreflightError) as ctx:
            preflight_report_content(
                meta,
                content,
                library=load_dimension_library(),
                questionnaire=efficacy_questionnaire(),
            )

        joined = "\n".join(ctx.exception.errors)
        self.assertIn("# 前言", joined)
        self.assertIn("use ##", joined)

    def test_skill_documents_markdown_format_contract(self) -> None:
        skill_text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("## Markdown Format Contract", skill_text)
        self.assertIn("`### 4.1", skill_text)
        self.assertIn("`####", skill_text)
        self.assertIn("paragraphs", skill_text)
        self.assertIn("提醒卡", skill_text)

    def test_preflight_theme_miss_suggests_limited_candidates(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            report_content = Path(temp_dir) / "content.md"
            report_content.write_text(sample_markdown(), encoding="utf-8")
            meta, content = parse_markdown_content(report_content)
        meta = {**meta, "theme": "洛索洛芬价格调研"}

        with self.assertRaises(PreflightError) as ctx:
            preflight_report_content(
                meta,
                content,
                library=load_dimension_library(),
                questionnaire=efficacy_questionnaire(),
            )
        theme_errors = [error for error in ctx.exception.errors if "未命中固定维度表" in error]
        self.assertEqual(len(theme_errors), 1)
        self.assertIn("最接近的候选", theme_errors[0])
        self.assertLessEqual(theme_errors[0].count("洛索洛芬钠凝胶贴膏"), 5)

    def test_openai_agent_prompt_uses_current_5_2_heading(self) -> None:
        prompt = (ROOT / "agents" / "openai.yaml").read_text(encoding="utf-8")
        self.assertIn("5.2 调研结果总结", prompt)
        self.assertNotIn("5.2 调研结果分析", prompt)

    def test_attachment_name_defaults_to_theme_without_changing_report_title(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            report_content = Path(temp_dir) / "content.md"
            theme = "患者用药疗效"
            markdown = sample_markdown().replace("---\nproduct:", f"---\ntheme: {theme}\nproduct:")
            markdown = re.sub(r"^attachment_name: .*\n", "", markdown, flags=re.MULTILINE)
            report_content.write_text(markdown, encoding="utf-8")
            meta, content = parse_markdown_content(report_content)
            payload = build_payload(
                efficacy_questionnaire(),
                meta,
                content,
                Namespace(
                    product=None,
                    region=None,
                    time=None,
                    attachment_name=None,
                    survey_period=None,
                    sample_size=None,
                    valid_count=None,
                    disclaimer_unit=None,
                ),
            )
            self.assertEqual(payload["attachments"]["attachment1_name"], theme)
            self.assertEqual(payload["report_title"], f"{theme}问卷调研分析报告")

    def test_theme_replaces_report_title_and_header(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            report_content = Path(temp_dir) / "content.md"
            report_content.write_text(sample_markdown().replace("---\nproduct:", "---\ntheme: 患者用药疗效\nproduct:"), encoding="utf-8")
            meta, content = parse_markdown_content(report_content)
            payload = build_payload(
                efficacy_questionnaire(),
                meta,
                content,
                Namespace(
                    product=None,
                    region=None,
                    time=None,
                    attachment_name=None,
                    survey_period=None,
                    sample_size=None,
                    valid_count=None,
                    disclaimer_unit=None,
                ),
            )
            self.assertEqual(payload["report_title"], "患者用药疗效问卷调研分析报告")
            self.assertEqual(payload["header_text"], "患者用药疗效问卷调研分析报告")

            override_payload = build_payload(
                efficacy_questionnaire(),
                meta,
                content,
                Namespace(
                    product=None,
                    region=None,
                    time=None,
                    theme="慢病规范管理",
                    attachment_name=None,
                    survey_period=None,
                    sample_size=None,
                    valid_count=None,
                    disclaimer_unit=None,
                ),
            )
            self.assertEqual(override_payload["report_title"], "慢病规范管理问卷调研分析报告")
            self.assertEqual(override_payload["header_text"], "慢病规范管理问卷调研分析报告")

    def test_adherence_payload_uses_diverse_analysis_openings(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            report_content = Path(temp_dir) / "content.md"
            report_content.write_text(minimal_markdown(), encoding="utf-8")
            meta, content = parse_markdown_content(report_content)
            payload = build_payload(
                adherence_questionnaire(),
                meta,
                content,
                Namespace(
                    product=None,
                    region=None,
                    time=None,
                    attachment_name=None,
                    survey_period=None,
                    sample_size=None,
                    valid_count=None,
                    disclaimer_unit=None,
                ),
            )

        analysis_paragraphs = [
            subtopic["paragraphs"][0]
            for section in payload["result_analysis"]["sections"]
            for subtopic in section["subtopics"]
        ]
        openings = [analysis_opening(paragraph) for paragraph in analysis_paragraphs]
        self.assertFalse(all(paragraph.startswith("从当前题目反馈分布看") for paragraph in analysis_paragraphs))
        self.assertGreaterEqual(len(set(openings)), int(len(openings) * 0.7))
        for paragraph in analysis_paragraphs:
            self.assertGreaterEqual(len(paragraph), MIN_ANALYSIS_CHARS)
            self.assertLessEqual(len(paragraph), MAX_ANALYSIS_CHARS)
            self.assertTrue(is_complete_analysis(paragraph))

    def test_build_payload_requires_ai_key_issue_analysis(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            report_content = Path(temp_dir) / "content.md"
            report_content.write_text(minimal_markdown(include_key_issue=False), encoding="utf-8")
            meta, content = parse_markdown_content(report_content)
            with self.assertRaisesRegex(ValueError, "5\\.1"):
                build_payload(
                    adherence_questionnaire(),
                    meta,
                    content,
                    Namespace(
                        product=None,
                        region=None,
                        time=None,
                        attachment_name=None,
                        survey_period=None,
                        sample_size=None,
                        valid_count=None,
                        disclaimer_unit=None,
                    ),
                )

    def test_build_payload_requires_explicit_key_issue_question_refs(self) -> None:
        bad_content = minimal_markdown().replace("key_issue_question_refs: '[\"q03\", \"q08\"]'\n", "")
        with tempfile.TemporaryDirectory() as temp_dir:
            report_content = Path(temp_dir) / "content.md"
            report_content.write_text(bad_content, encoding="utf-8")
            meta, content = parse_markdown_content(report_content)
            with self.assertRaisesRegex(ValueError, "key_issue_question_refs"):
                build_payload(
                    adherence_questionnaire(),
                    meta,
                    content,
                    Namespace(
                        product=None,
                        region=None,
                        time=None,
                        attachment_name=None,
                        survey_period=None,
                        sample_size=None,
                        valid_count=None,
                        disclaimer_unit=None,
                    ),
                )

    def test_build_payload_rejects_unknown_key_issue_question_ref(self) -> None:
        bad_content = minimal_markdown().replace('["q03", "q08"]', '["q03", "q15"]')
        with tempfile.TemporaryDirectory() as temp_dir:
            report_content = Path(temp_dir) / "content.md"
            report_content.write_text(bad_content, encoding="utf-8")
            meta, content = parse_markdown_content(report_content)
            with self.assertRaisesRegex(ValueError, "q15"):
                build_payload(
                    adherence_questionnaire(),
                    meta,
                    content,
                    Namespace(
                        product=None,
                        region=None,
                        time=None,
                        attachment_name=None,
                        survey_period=None,
                        sample_size=None,
                        valid_count=None,
                        disclaimer_unit=None,
                    ),
                )

    def test_build_payload_rejects_invalid_ai_key_issue_analysis_length(self) -> None:
        bad_content = minimal_markdown().replace(AI_ADHERENCE_KEY_ISSUE_1, "过短的重点问题分析。")
        with tempfile.TemporaryDirectory() as temp_dir:
            report_content = Path(temp_dir) / "content.md"
            report_content.write_text(bad_content, encoding="utf-8")
            meta, content = parse_markdown_content(report_content)
            with self.assertRaisesRegex(ValueError, "5\\.1"):
                build_payload(
                    adherence_questionnaire(),
                    meta,
                    content,
                    Namespace(
                        product=None,
                        region=None,
                        time=None,
                        attachment_name=None,
                        survey_period=None,
                        sample_size=None,
                        valid_count=None,
                        disclaimer_unit=None,
                    ),
                )

    def test_build_payload_requires_ai_overall_analysis(self) -> None:
        bad_content = re.sub(r"\n### 5\.2调研结果总结\n.*?(?=\n### 5\.3建议)", "\n", minimal_markdown(), flags=re.DOTALL)
        with tempfile.TemporaryDirectory() as temp_dir:
            report_content = Path(temp_dir) / "content.md"
            report_content.write_text(bad_content, encoding="utf-8")
            meta, content = parse_markdown_content(report_content)
            with self.assertRaisesRegex(ValueError, "5\\.2"):
                build_payload(
                    adherence_questionnaire(),
                    meta,
                    content,
                    Namespace(
                        product=None,
                        region=None,
                        time=None,
                        attachment_name=None,
                        survey_period=None,
                        sample_size=None,
                        valid_count=None,
                        disclaimer_unit=None,
                    ),
                )

    def test_build_payload_requires_ai_recommendations(self) -> None:
        bad_content = re.sub(r"\n### 5\.3建议\n.*$", "\n", minimal_markdown(), flags=re.DOTALL)
        with tempfile.TemporaryDirectory() as temp_dir:
            report_content = Path(temp_dir) / "content.md"
            report_content.write_text(bad_content, encoding="utf-8")
            meta, content = parse_markdown_content(report_content)
            with self.assertRaisesRegex(ValueError, "5\\.3"):
                build_payload(
                    adherence_questionnaire(),
                    meta,
                    content,
                    Namespace(
                        product=None,
                        region=None,
                        time=None,
                        attachment_name=None,
                        survey_period=None,
                        sample_size=None,
                        valid_count=None,
                        disclaimer_unit=None,
                    ),
                )

    def test_build_payload_rejects_conflicting_draft_structure(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            report_content = Path(temp_dir) / "content.md"
            report_content.write_text(
                sample_markdown()
                .replace("### 4.1药品疗效", "### 4.8不存在的维度"),
                encoding="utf-8",
            )
            meta, content = parse_markdown_content(report_content)
            with self.assertRaisesRegex(ValueError, "AI draft"):
                build_payload(
                    efficacy_questionnaire(),
                    meta,
                    content,
                    Namespace(
                        product=None,
                        region=None,
                        time=None,
                        attachment_name=None,
                        survey_period=None,
                        sample_size=None,
                        valid_count=None,
                        disclaimer_unit=None,
                    ),
                )

    def test_normalize_survey_period_accepts_compact_chinese_range(self) -> None:
        self.assertEqual(
            normalize_survey_period("2025年9月1日至9月30日"),
            "2025年09月01日——2025年09月30日",
        )
        self.assertEqual(
            normalize_survey_period("2025年9月1日-10月2日"),
            "2025年09月01日——2025年10月02日",
        )

    def test_render_from_template_preserves_template_pages_and_fields(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            report_content = Path(temp_dir) / "content.md"
            report_content.write_text(sample_markdown().replace("---\nproduct:", "---\ntheme: 患者用药疗效\nproduct:"), encoding="utf-8")
            meta, content = parse_markdown_content(report_content)
            payload = build_payload(
                efficacy_questionnaire(),
                meta,
                content,
                Namespace(
                    product=None,
                    region=None,
                    time=None,
                    attachment_name=None,
                    survey_period=None,
                    sample_size=None,
                    valid_count=None,
                    disclaimer_unit=None,
                ),
            )
            output_docx = Path(temp_dir) / "rendered.docx"
            TemplateRenderer(Path(payload["meta"]["template_doc"]), payload).render(output_docx)
            validate_docx(output_docx, payload)

            document = Document(output_docx)
            texts = [paragraph.text.strip() for paragraph in document.paragraphs if paragraph.text.strip()]
            all_text = "\n".join(texts)
            expected_table_questions = expected_result_table_questions(payload)
            for required in ["问卷调研服务结算", "目录", "前言", "项目背景", "项目开展情况", "问卷说明", "问卷结果分析", "调研结果", "免责申明"]:
                self.assertIn(required, texts)
            self.assertLess(texts.index("目录"), texts.index("前言"))
            self.assertIn(payload["report_title"], texts)
            self.assertIn("4.1 药品疗效", texts)
            self.assertIn("（1） 血压控制效果分析", texts)
            self.assertIn("（1） 服药频率满意度分析", texts)
            self.assertIn("（1） 价格负担影响分析", texts)
            self.assertIn("（1） 药品供应稳定性分析", texts)
            self.assertIn("（1） 说明书信息清晰度分析", texts)
            self.assertIn("附件2：问卷调查明细表", texts)
            for subtitle in ["（1） 头晕头痛不良反应分析", "（1） 购药渠道分析", "（1） 药品供应稳定性分析"]:
                subtitle_idx = texts.index(subtitle)
                body_text = texts[subtitle_idx + 1]
                self.assertGreaterEqual(len(body_text), MIN_ANALYSIS_CHARS)
                self.assertLessEqual(len(body_text), MAX_ANALYSIS_CHARS)
                self.assertNotRegex(body_text, r"[ABCD]\.")
                self.assertRegex(body_text, r"[%％]")
                self.assertNotIn("选项A", body_text)
                self.assertNotIn("逐项分布", body_text)
                self.assertTrue(any(marker in body_text for marker in ["表明", "说明", "反映", "提示"]))
            self.assertNotIn("E.E", all_text)
            self.assertNotRegex(all_text, r"\n#+")
            self.assertGreaterEqual(len(document.tables), len(expected_table_questions) + 1)
            self.assertEqual(len(document.sections), 5)
            self.assertEqual(document.sections[0].header.paragraphs[0].text, payload["header_text"])
            self.assertEqual(payload["report_title"], "患者用药疗效问卷调研分析报告")
            self.assertEqual(payload["header_text"], "患者用药疗效问卷调研分析报告")
            self.assertIn("项目工具：调查问卷，14道选择题。其内容涵盖药品疗效、药品安全性、用药行为与习惯、用药便利性、药品经济性、药品可及性、用药指导信息评价7大维度，全面覆盖患者用药全流程关键节点。", texts)
            self.assertIn("样本采集时间：2025年10月01日-10月31日", texts)
            self.assertIn(f"服务单位：{payload['service']['unit']}", texts)
            self.assertIn(f"日期：{payload['service']['date']}", texts)
            self.assertLess(texts.index(f"服务单位：{payload['service']['unit']}"), texts.index(f"日期：{payload['service']['date']}"))
            self.assertIn(f"服务提供单位:{payload['service']['unit']}", texts)
            self.assertIn(payload["service"]["date"], texts)
            settlement = [[cell.text.strip() for cell in row.cells] for row in document.tables[0].rows]
            self.assertEqual(settlement[1][3], "1789例")
            self.assertEqual(settlement[1][4], "178,900")
            self.assertEqual(settlement[2][4], "30,000")
            self.assertEqual(settlement[3][4], "208,900")
            service_para = next(paragraph for paragraph in document.paragraphs if paragraph.text.strip() == f"服务单位：{payload['service']['unit']}")
            date_para = next(paragraph for paragraph in document.paragraphs if paragraph.text.strip() == f"日期：{payload['service']['date']}")
            self.assertEqual(service_para.alignment, 2)
            self.assertEqual(date_para.alignment, 2)
            key_issue_idx = texts.index("5.1问卷重点问题分析")
            key_issue_end = texts.index("5.2调研结果总结")
            key_issue_body = texts[key_issue_idx + 1:key_issue_end]
            self.assertNotIn("重点问题分析", key_issue_body)
            self.assertNotIn("1. 血压控制现状与特征", key_issue_body)
            self.assertNotIn("2. 不良反应发生率", key_issue_body)
            self.assertEqual(key_issue_body, [AI_KEY_ISSUE_PARAGRAPH_1, AI_KEY_ISSUE_PARAGRAPH_2])
            self.assertNotIn("呈现出较明确的反馈集中趋势", "\n".join(key_issue_body))
            self.assertNotIn("该环节已经成为影响", "\n".join(key_issue_body))
            self.assertNotIn("5.2调研结果分析", texts)
            overall_idx = texts.index("5.2调研结果总结")
            overall_end = texts.index("5.3建议")
            overall_paragraphs = texts[overall_idx + 1:overall_end]
            self.assertGreaterEqual(len(overall_paragraphs), 2)
            self.assertLessEqual(sum(len(paragraph) for paragraph in overall_paragraphs), 700)
            self.assertEqual(overall_paragraphs, payload["summary"]["overall_analysis"])
            attachment1_idx_for_summary = next(i for i, text in enumerate(texts) if i > overall_end and text.startswith("附件1"))
            recommendation_paragraphs = texts[overall_end + 1:attachment1_idx_for_summary]
            self.assertEqual(recommendation_paragraphs, payload["summary"]["recommendations"])
            self.assertNotIn("药企方面", "\n".join(recommendation_paragraphs))
            self.assertNotIn("临床层面：", "\n".join(recommendation_paragraphs))
            first_key_issue_para = next(paragraph for paragraph in document.paragraphs if paragraph.text.strip() == key_issue_body[0])
            self.assertEqual(first_key_issue_para.alignment, 3)
            self.assertEqual(first_key_issue_para.paragraph_format.line_spacing, 2.5)
            self.assertEqual(first_key_issue_para.paragraph_format.first_line_indent, 304800)
            disclaimer_heading = next(paragraph for paragraph in document.paragraphs if paragraph.text.strip() == "免责申明")
            disclaimer_heading_pos = next(i for i, paragraph in enumerate(document.paragraphs) if paragraph.text.strip() == "免责申明")
            disclaimer_item = next(
                paragraph
                for paragraph in document.paragraphs[disclaimer_heading_pos + 1:]
                if paragraph.text.strip().startswith("（1）")
            )
            disclaimer_unit = next(paragraph for paragraph in document.paragraphs if paragraph.text.strip() == f"服务提供单位:{payload['service']['unit']}")
            self.assertEqual(disclaimer_heading.alignment, 1)
            self.assertTrue(disclaimer_heading.runs)
            self.assertEqual(disclaimer_heading.runs[0].font.name, "宋体")
            self.assertEqual(disclaimer_heading.runs[0].font.size.pt, 16)
            self.assertTrue(disclaimer_heading.runs[0].bold)
            self.assertEqual(disclaimer_item.alignment, 3)
            self.assertEqual(disclaimer_item.paragraph_format.first_line_indent, 0)
            self.assertEqual(disclaimer_unit.alignment, 2)
            attachment_question = next(paragraph for paragraph in document.paragraphs if "您服用厄贝沙坦氢氯噻嗪片后，血压控制效果如何？" in paragraph.text.strip())
            attachment_option = next(paragraph for paragraph in document.paragraphs if paragraph.text.strip().startswith("A. 选项A"))
            self.assertEqual(attachment_question.runs[0].font.name, "宋体")
            self.assertEqual(attachment_option.runs[0].font.name, "宋体")

            analysis_table_questions = []
            for table in document.tables:
                first_cell_text = table.cell(0, 0).text.strip()
                normalized_text = re.sub(r"^\d+\.", "", first_cell_text)
                for question in expected_table_questions:
                    if normalized_text == question:
                        analysis_table_questions.append(normalized_text)
            self.assertEqual(len(analysis_table_questions), len(expected_table_questions))
            self.assertEqual(Counter(analysis_table_questions), Counter(expected_table_questions))
            self.assertIn("您对厄贝沙坦氢氯噻嗪片的服药频率满意度如何？", analysis_table_questions)
            self.assertIn("您认为厄贝沙坦氢氯噻嗪片的价格对您的用药负担影响如何？", analysis_table_questions)
            self.assertIn("您所在地区的厄贝沙坦氢氯噻嗪片供应是否稳定？", analysis_table_questions)
            self.assertIn("您对厄贝沙坦氢氯噻嗪片说明书中 “用法用量”“不良反应” 的标注清晰度评价如何？", analysis_table_questions)

            with ZipFile(output_docx) as zipped:
                xml = zipped.read("word/document.xml").decode("utf-8", "ignore")
                styles_xml = zipped.read("word/styles.xml").decode("utf-8", "ignore")
                theme_xml = zipped.read("word/theme/theme1.xml").decode("utf-8", "ignore")
                settings_xml = zipped.read("word/settings.xml").decode("utf-8", "ignore")
                chart_names = [name for name in zipped.namelist() if re.match(r"word/charts/chart\d+\.xml$", name)]
                media_files = [name for name in zipped.namelist() if name.startswith("word/media/") and name != "word/media/"]
            with ZipFile(Path(payload["meta"]["template_doc"])) as template_zipped:
                template_chart_names = [name for name in template_zipped.namelist() if re.match(r"word/charts/chart\d+\.xml$", name)]
                template_media_files = [name for name in template_zipped.namelist() if name.startswith("word/media/") and name != "word/media/"]
            self.assertIn('TOC \\o "1-3" \\h \\u', xml)
            self.assertNotIn("w:sdt", xml)
            self.assertIn("updateFields", settings_xml)
            self.assertIn('w:val="true"', settings_xml)
            self.assertIn("调研时间：2025年10月01日-10月31日", xml)
            self.assertNotIn("2025年11月1日-11月30日", xml)
            self.assertIn("宋体", xml)
            self.assertIn("宋体", styles_xml)
            self.assertIn("宋体", theme_xml)
            self.assertNotIn("汉仪中宋简", xml + styles_xml + theme_xml)
            self.assertEqual(sorted(chart_names), sorted(template_chart_names + ["word/charts/chart3.xml", "word/charts/chart4.xml"]))
            self.assertIn("word/charts/chart3.xml", chart_names)
            self.assertIn("word/charts/chart4.xml", chart_names)
            self.assertGreaterEqual(len(media_files), len(template_media_files) + 2)

            preface_idx = texts.index("前言")
            title_idx = texts.index(payload["report_title"])
            preface_body = texts[preface_idx + 1:title_idx]
            self.assertEqual(len(preface_body), 2)
            self.assertIn(payload["preface"][0], preface_body)
            self.assertIn(payload["preface"][-1], preface_body)

            background_idx = texts.index("项目背景")
            execution_idx = texts.index("项目开展情况")
            background_body = texts[background_idx + 1:execution_idx]
            self.assertEqual(len(background_body), 2)
            self.assertEqual(background_body, payload["project_background"])

            drawing_indices = [i for i, paragraph in enumerate(document.paragraphs) if paragraph._element.xpath('.//w:drawing')]
            result_idx = next(i for i, paragraph in enumerate(document.paragraphs) if paragraph.text.strip() == "问卷结果分析")
            section_41_idx = next(i for i, paragraph in enumerate(document.paragraphs) if paragraph.text.strip() == "4.1 药品疗效")
            key_issue_heading_idx = next(i for i, paragraph in enumerate(document.paragraphs) if paragraph.text.strip() == "5.1问卷重点问题分析")
            key_issue_end_idx = next(i for i, paragraph in enumerate(document.paragraphs) if paragraph.text.strip() == "5.2调研结果总结")
            result_drawings = [i for i in drawing_indices if result_idx < i < section_41_idx]
            key_issue_drawings = [i for i in drawing_indices if key_issue_heading_idx < i < key_issue_end_idx]
            self.assertEqual(len(result_drawings), 2)
            self.assertEqual(len(key_issue_drawings), 2)
            key_issue_chart_refs = chart_refs_between(output_docx, "5.1问卷重点问题分析", "5.2调研结果总结")
            self.assertEqual(key_issue_chart_refs, ["charts/chart3.xml", "charts/chart4.xml"])
            self.assertEqual([chart_part_type(output_docx, ref) for ref in key_issue_chart_refs], ["pie3DChart", "pie3DChart"])

            xml_root = ET.fromstring(xml.encode("utf-8"))
            ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
            for paragraph in xml_root.findall(".//w:p", ns):
                para_text = "".join(node.text or "" for node in paragraph.findall(".//w:t", ns)).strip()
                if re.match(r"^（\\d+）", para_text):
                    ppr = paragraph.find("w:pPr", ns)
                    self.assertIsNone(ppr.find("w:numPr", ns) if ppr is not None else None)

            attachment1_idx = texts.index(f"附件1：{payload['attachments']['attachment1_name']}")
            attachment2_idx = texts.index("附件2：问卷调查明细表")
            attachment_body = texts[attachment1_idx + 1:attachment2_idx]
            expected_questions = payload["attachments"]["attachment1_questions"]
            attachment_heading = next(paragraph for paragraph in document.paragraphs if paragraph.text.strip() == f"附件1：{payload['attachments']['attachment1_name']}")
            self.assertTrue(attachment_heading.runs)
            self.assertEqual(attachment_heading.runs[0].font.size.pt, 22)
            self.assertEqual(attachment_body[0], "（1） 您服用厄贝沙坦氢氯噻嗪片后，血压控制效果如何？")
            self.assertEqual(attachment_body[1:5], ["A. 选项A", "B. 选项B", "C. 选项C", "D. 选项D"])
            self.assertEqual(attachment_body[5], "（2） 您服用厄贝沙坦氢氯噻嗪片期间，是否出现过头晕、头痛症状？")
            self.assertNotIn("（1） 1.", "\n".join(attachment_body))
            self.assertNotIn("（2） 6.", "\n".join(attachment_body))
            for display_index, question in enumerate(expected_questions, start=1):
                formatted = f"（{display_index}） {re.sub(r'^\\s*\\d+\\s*[\\.．、]\\s*', '', question['question'])}"
                self.assertIn(formatted, attachment_body)
                question_pos = attachment_body.index(formatted)
                expected_options = [f"{opt['code']}. {opt['text']}" for opt in question["options"]]
                actual_options = attachment_body[question_pos + 1:question_pos + 1 + len(expected_options)]
                self.assertEqual(actual_options, expected_options)

    def test_render_from_template_does_not_fallback_to_first_visual_group_on_unmatched_table(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            report_content = Path(temp_dir) / "content.md"
            report_content.write_text(sample_markdown(), encoding="utf-8")
            meta, content = parse_markdown_content(report_content)
            payload = build_payload(
                efficacy_questionnaire(),
                meta,
                content,
                Namespace(
                    product=None,
                    region=None,
                    time=None,
                    attachment_name=None,
                    survey_period=None,
                    sample_size=None,
                    valid_count=None,
                    disclaimer_unit=None,
                ),
            )

            tampered_template = Path(temp_dir) / "tampered-template.docx"
            with ZipFile(Path(payload["meta"]["template_doc"])) as src_zip, ZipFile(tampered_template, "w") as dst_zip:
                for item in src_zip.infolist():
                    data = src_zip.read(item.filename)
                    if item.filename == "word/document.xml":
                        text = data.decode("utf-8", "ignore").replace(
                            "1.您服用厄贝沙坦氢氯噻嗪片后，血压控制效果如何？",
                            "X.您服用厄贝沙坦氢氯噻嗪片后，血压控制效果如何？",
                            1,
                        )
                        data = text.encode("utf-8")
                    dst_zip.writestr(item, data)

            output_docx = Path(temp_dir) / "rendered.docx"
            TemplateRenderer(tampered_template, payload).render(output_docx)

            document = Document(output_docx)
            expected_table_questions = expected_result_table_questions(payload)
            analysis_table_questions = []
            for table in document.tables:
                first_cell_text = table.cell(0, 0).text.strip()
                for question in expected_table_questions:
                    if first_cell_text == question:
                        analysis_table_questions.append(first_cell_text)
            counts = Counter(analysis_table_questions)
            self.assertLessEqual(counts[payload["result_analysis"]["sections"][0]["visual_groups"][0]["table_data"]["question"]], 1)

    def test_render_from_template_recalculates_settlement_total(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            report_content = Path(temp_dir) / "content.md"
            report_content.write_text(sample_markdown(), encoding="utf-8")
            meta, content = parse_markdown_content(report_content)
            payload = build_payload(
                efficacy_questionnaire(),
                meta,
                content,
                Namespace(
                    product=None,
                    region=None,
                    time=None,
                    attachment_name=None,
                    survey_period=None,
                    sample_size="984",
                    valid_count=None,
                    disclaimer_unit=None,
                ),
            )

            output_docx = Path(temp_dir) / "settlement.docx"
            TemplateRenderer(Path(payload["meta"]["template_doc"]), payload).render(output_docx)
            validate_docx(output_docx, payload)

            settlement = [[cell.text.strip() for cell in row.cells] for row in Document(output_docx).tables[0].rows]
            self.assertEqual(settlement[1][3], "984例")
            self.assertEqual(settlement[1][4], "98,400")
            self.assertEqual(settlement[2][4], "30,000")
            self.assertEqual(settlement[3][4], "128,400")

    def test_adherence_render_removes_extra_template_sections_and_passes_final_validation(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            report_content = Path(temp_dir) / "content.md"
            report_content.write_text(minimal_markdown(), encoding="utf-8")
            meta, content = parse_markdown_content(report_content)
            payload = build_payload(
                adherence_questionnaire(),
                meta,
                content,
                Namespace(
                    product=None,
                    region=None,
                    time=None,
                    attachment_name=None,
                    survey_period=None,
                    sample_size=None,
                    valid_count=None,
                    disclaimer_unit=None,
                ),
            )
            validate_payload(payload)
            self.assertEqual(payload["meta"]["template_type"], "依从性与用药习惯")
            self.assertEqual([section["section_number"] for section in payload["result_analysis"]["sections"]], ["4.1", "4.2", "4.3", "4.4"])

            output_docx = Path(temp_dir) / "adherence.docx"
            TemplateRenderer(Path(payload["meta"]["template_doc"]), payload).render(output_docx)
            validate_docx(output_docx, payload)

            texts = [paragraph.text.strip() for paragraph in Document(output_docx).paragraphs if paragraph.text.strip()]
            self.assertIn("4.1 药物认知与信息获取", texts)
            self.assertIn("4.4 健康教育与支持需求", texts)
            self.assertNotIn("4.5 药品经济性", texts)
            self.assertNotIn("4.6 药品可及性", texts)
            self.assertNotIn("4.7 用药指导信息评价", texts)

    def test_final_validator_rejects_historical_regressions(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            report_content = Path(temp_dir) / "content.md"
            report_content.write_text(sample_markdown(), encoding="utf-8")
            meta, content = parse_markdown_content(report_content)
            payload = build_payload(
                efficacy_questionnaire(),
                meta,
                content,
                Namespace(
                    product=None,
                    region=None,
                    time=None,
                    attachment_name=None,
                    survey_period=None,
                    sample_size=None,
                    valid_count=None,
                    disclaimer_unit=None,
                ),
            )
            output_docx = Path(temp_dir) / "rendered.docx"
            TemplateRenderer(Path(payload["meta"]["template_doc"]), payload).render(output_docx)
            validate_docx(output_docx, payload)

            bad_payload = copy.deepcopy(payload)
            bad_payload["result_analysis"]["sections"] = bad_payload["result_analysis"]["sections"][:4]
            with self.assertRaisesRegex(FinalValidationError, "section (count|headings) mismatch"):
                validate_docx(output_docx, bad_payload)

            first_paragraph = payload["result_analysis"]["sections"][0]["subtopics"][0]["paragraphs"][0]
            old_style = (
                "建议继续优化。逐项分布来看，选择主要选项的患者占比达到39.13%，说明该题仍存在旧式百分比分析表达，"
                "并且把选项差异直接转写为数字判断，弱化了模板要求的主结论、解释和收束逻辑。整体来看，这类写法容易让报告回到机械枚举状态，"
                "无法体现患者真实反馈背后的行为含义，也不利于后续形成稳定的专业研判。建议继续沿用这种旧式表达会造成质量回退。"
            )
            old_style_docx = Path(temp_dir) / "old-style.docx"
            copy_docx_with_document_xml_replace(output_docx, old_style_docx, first_paragraph, old_style)
            with self.assertRaisesRegex(FinalValidationError, "Forbidden old-style analysis"):
                validate_docx(old_style_docx, payload)

            degraded_text_docx = Path(temp_dir) / "degraded-text.docx"
            degraded_text = first_paragraph.replace("从反馈结构看", "从当前题目反馈分布看", 1)
            copy_docx_with_document_xml_replace(output_docx, degraded_text_docx, first_paragraph, degraded_text)
            with self.assertRaisesRegex(FinalValidationError, "degraded analysis wording"):
                validate_docx(degraded_text_docx, payload)

            no_pct_docx = Path(temp_dir) / "no-pct.docx"
            no_pct = re.sub(r"\d+(?:\.\d+)?%", "较高比例", first_paragraph)
            copy_docx_with_document_xml_replace(output_docx, no_pct_docx, first_paragraph, no_pct)
            with self.assertRaisesRegex(FinalValidationError, "numeric percentage"):
                validate_docx(no_pct_docx, payload)

            attachment_docx = Path(temp_dir) / "bad-attachment.docx"
            copy_docx_with_document_xml_replace(
                output_docx,
                attachment_docx,
                "（1） 您服用厄贝沙坦氢氯噻嗪片后，血压控制效果如何？",
                "1.您服用厄贝沙坦氢氯噻嗪片后，血压控制效果如何？",
            )
            with self.assertRaisesRegex(FinalValidationError, "raw numeric question prefixes|question order mismatch"):
                validate_docx(attachment_docx, payload)

            attachment_heading_docx = Path(temp_dir) / "bad-attachment-heading.docx"
            copy_docx_with_document_xml_replace(
                output_docx,
                attachment_heading_docx,
                f"附件1：{payload['attachments']['attachment1_name']}",
                "附件1：问卷调查附件",
            )
            with self.assertRaisesRegex(FinalValidationError, "Attachment 1 heading mismatch"):
                validate_docx(attachment_heading_docx, payload)

            disclaimer_size_docx = Path(temp_dir) / "bad-disclaimer-size.docx"
            copy_docx_with_disclaimer_size(output_docx, disclaimer_size_docx, "28")
            with self.assertRaisesRegex(FinalValidationError, "Disclaimer heading"):
                validate_docx(disclaimer_size_docx, payload)

            font_docx = Path(temp_dir) / "bad-font.docx"
            copy_docx_with_document_xml_replace(output_docx, font_docx, "宋体", "SimSun", count=1000)
            with self.assertRaisesRegex(FinalValidationError, "Unexpected font"):
                validate_docx(font_docx, payload)

            placeholder_docx = Path(temp_dir) / "bad-placeholder.docx"
            copy_docx_with_document_xml_replace(
                output_docx,
                placeholder_docx,
                payload["report_title"],
                "{{field.report_title}}",
                count=1,
            )
            with self.assertRaisesRegex(FinalValidationError, "placeholder"):
                validate_docx(placeholder_docx, payload)

    def test_derive_preface_and_background_follow_template_rules(self) -> None:
        preface = derive_preface("厄贝沙坦氢氯噻嗪片", "北京市", "1789")
        background = derive_project_background("厄贝沙坦氢氯噻嗪片", "北京市")

        self.assertEqual(len(preface), 2)
        self.assertEqual(len(background), 2)
        self.assertGreaterEqual(sum(len(p) for p in preface), 380)
        self.assertLessEqual(sum(len(p) for p in preface), 430)
        self.assertGreaterEqual(sum(len(p) for p in background), 180)
        self.assertLessEqual(sum(len(p) for p in background), 360)
        self.assertTrue(any("北京市" in p for p in preface))
        self.assertTrue(any("1789" in p for p in preface))
        self.assertTrue(any("北京市" in p for p in background))
        self.assertNotIn("通用高血压降压药", "".join(preface))
        self.assertNotIn("通用高血压降压药", "".join(background))

    def test_expression_analysis_fits_new_style_rules(self) -> None:
        options = [
            {"label": "A", "text": "血压稳定在正常范围", "count": "880", "pct": "49.19%"},
            {"label": "B", "text": "血压多数时间处于正常范围", "count": "804", "pct": "44.94%"},
            {"label": "C", "text": "血压偶尔超出正常范围", "count": "105", "pct": "5.87%"},
            {"label": "D", "text": "血压持续超出正常范围", "count": "0", "pct": "0.00%"},
        ]
        paragraph = build_analysis_paragraph("您服用厄贝沙坦氢氯噻嗪片后，血压控制效果如何？", options)
        self.assertGreaterEqual(len(paragraph), MIN_ANALYSIS_CHARS)
        self.assertLessEqual(len(paragraph), MAX_ANALYSIS_CHARS)
        self.assertNotRegex(paragraph, r"[ABCD]\.")
        self.assertRegex(paragraph, r"[%％]")
        self.assertNotIn("选项A", paragraph)
        self.assertNotIn("选项B", paragraph)
        self.assertNotIn("逐项分布", paragraph)
        self.assertNotIn("从共性特征看", paragraph)
        self.assertTrue(is_complete_analysis(paragraph))

    def test_render_from_template_passes_with_max_allowed_lengths(self) -> None:
        """Fix-JLK length limits remain unchanged from spec; this test verifies
        that content at the allowed upper bounds still renders and validates.
        """
        with tempfile.TemporaryDirectory() as temp_dir:
            report_content = Path(temp_dir) / "content.md"
            base_md = sample_markdown()
            analysis_md = result_analysis_markdown(efficacy_questionnaire())
            # Truncate each analysis paragraph to the allowed max.
            padded_lines = []
            for line in analysis_md.split("\n"):
                if line and not line.startswith("#") and len(line) > MAX_ANALYSIS_CHARS:
                    padded_lines.append(line[:MAX_ANALYSIS_CHARS])
                else:
                    padded_lines.append(line)
            padded_analysis = "\n".join(padded_lines)
            report_content.write_text(
                base_md.replace(analysis_md, padded_analysis),
                encoding="utf-8",
            )
            meta, content = parse_markdown_content(report_content)
            payload = build_payload(
                efficacy_questionnaire(),
                meta,
                content,
                Namespace(
                    product=None,
                    region=None,
                    time=None,
                    attachment_name=None,
                    survey_period=None,
                    sample_size=None,
                    valid_count=None,
                    disclaimer_unit=None,
                ),
            )
            output_docx = Path(temp_dir) / "max_length_rendered.docx"
            TemplateRenderer(Path(payload["meta"]["template_doc"]), payload).render(output_docx)
            validate_docx(output_docx, payload)

    def test_expression_opening_style_library_rotates_stably(self) -> None:
        self.assertGreaterEqual(len(OPENING_STYLE_LIBRARY), 15)
        options = [
            {"label": "A", "text": "非常了解", "count": "410", "pct": "41.00%"},
            {"label": "B", "text": "比较了解", "count": "360", "pct": "36.00%"},
            {"label": "C", "text": "一般了解", "count": "180", "pct": "18.00%"},
            {"label": "D", "text": "不了解", "count": "50", "pct": "5.00%"},
        ]
        paragraphs = [
            build_analysis_paragraph("您对心达康胶囊作用的了解程度如何？", options, style_index=index)
            for index in range(15)
        ]
        openings = [analysis_opening(paragraph) for paragraph in paragraphs]
        self.assertEqual(len(set(openings)), 15)
        self.assertNotIn("从当前题目反馈分布看", openings)
        for paragraph in paragraphs:
            self.assertTrue(is_complete_analysis(paragraph))

    def test_derive_subtitle_uses_semantic_mapping_not_truncation(self) -> None:
        from scripts.cluster_dimensions import cluster_dimensions
        questionnaire = adherence_questionnaire()
        grouped = cluster_dimensions(questionnaire)
        for section in grouped["sections"]:
            for subtopic in section.get("subtopics", []):
                subtitle = subtopic.get("subtitle", "")
                for pattern in [r"^(您|你|是否|怎么|什么|多少|哪个)", r"分析$.*(?:您|是否|怎么)"]:
                    self.assertNotRegex(subtitle, pattern, f"口语化副标题: {subtitle}")

    def test_ai_dimensions_override_hardcoded_template(self) -> None:
        from scripts.cluster_dimensions import cluster_dimensions
        questionnaire = adherence_questionnaire()
        ai_dimensions = dynamic_ai_dimensions()
        grouped = cluster_dimensions(questionnaire, ai_dimensions=ai_dimensions)
        self.assertEqual(grouped["dimension_count"], 3)
        self.assertEqual(len(grouped["project_dimensions"]), 3)
        self.assertEqual(grouped["project_dimensions"][0], "药物认知与信息获取")
        self.assertEqual(grouped["project_dimensions"][1], "用药行为与依从性")
        self.assertEqual(grouped["project_dimensions"][2], "健康教育与支持需求")
        self.assertEqual(grouped["sections"][0]["section_number"], "4.1")
        self.assertEqual(grouped["sections"][0]["section_title"], "药物认知与信息获取")
        self.assertEqual(grouped["sections"][0]["section_intro"], "本维度用于观察患者对药物作用的了解程度及信息来源结构。")
        q01_refs = grouped["sections"][0]["subtopics"][0]["question_refs"]
        self.assertTrue(any("q01" in r for r in q01_refs))
        self.assertEqual(grouped["key_issue_preferred_sections"], ["4.1", "4.2"])
        has_chart = any(vg.get("chart_type") is not None for vg in grouped["sections"][0]["visual_groups"])
        self.assertTrue(has_chart)

    def test_fixed_dimensions_empty_questionnaire_has_no_dimensions(self) -> None:
        library = load_dimension_library()
        theme_entry = resolve_theme(
            {},
            {"theme": "心达康胶囊的患者依从性调研问卷"},
            Namespace(theme=None),
            library,
        )
        ai_dimensions = fixed_dimensions_to_ai(theme_entry, {"questions": [], "question_count": 0})
        grouped = cluster_dimensions({"questions": [], "question_count": 0}, ai_dimensions=ai_dimensions)
        self.assertEqual(grouped["dimension_count"], 0)
        self.assertEqual(grouped["sections"], [])
        self.assertEqual(grouped["project_dimensions"], [])

    def test_fixed_dimensions_include_jiudian_luosuoluofen_themes(self) -> None:
        library = load_dimension_library()
        theme_entry = resolve_theme(
            {},
            {"theme": "洛索洛芬钠凝胶贴膏价格敏感度调研-患者"},
            Namespace(theme=None),
            library,
        )
        self.assertIsNotNone(theme_entry)
        self.assertEqual(len(library["themes"]), 28)
        self.assertEqual([dim["name"] for dim in theme_entry["dimensions"]], [
            "价格感知与效果匹配",
            "价格变动影响",
            "用药决策与使用方式类",
            "价格决策权重与替代选择",
        ])

        questionnaire = {
            "question_count": 14,
            "questions": [
                {"number": number, "question": f"第{number}题", "options": []}
                for number in range(3, 15)
            ],
        }
        ai_dimensions = fixed_dimensions_to_ai(theme_entry, questionnaire)
        grouped = cluster_dimensions(questionnaire, ai_dimensions=ai_dimensions)
        section_refs = {
            section["section_number"]: [
                ref
                for subtopic in section["subtopics"]
                for ref in subtopic["question_refs"]
            ]
            for section in grouped["sections"]
        }
        self.assertEqual(section_refs["4.1"], ["q03", "q04"])
        self.assertEqual(section_refs["4.2"], ["q05", "q09", "q12"])
        self.assertEqual(section_refs["4.3"], ["q06", "q07", "q08", "q10", "q11"])
        self.assertEqual(section_refs["4.4"], ["q13", "q14"])

    def test_fixed_dimensions_include_zhuangguzhitong_themes(self) -> None:
        library = load_dimension_library()
        theme_entry = resolve_theme(
            {},
            {"theme": "壮骨止痛胶囊药品认知度调研（患者）"},
            Namespace(theme=None),
            library,
        )
        self.assertIsNotNone(theme_entry)
        self.assertEqual([dim["name"] for dim in theme_entry["dimensions"]], [
            "认知获取渠道",
            "用药认知与掌握程度",
            "用药动机与使用评价",
            "选购偏好与信息需求",
        ])

        questionnaire = {
            "question_count": 10,
            "questions": [
                {"number": number, "question": f"第{number}题", "options": []}
                for number in range(1, 11)
            ],
        }
        ai_dimensions = fixed_dimensions_to_ai(theme_entry, questionnaire)
        grouped = cluster_dimensions(questionnaire, ai_dimensions=ai_dimensions)
        section_refs = {
            section["section_number"]: [
                ref
                for subtopic in section["subtopics"]
                for ref in subtopic["question_refs"]
            ]
            for section in grouped["sections"]
        }
        self.assertEqual(section_refs["4.1"], ["q01", "q07"])
        self.assertEqual(section_refs["4.2"], ["q03", "q04"])
        self.assertEqual(section_refs["4.3"], ["q02", "q05", "q06"])
        self.assertEqual(section_refs["4.4"], ["q08", "q09", "q10"])

    def test_ai_dimensions_build_payload_integration(self) -> None:
        ai_dimensions = dynamic_ai_dimensions()
        with tempfile.TemporaryDirectory() as temp_dir:
            report_content = Path(temp_dir) / "content.md"
            report_content.write_text(dynamic_markdown(), encoding="utf-8")
            meta, content = parse_markdown_content(report_content)
            from scripts.build_payload import parse_dimensions_from_meta
            parsed_dims = parse_dimensions_from_meta({"dimensions_json": json.dumps(ai_dimensions)})
            self.assertEqual(parsed_dims["dimensions"][0]["name"], "药物认知与信息获取")
            payload = build_payload(
                adherence_questionnaire(),
                {**meta, "dimensions_json": json.dumps(ai_dimensions)},
                content,
                Namespace(
                    product=None,
                    region=None,
                    time=None,
                    attachment_name=None,
                    survey_period=None,
                    sample_size=None,
                    valid_count=None,
                    disclaimer_unit=None,
                ),
            )
            output_docx = Path(temp_dir) / "dynamic_dimensions.docx"
            TemplateRenderer(Path(payload["meta"]["template_doc"]), payload).render(output_docx)
            validate_docx(output_docx, payload)
        validate_payload(payload)
        self.assertEqual(len(payload["result_analysis"]["sections"]), 3)
        self.assertEqual(payload["result_analysis"]["sections"][0]["section_title"], "药物认知与信息获取")
        self.assertEqual(payload["meta"]["template_type"], "依从性与用药习惯")

    def test_dimensions_json_validation_rejects_bad_schema(self) -> None:
        from scripts.build_payload import parse_dimensions_from_meta

        invalid_cases = [
            ("not json", "dimensions_json must be valid JSON"),
            (json.dumps({"dimensions": []}), "dimensions_json.dimensions must be a non-empty list"),
            (json.dumps({"dimensions": [{"name": "", "intro": "说明", "subtopics": []}]}), "dimensions_json.dimensions[0].name is required"),
            (json.dumps({"dimensions": [{"name": "维度", "intro": "说明", "subtopics": [{"patterns": [], "subtitle": "标题"}]}]}), "patterns must be a non-empty list"),
            (json.dumps({"dimensions": [{"name": "维度", "intro": "说明", "subtopics": [{"patterns": ["["], "subtitle": "标题"}]}]}), "invalid regex"),
            (json.dumps({"dimensions": [{"name": "维度", "intro": "说明", "subtopics": [{"patterns": ["题目"], "subtitle": "标题"}], "charts": [{"patterns": ["题目"], "chart_type": "line", "chart_style_profile": "efficacy_pie"}]}]}), "chart_type must be one of"),
        ]

        for raw, message in invalid_cases:
            with self.subTest(message=message):
                with self.assertRaises(ValueError) as ctx:
                    parse_dimensions_from_meta({"dimensions_json": raw})
                self.assertIn(message, str(ctx.exception))

    def test_is_complete_analysis_rejects_old_style_or_invalid_length(self) -> None:
        old_style = "建议继续优化。就逐项分布而言，选择A.选项A的患者占39.13%。整体来看，前两项反馈占比很高。从共性特征看，当前反馈较积极。"
        too_short = "多数患者反馈较积极，但仍需继续观察。"
        too_long = "整体反馈积极，说明产品表现较稳。" * 30
        self.assertFalse(is_complete_analysis(old_style))
        self.assertFalse(is_complete_analysis(too_short))
        self.assertFalse(is_complete_analysis(too_long))

    def test_validate_payload_rejects_preface_background_that_break_rules(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            report_content = Path(temp_dir) / "content.md"
            report_content.write_text(sample_markdown(), encoding="utf-8")
            meta, content = parse_markdown_content(report_content)
            payload = build_payload(
                efficacy_questionnaire(),
                meta,
                content,
                Namespace(
                    product=None,
                    region=None,
                    time=None,
                    attachment_name=None,
                    survey_period=None,
                    sample_size=None,
                    valid_count=None,
                    disclaimer_unit=None,
                ),
            )

        invalid_cases = [
            ("single preface", {"preface": ["仅有一段，内容虽然提到北京市患者调研和产品价值，但整体仍明显过短，无法满足模板化前言要求。"]}, "Preface must contain exactly 2 paragraphs"),
            ("single background", {"project_background": ["仅有一段背景描述，虽然提到北京市和调研必要性，但未按两段结构展开，故应直接失败。"]}, "Project background must contain exactly 2 paragraphs"),
            ("missing region", {"preface": payload["preface"][:], "project_background": [p.replace("北京市", "该地区") for p in payload["project_background"]]}, "Project background must mention the region"),
            ("duplicate sections", {"project_background": payload["preface"][:2]}, "Project background must not substantially repeat the preface"),
        ]

        for _, patch, message in invalid_cases:
            bad_payload = dict(payload)
            bad_payload.update(patch)
            with self.assertRaisesRegex(ValueError, message):
                validate_payload(bad_payload)

    def test_validate_payload_rejects_invalid_overview_chart_types_or_values(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            report_content = Path(temp_dir) / "content.md"
            report_content.write_text(sample_markdown(), encoding="utf-8")
            meta, content = parse_markdown_content(report_content)
            payload = build_payload(
                efficacy_questionnaire(),
                meta,
                content,
                Namespace(
                    product=None,
                    region=None,
                    time=None,
                    attachment_name=None,
                    survey_period=None,
                    sample_size=None,
                    valid_count=None,
                    disclaimer_unit=None,
                ),
            )

        payload["result_analysis"]["overview_charts"][1]["chart_type"] = "pie"
        with self.assertRaisesRegex(ValueError, "must be bar"):
            validate_payload(payload)

        payload["result_analysis"]["overview_charts"][1]["chart_type"] = "bar"
        payload["result_analysis"]["overview_charts"][1]["render_mode"] = "office"
        with self.assertRaisesRegex(ValueError, "must use image render mode"):
            validate_payload(payload)

        payload["result_analysis"]["overview_charts"][1]["render_mode"] = "image"
        payload["result_analysis"]["overview_charts"][0]["render_mode"] = "office"
        with self.assertRaisesRegex(ValueError, "must use image render mode"):
            validate_payload(payload)

        payload["result_analysis"]["overview_charts"][0]["render_mode"] = "image"
        payload["result_analysis"]["overview_charts"][1]["values"] = [1.5, 2, 3]
        with self.assertRaisesRegex(ValueError, "integer question counts"):
            validate_payload(payload)

    def test_format_survey_period_display(self) -> None:
        self.assertEqual(
            format_survey_period_display("2025年10月01日——2025年10月31日"),
            "2025年10月01日-10月31日",
        )
        self.assertEqual(
            format_survey_period_display("2025年10月01日——2025年11月30日"),
            "2025年10月01日-11月30日",
        )
        self.assertEqual(
            format_survey_period_display("2024年12月01日——2025年01月15日"),
            "2024年12月01日-2025年01月15日",
        )
        self.assertEqual(
            format_survey_period_display("2025年10月01日——2025年10月15日"),
            "2025年10月01日-10月15日",
        )

    def test_validate_payload_rejects_service_unit_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            report_content = Path(temp_dir) / "content.md"
            report_content.write_text(sample_markdown(), encoding="utf-8")
            meta, content = parse_markdown_content(report_content)
            payload = build_payload(
                efficacy_questionnaire(),
                meta,
                content,
                Namespace(
                    product=None,
                    region=None,
                    time=None,
                    attachment_name=None,
                    survey_period=None,
                    sample_size=None,
                    valid_count=None,
                    disclaimer_unit=None,
                ),
            )
        payload["service"]["unit"] = "甲方A"
        payload["disclaimer"]["unit"] = "乙方B"
        with self.assertRaisesRegex(ValueError, "Service unit and disclaimer unit must be identical"):
            validate_payload(payload)

    def test_validate_payload_accepts_matching_service_unit(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            report_content = Path(temp_dir) / "content.md"
            report_content.write_text(sample_markdown(), encoding="utf-8")
            meta, content = parse_markdown_content(report_content)
            payload = build_payload(
                efficacy_questionnaire(),
                meta,
                content,
                Namespace(
                    product=None,
                    region=None,
                    time=None,
                    attachment_name=None,
                    survey_period=None,
                    sample_size=None,
                    valid_count=None,
                    disclaimer_unit=None,
                ),
            )
        payload["service"]["unit"] = "北京玖麟空科技有限公司"
        payload["disclaimer"]["unit"] = "北京玖麟空科技有限公司"
        validate_payload(payload)

    def test_final_validator_rejects_leaked_none_values(self) -> None:
        from scripts.final_validate_docx import _validate_no_leaked_none_values
        with self.assertRaises(FinalValidationError):
            _validate_no_leaked_none_values(["样本数量：None份"])
        with self.assertRaises(FinalValidationError):
            _validate_no_leaked_none_values(["发现nan个问题"])
        with self.assertRaises(FinalValidationError):
            _validate_no_leaked_none_values(["测试null值"])
        _validate_no_leaked_none_values(["正常文本"])

    def test_final_validator_rejects_survey_period_raw_format(self) -> None:
        from scripts.final_validate_docx import _validate_survey_period_display_format
        payload = {"meta": {"survey_period_display": "2025年10月01日-10月31日"}}
        _validate_survey_period_display_format(
            ["调研时间：2025年10月01日-10月31日"], payload
        )
        with self.assertRaises(FinalValidationError):
            _validate_survey_period_display_format(
                ["调研时间：2025年10月01日——2025年10月31日"], payload
            )

    def test_final_validator_rejects_unreplaced_project_name(self) -> None:
        from scripts.final_validate_docx import _validate_service_provider_consistency
        payload = {"service": {"unit": "某公司"}, "disclaimer": {"unit": "某公司"}}
        with self.assertRaises(FinalValidationError):
            _validate_service_provider_consistency(
                ["服务商：项目名称"], payload
            )
        _validate_service_provider_consistency(
            ["服务商：某公司"], payload
        )


    def test_final_validator_rejects_wrong_51_text_chart_order(self) -> None:
        from scripts.final_validate_docx import _validate_51_text_chart_order
        with tempfile.TemporaryDirectory() as temp_dir:
            report_content = Path(temp_dir) / "content.md"
            report_content.write_text(sample_markdown(), encoding="utf-8")
            meta, content = parse_markdown_content(report_content)
            payload = build_payload(
                efficacy_questionnaire(),
                meta,
                content,
                Namespace(
                    product=None,
                    region=None,
                    time=None,
                    attachment_name=None,
                    survey_period=None,
                    sample_size=None,
                    valid_count=None,
                    disclaimer_unit=None,
                ),
            )
            output_docx = Path(temp_dir) / "rendered.docx"
            TemplateRenderer(Path(payload["meta"]["template_doc"]), payload).render(output_docx)

            good_docx = output_docx
            validate_docx(good_docx, payload)

            wrong_order_docx = Path(temp_dir) / "wrong_order.docx"
            with ZipFile(good_docx) as src_zip, ZipFile(wrong_order_docx, "w") as dst_zip:
                for item in src_zip.infolist():
                    data = src_zip.read(item.filename)
                    if item.filename == "word/document.xml":
                        root = ET.fromstring(data)
                        ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
                              "c": "http://schemas.openxmlformats.org/drawingml/2006/chart",
                              "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"}
                        paragraphs = root.findall(".//w:p", ns)
                        texts = ["".join(node.text or "" for node in p.findall(".//w:t", ns)).strip() for p in paragraphs]
                        start_idx = next((i for i, t in enumerate(texts) if t == "5.1问卷重点问题分析"), None)
                        end_idx = next((i for i, t in enumerate(texts) if t == "5.2调研结果总结"), None)
                        if start_idx is not None and end_idx is not None:
                            chart_paragraphs = []
                            text_paragraphs = []
                            for i in range(start_idx + 1, end_idx):
                                p = paragraphs[i]
                                if p.findall(".//c:chart", {"c": "http://schemas.openxmlformats.org/drawingml/2006/chart"}):
                                    chart_paragraphs.append((i, p))
                                else:
                                    text_in_p = "".join(node.text or "" for node in p.findall(".//w:t", ns)).strip()
                                    if text_in_p and not p.findall(".//w:drawing", ns):
                                        text_paragraphs.append((i, p))
                            if len(chart_paragraphs) >= 2 and len(text_paragraphs) >= 2:
                                chart1_idx = chart_paragraphs[0][0]
                                chart2_idx = chart_paragraphs[1][0]
                                text2_idx = text_paragraphs[1][0]
                                body = root.find("w:body", ns)
                                body_children = list(body)
                                chart1_elem = chart_paragraphs[0][1]
                                chart2_elem = chart_paragraphs[1][1]
                                text2_elem = text_paragraphs[1][1]
                                if text2_idx < chart2_idx:
                                    text2_pos = list(body).index(text2_elem)
                                    chart2_pos = list(body).index(chart2_elem)
                                    body.remove(text2_elem)
                                    body.insert(chart2_pos, text2_elem)
                        data = ET.tostring(root, encoding="utf-8", xml_declaration=True)
                    dst_zip.writestr(item, data)

            with self.assertRaisesRegex(FinalValidationError, "text/chart order"):
                _validate_51_text_chart_order(wrong_order_docx, payload)


class PipelineEntrypointTest(unittest.TestCase):
    """Cover Task 1 plumbing: phase timer + fail-fast final validation.

    These tests exercise the two small primitives extracted from
    ``run_report_pipeline.main`` rather than re-running the full pipeline,
    which would be expensive and largely re-test other modules.
    """

    def test_phase_names_match_documented_order(self) -> None:
        from scripts.run_report_pipeline import PHASE_NAMES

        # The skill spec requires this exact ordered set so that
        # downstream perf tooling can rely on a stable schema.
        # ai_content_generation and local_retry are optional phases
        # recorded only when parallel/retry is used by external orchestration.
        self.assertEqual(
            PHASE_NAMES,
            (
                "parse_questionnaire",
                "preflight_content",
                "ai_content_generation",
                "build_payload",
                "build_structured_content",
                "template_preflight",
                "render_docx",
                "local_retry",
                "final_validate_docx",
                "total",
            ),
        )

    def test_phase_timer_records_each_phase_independently(self) -> None:
        from scripts.run_report_pipeline import PhaseTimer

        timer = PhaseTimer()
        with timer.phase("parse_questionnaire"):
            pass
        with timer.phase("render_docx"):
            pass
        timings = timer.as_dict()
        self.assertIn("parse_questionnaire", timings)
        self.assertIn("render_docx", timings)
        for value in timings.values():
            self.assertIsInstance(value, float)
            self.assertGreaterEqual(value, 0.0)

    def test_phase_timer_rejects_unknown_phase_name(self) -> None:
        from scripts.run_report_pipeline import PhaseTimer

        timer = PhaseTimer()
        with self.assertRaises(ValueError):
            with timer.phase("not_a_phase"):
                pass

    def test_finalize_with_validation_passthrough_on_success(self) -> None:
        from scripts.run_report_pipeline import finalize_with_validation

        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            output_docx = run_dir / "report.docx"
            output_docx.write_bytes(b"fake docx bytes")

            calls: list[tuple[Path, dict]] = []

            def fake_validate(path: Path, payload: dict) -> None:
                calls.append((path, payload))

            from scripts import run_report_pipeline as pipeline

            original = pipeline.validate_docx
            pipeline.validate_docx = fake_validate  # type: ignore[assignment]
            try:
                finalize_with_validation(output_docx, {"meta": {}}, run_dir)
            finally:
                pipeline.validate_docx = original  # type: ignore[assignment]

            self.assertEqual(len(calls), 1)
            self.assertTrue(output_docx.exists(), "successful validation must keep the docx")
            self.assertFalse((run_dir / "final_validation_error.json").exists())

    def test_finalize_with_validation_removes_docx_on_failure(self) -> None:
        from scripts.run_report_pipeline import (
            finalize_with_validation,
            PipelineFinalValidationError,
        )

        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            output_docx = run_dir / "report.docx"
            output_docx.write_bytes(b"fake docx bytes")

            def boom(path: Path, payload: dict) -> None:
                raise FinalValidationError("synthetic validation failure")

            from scripts import run_report_pipeline as pipeline

            original = pipeline.validate_docx
            pipeline.validate_docx = boom  # type: ignore[assignment]
            try:
                with self.assertRaises(PipelineFinalValidationError) as ctx:
                    finalize_with_validation(output_docx, {"meta": {}}, run_dir)
            finally:
                pipeline.validate_docx = original  # type: ignore[assignment]

            self.assertEqual(ctx.exception.run_dir, run_dir)
            self.assertIn("synthetic validation failure", str(ctx.exception))
            self.assertFalse(
                output_docx.exists(),
                "fail-fast must remove the docx so it is not delivered",
            )

            error_path = run_dir / "final_validation_error.json"
            self.assertTrue(error_path.exists())
            payload = json.loads(error_path.read_text(encoding="utf-8"))
            self.assertIn("synthetic validation failure", payload["error"])
            self.assertEqual(Path(payload["run_dir"]).resolve(), run_dir.resolve())

    def test_template_preflight_failure_is_written_and_raised_before_render(self) -> None:
        from scripts.run_report_pipeline import run_template_preflight
        from scripts.template_preflight import TemplatePreflightError

        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            with self.assertRaises(TemplatePreflightError):
                run_template_preflight({"meta": {}}, run_dir)
            result_path = run_dir / "template_preflight.json"
            self.assertTrue(result_path.exists())
            result = json.loads(result_path.read_text(encoding="utf-8"))
            self.assertEqual(result["mode"], "fail")
            self.assertEqual(result["status"], "error")


class TemplateContractTest(unittest.TestCase):
    """Cover Task 2: scripts/template_contract.py manifest loader."""

    def _write(self, root: Path, name: str, body: dict) -> Path:
        manifest_dir = root / name
        manifest_dir.mkdir(parents=True)
        # Drop a fake docx alongside so template_file resolves successfully.
        (manifest_dir / "template.docx").write_bytes(b"fake docx")
        manifest_path = manifest_dir / "manifest.json"
        manifest_path.write_text(json.dumps(body, ensure_ascii=False, indent=2), encoding="utf-8")
        return manifest_path

    def _valid_body(self) -> dict:
        return {
            "schema_version": 1,
            "template_id": "test-v1",
            "template_type": "patient-questionnaire-report",
            "template_file": "template.docx",
            "renderer": "scripts.render_from_template:TemplateRenderer",
            "required_payload_paths": ["meta.product"],
            "required_singletons": ["field.meta.product"],
            "optional_singletons": ["block.preface"],
            "allowed_chart_modes": {"result_overview_charts": ["image"]},
        }

    def test_loads_bundled_efficacy_manifest(self) -> None:
        from scripts.template_contract import load_manifest

        manifest_path = ROOT / "templates" / "efficacy" / "manifest.json"
        contract = load_manifest(manifest_path)
        self.assertEqual(contract.schema_version, 1)
        self.assertEqual(contract.template_id, "efficacy-v1")
        self.assertEqual(contract.template_type, "patient-questionnaire-report")
        # template_file points at templates/efficacy-report-template.docx
        self.assertEqual(
            contract.template_path,
            (ROOT / "templates" / "efficacy-report-template.docx").resolve(),
        )
        self.assertIn("meta.product", contract.required_payload_paths)
        self.assertEqual(
            contract.allowed_chart_modes["result_analysis.overview_charts"],
            ("image",),
        )
        self.assertIn("word/charts/chart1.xml", contract.required_parts)

    def test_rejects_missing_required_field(self) -> None:
        from scripts.template_contract import load_manifest, ContractError

        with tempfile.TemporaryDirectory() as tmp:
            body = self._valid_body()
            del body["renderer"]
            manifest_path = self._write(Path(tmp), "broken", body)
            with self.assertRaises(ContractError) as ctx:
                load_manifest(manifest_path)
            self.assertEqual(ctx.exception.code, "INVALID_MANIFEST")
            self.assertIn("renderer", str(ctx.exception))

    def test_rejects_unsupported_schema_version(self) -> None:
        from scripts.template_contract import load_manifest, ContractError

        with tempfile.TemporaryDirectory() as tmp:
            body = self._valid_body()
            body["schema_version"] = 99
            manifest_path = self._write(Path(tmp), "future", body)
            with self.assertRaises(ContractError) as ctx:
                load_manifest(manifest_path)
            self.assertEqual(ctx.exception.code, "UNSUPPORTED_SCHEMA_VERSION")

    def test_rejects_unknown_template_type(self) -> None:
        from scripts.template_contract import load_manifest, ContractError

        with tempfile.TemporaryDirectory() as tmp:
            body = self._valid_body()
            body["template_type"] = "marketing-flyer"
            manifest_path = self._write(Path(tmp), "wrong-type", body)
            with self.assertRaises(ContractError) as ctx:
                load_manifest(manifest_path)
            self.assertEqual(ctx.exception.code, "INVALID_TEMPLATE_TYPE")

    def test_rejects_missing_template_file(self) -> None:
        from scripts.template_contract import load_manifest, ContractError

        with tempfile.TemporaryDirectory() as tmp:
            body = self._valid_body()
            body["template_file"] = "does-not-exist.docx"
            # write manifest manually so we don't drop a template.docx.
            manifest_dir = Path(tmp) / "missing"
            manifest_dir.mkdir()
            manifest_path = manifest_dir / "manifest.json"
            manifest_path.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")
            with self.assertRaises(ContractError) as ctx:
                load_manifest(manifest_path)
            self.assertEqual(ctx.exception.code, "TEMPLATE_NOT_FOUND")

    def test_rejects_path_escape(self) -> None:
        from scripts.template_contract import load_manifest, ContractError

        with tempfile.TemporaryDirectory() as tmp:
            templates_root = Path(tmp) / "templates"
            templates_root.mkdir()
            manifest_dir = templates_root / "evil"
            manifest_dir.mkdir()
            manifest_path = manifest_dir / "manifest.json"
            body = self._valid_body()
            body["template_file"] = "../../etc/passwd"
            manifest_path.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")
            with self.assertRaises(ContractError) as ctx:
                load_manifest(manifest_path)
            self.assertEqual(ctx.exception.code, "PATH_ESCAPE")

    def test_rejects_singleton_overlap(self) -> None:
        from scripts.template_contract import load_manifest, ContractError

        with tempfile.TemporaryDirectory() as tmp:
            body = self._valid_body()
            body["required_singletons"] = ["field.meta.product"]
            body["optional_singletons"] = ["field.meta.product"]
            manifest_path = self._write(Path(tmp), "overlap", body)
            with self.assertRaises(ContractError) as ctx:
                load_manifest(manifest_path)
            self.assertEqual(ctx.exception.code, "INVALID_MANIFEST")
            self.assertIn("both required and optional", str(ctx.exception))


class TemplatePreflightTest(unittest.TestCase):
    """Cover Task 3: scripts/template_preflight.py.

    The bundled efficacy template currently has no placeholders inserted yet
    (Tasks 5-8 will add them), so the manifest's required_singletons list is
    empty. These tests exercise the loader on a synthetic template + manifest
    so we can assert each error code without coupling to template state in
    flux.
    """

    def _make_manifest_with_template(
        self,
        tmp: Path,
        body_text: str,
        manifest_overrides: dict | None = None,
    ) -> tuple[Path, Path]:
        """Build a tiny docx that contains ``body_text`` in document.xml and
        write a manifest pointing at it. Returns ``(manifest_path, docx_path)``.
        """
        from zipfile import ZipFile, ZIP_DEFLATED

        tpl_dir = tmp / "tpl"
        tpl_dir.mkdir(parents=True)
        docx_path = tpl_dir / "tiny.docx"

        # Minimal valid docx: [Content_Types], _rels/.rels, word/document.xml.
        content_types = (
            "<?xml version='1.0' encoding='UTF-8' standalone='yes'?>"
            "<Types xmlns='http://schemas.openxmlformats.org/package/2006/content-types'>"
            "<Default Extension='rels' ContentType='application/vnd.openxmlformats-package.relationships+xml'/>"
            "<Default Extension='xml' ContentType='application/xml'/>"
            "<Override PartName='/word/document.xml' ContentType='application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml'/>"
            "</Types>"
        )
        rels = (
            "<?xml version='1.0' encoding='UTF-8' standalone='yes'?>"
            "<Relationships xmlns='http://schemas.openxmlformats.org/package/2006/relationships'>"
            "<Relationship Id='rId1' Type='http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument' Target='word/document.xml'/>"
            "</Relationships>"
        )
        document_xml = (
            "<?xml version='1.0' encoding='UTF-8' standalone='yes'?>"
            "<w:document xmlns:w='http://schemas.openxmlformats.org/wordprocessingml/2006/main'>"
            "<w:body>" + body_text + "</w:body></w:document>"
        )
        with ZipFile(docx_path, "w", ZIP_DEFLATED) as zf:
            zf.writestr("[Content_Types].xml", content_types)
            zf.writestr("_rels/.rels", rels)
            zf.writestr("word/document.xml", document_xml)

        body = {
            "schema_version": 1,
            "template_id": "tiny-v1",
            "template_type": "patient-questionnaire-report",
            "template_file": "tiny.docx",
            "renderer": "scripts.render_from_template:TemplateRenderer",
            "required_payload_paths": ["meta.product"],
            "required_singletons": [],
            "optional_singletons": [],
            "allowed_chart_modes": {},
        }
        if manifest_overrides:
            body.update(manifest_overrides)
        manifest_path = tpl_dir / "manifest.json"
        manifest_path.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")
        return manifest_path, docx_path

    def test_preflight_passes_when_payload_satisfies_contract(self) -> None:
        from scripts.template_contract import load_manifest
        from scripts.template_preflight import preflight_template

        with tempfile.TemporaryDirectory() as tmp:
            body = "<w:p><w:r><w:t>plain template body</w:t></w:r></w:p>"
            manifest_path, _ = self._make_manifest_with_template(Path(tmp), body)
            contract = load_manifest(manifest_path)
            payload = {"meta": {"product": "心达康"}}
            result = preflight_template(contract, payload, mode="warning")
            self.assertEqual(result["status"], "ok")
            self.assertEqual(result["errors"], [])

    def test_preflight_flags_missing_payload_path(self) -> None:
        from scripts.template_contract import load_manifest
        from scripts.template_preflight import preflight_template

        with tempfile.TemporaryDirectory() as tmp:
            manifest_path, _ = self._make_manifest_with_template(
                Path(tmp), "<w:p/>",
                manifest_overrides={"required_payload_paths": ["meta.region"]},
            )
            contract = load_manifest(manifest_path)
            payload = {"meta": {"product": "X"}}
            result = preflight_template(contract, payload, mode="warning")
            codes = {err["code"] for err in result["errors"]}
            self.assertIn("MISSING_PAYLOAD_PATH", codes)

    def test_preflight_flags_invalid_payload_type_when_value_is_null(self) -> None:
        from scripts.template_contract import load_manifest
        from scripts.template_preflight import preflight_template

        with tempfile.TemporaryDirectory() as tmp:
            manifest_path, _ = self._make_manifest_with_template(
                Path(tmp), "<w:p/>",
                manifest_overrides={"required_payload_paths": ["meta.product"]},
            )
            contract = load_manifest(manifest_path)
            payload = {"meta": {"product": None}}
            result = preflight_template(contract, payload, mode="warning")
            codes = {err["code"] for err in result["errors"]}
            self.assertIn("INVALID_PAYLOAD_TYPE", codes)

    def test_preflight_flags_missing_required_singleton(self) -> None:
        from scripts.template_contract import load_manifest
        from scripts.template_preflight import preflight_template

        with tempfile.TemporaryDirectory() as tmp:
            body = "<w:p><w:r><w:t>only literal text</w:t></w:r></w:p>"
            manifest_path, _ = self._make_manifest_with_template(
                Path(tmp), body,
                manifest_overrides={
                    "required_payload_paths": [],
                    "required_singletons": ["{{field.meta.product}}"],
                },
            )
            contract = load_manifest(manifest_path)
            result = preflight_template(contract, {}, mode="warning")
            codes = {err["code"] for err in result["errors"]}
            self.assertIn("MISSING_PLACEHOLDER", codes)

    def test_preflight_detects_placeholder_split_across_runs(self) -> None:
        from scripts.template_contract import load_manifest
        from scripts.template_preflight import preflight_template

        with tempfile.TemporaryDirectory() as tmp:
            # Word frequently splits a single ``{{field.meta.product}}`` token
            # across multiple ``w:r``/``w:t`` runs. Preflight must still detect
            # it after stripping XML tags.
            body = (
                "<w:p>"
                "<w:r><w:t>{{fie</w:t></w:r>"
                "<w:r><w:t>ld.meta.</w:t></w:r>"
                "<w:r><w:t>product}}</w:t></w:r>"
                "</w:p>"
            )
            manifest_path, _ = self._make_manifest_with_template(
                Path(tmp), body,
                manifest_overrides={
                    "required_payload_paths": [],
                    "required_singletons": ["{{field.meta.product}}"],
                },
            )
            contract = load_manifest(manifest_path)
            result = preflight_template(contract, {}, mode="warning")
            codes = {err["code"] for err in result["errors"]}
            self.assertNotIn("MISSING_PLACEHOLDER", codes)

    def test_preflight_flags_duplicate_singleton(self) -> None:
        from scripts.template_contract import load_manifest
        from scripts.template_preflight import preflight_template

        with tempfile.TemporaryDirectory() as tmp:
            body = (
                "<w:p><w:r><w:t>{{field.meta.product}}</w:t></w:r></w:p>"
                "<w:p><w:r><w:t>{{field.meta.product}}</w:t></w:r></w:p>"
            )
            manifest_path, _ = self._make_manifest_with_template(
                Path(tmp), body,
                manifest_overrides={
                    "required_payload_paths": [],
                    "required_singletons": ["{{field.meta.product}}"],
                },
            )
            contract = load_manifest(manifest_path)
            result = preflight_template(contract, {}, mode="warning")
            codes = {err["code"] for err in result["errors"]}
            self.assertIn("DUPLICATE_SINGLETON", codes)

    def test_preflight_flags_invalid_placeholder_kind(self) -> None:
        from scripts.template_contract import load_manifest
        from scripts.template_preflight import preflight_template

        with tempfile.TemporaryDirectory() as tmp:
            body = "<w:p><w:r><w:t>{{unknown.kind}}</w:t></w:r></w:p>"
            manifest_path, _ = self._make_manifest_with_template(
                Path(tmp), body,
                manifest_overrides={"required_payload_paths": []},
            )
            contract = load_manifest(manifest_path)
            result = preflight_template(contract, {}, mode="warning")
            codes = {err["code"] for err in result["errors"]}
            self.assertIn("INVALID_PLACEHOLDER", codes)

    def test_preflight_flags_invalid_chart_mode(self) -> None:
        from scripts.template_contract import load_manifest
        from scripts.template_preflight import preflight_template

        with tempfile.TemporaryDirectory() as tmp:
            manifest_path, _ = self._make_manifest_with_template(
                Path(tmp), "<w:p/>",
                manifest_overrides={
                    "required_payload_paths": [],
                    "allowed_chart_modes": {"result_overview_charts": ["image"]},
                },
            )
            contract = load_manifest(manifest_path)
            payload = {
                "result_overview_charts": [
                    {"render_mode": "office"},
                    {"render_mode": "image"},
                ],
            }
            result = preflight_template(contract, payload, mode="warning")
            codes = {err["code"] for err in result["errors"]}
            self.assertIn("INVALID_CHART_MODE", codes)

    def test_preflight_fail_mode_raises(self) -> None:
        from scripts.template_contract import load_manifest
        from scripts.template_preflight import (
            preflight_template,
            TemplatePreflightError,
        )

        with tempfile.TemporaryDirectory() as tmp:
            manifest_path, _ = self._make_manifest_with_template(
                Path(tmp), "<w:p/>",
                manifest_overrides={"required_payload_paths": ["meta.product"]},
            )
            contract = load_manifest(manifest_path)
            with self.assertRaises(TemplatePreflightError) as ctx:
                preflight_template(contract, {}, mode="fail")
            self.assertEqual(ctx.exception.errors[0]["code"], "MISSING_PAYLOAD_PATH")

    def test_preflight_flags_payload_template_type_mismatch(self) -> None:
        from scripts.template_contract import load_manifest
        from scripts.template_preflight import preflight_template

        with tempfile.TemporaryDirectory() as tmp:
            manifest_path, _ = self._make_manifest_with_template(
                Path(tmp),
                "<w:p/>",
                manifest_overrides={
                    "required_payload_paths": [],
                    "payload_template_types": ["用药体验与疗效反馈"],
                },
            )
            result = preflight_template(
                load_manifest(manifest_path),
                {"meta": {"template_type": "依从性与用药习惯"}},
                mode="warning",
            )
            self.assertIn(
                "TEMPLATE_TYPE_MISMATCH",
                {error["code"] for error in result["errors"]},
            )

    def test_preflight_flags_declared_payload_type(self) -> None:
        from scripts.template_contract import load_manifest
        from scripts.template_preflight import preflight_template

        with tempfile.TemporaryDirectory() as tmp:
            manifest_path, _ = self._make_manifest_with_template(
                Path(tmp),
                "<w:p/>",
                manifest_overrides={
                    "required_payload_paths": ["items"],
                    "payload_path_types": {"items": "list"},
                },
            )
            result = preflight_template(
                load_manifest(manifest_path),
                {"items": "not-a-list"},
                mode="warning",
            )
            self.assertIn(
                "INVALID_PAYLOAD_TYPE",
                {error["code"] for error in result["errors"]},
            )

    def test_preflight_flags_missing_required_ooxml_part(self) -> None:
        from scripts.template_contract import load_manifest
        from scripts.template_preflight import preflight_template

        with tempfile.TemporaryDirectory() as tmp:
            manifest_path, _ = self._make_manifest_with_template(
                Path(tmp),
                "<w:p/>",
                manifest_overrides={
                    "required_payload_paths": [],
                    "required_parts": ["word/charts/chart1.xml"],
                },
            )
            result = preflight_template(load_manifest(manifest_path), {}, mode="warning")
            self.assertIn(
                "MISSING_CHART_PART",
                {error["code"] for error in result["errors"]},
            )

    def test_preflight_runs_against_bundled_efficacy_manifest(self) -> None:
        """The shipped efficacy manifest should preflight clean against a
        minimally-populated payload while the migration is still in flight."""
        from scripts.template_contract import load_manifest
        from scripts.template_preflight import preflight_template

        manifest_path = ROOT / "templates" / "efficacy" / "manifest.json"
        contract = load_manifest(manifest_path)
        payload = {
            "meta": {
                "product": "测试产品",
                "region": "测试地区",
                "template_doc": str(contract.template_path),
                "template_type": "用药体验与疗效反馈",
                "survey_period_display": "2026年01月01日-01月31日",
                "sample_size": 100,
            },
            "header_text": "测试报告",
            "report_title": "测试报告",
            "service": {
                "unit": "测试服务商",
                "date": "2026-01-01",
            },
            "preface": ["p1", "p2"],
            "project_background": ["b1", "b2"],
            "project_execution": {"lines": ["line"]},
            "questionnaire_note": {
                "intro": "intro",
                "items": ["item"],
                "closing": "closing",
            },
            "result_analysis": {
                "intro": ["intro"],
                "overview_charts": [
                    {"render_mode": "image"},
                    {"render_mode": "image"},
                ],
                "sections": [{"subtopics": ["item"]}],
            },
            "summary": {
                "overall_analysis": ["overall"],
                "recommendations": ["recommendation"],
                "key_issue_items": [{"paragraph": "key issue"}],
            },
            "attachments": {
                "attachment1_name": "测试问卷",
                "attachment1_questions": [{"question": "q"}],
                "attachment2_name": "问卷调查明细表",
            },
            "disclaimer": {"items": ["item"]},
        }
        result = preflight_template(contract, payload, mode="warning")
        # The bundled template contains Task 5 fields plus Task 6 block
        # singletons and must preflight clean for a complete minimal payload.
        self.assertEqual(result["status"], "ok", msg=result)
        self.assertEqual(result["metrics"]["distinct_placeholders"], 24)


class TemplateEngineTest(unittest.TestCase):
    """Cover Task 4: scripts/template_engine.py cross-run replacement."""

    W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"

    def _p_from_xml(self, body_xml: str):
        """Parse a fragment such as ``<w:p>...</w:p>`` into an lxml element.

        We use lxml here (not stdlib ElementTree) because the production
        primitives append OxmlElement instances which are lxml-based; mixing
        the two element trees raises TypeError when the engine inserts a
        new ``w:t`` into a stdlib parent.
        """
        from lxml import etree

        wrapped = (
            f"<w:document xmlns:w='{self.W}' xmlns:a='http://schemas.openxmlformats.org/drawingml/2006/main' xmlns:wp='http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing'>"
            f"<w:body>{body_xml}</w:body></w:document>"
        )
        root = etree.fromstring(wrapped.encode("utf-8"))
        body = root.find(f"{{{self.W}}}body")
        return body[0]

    def _text_of(self, p_element) -> str:
        return "".join(
            (t.text or "")
            for t in p_element.findall(f".//{{{self.W}}}t")
        )

    def test_get_paragraph_text_concatenates_runs(self) -> None:
        from scripts.template_engine import get_paragraph_text

        p = self._p_from_xml(
            "<w:p>"
            "<w:r><w:t>Hello </w:t></w:r>"
            "<w:r><w:t>world</w:t></w:r>"
            "</w:p>"
        )
        self.assertEqual(get_paragraph_text(p), "Hello world")

    def test_replace_text_across_runs_handles_split_placeholder(self) -> None:
        from scripts.template_engine import replace_text_across_runs

        p = self._p_from_xml(
            "<w:p>"
            "<w:r><w:t>{{fie</w:t></w:r>"
            "<w:r><w:t>ld.meta.</w:t></w:r>"
            "<w:r><w:t>product}}</w:t></w:r>"
            "</w:p>"
        )
        replaced = replace_text_across_runs(p, "{{field.meta.product}}", "心达康")
        self.assertTrue(replaced)
        self.assertEqual(self._text_of(p), "心达康")

    def test_replace_text_across_runs_preserves_first_run_style(self) -> None:
        from scripts.template_engine import replace_text_across_runs

        p = self._p_from_xml(
            "<w:p>"
            "<w:r><w:rPr><w:b/></w:rPr><w:t>{{fie</w:t></w:r>"
            "<w:r><w:t>ld.meta.product}}</w:t></w:r>"
            "</w:p>"
        )
        replace_text_across_runs(p, "{{field.meta.product}}", "心达康")
        first_run = p.findall(f"{{{self.W}}}r")[0]
        rpr = first_run.find(f"{{{self.W}}}rPr")
        self.assertIsNotNone(rpr, "first run rPr must survive replacement")
        self.assertIsNotNone(rpr.find(f"{{{self.W}}}b"), "bold must survive replacement")

    def test_replace_text_across_runs_returns_false_when_token_absent(self) -> None:
        from scripts.template_engine import replace_text_across_runs

        p = self._p_from_xml("<w:p><w:r><w:t>plain text</w:t></w:r></w:p>")
        self.assertFalse(replace_text_across_runs(p, "{{missing}}", "x"))
        self.assertEqual(self._text_of(p), "plain text")

    def test_safe_replace_in_paragraph_keeps_drawing_intact(self) -> None:
        from scripts.template_engine import safe_replace_in_paragraph, paragraph_has_drawing

        p = self._p_from_xml(
            "<w:p>"
            "<w:r><w:t>before {{token}} after</w:t></w:r>"
            "<w:r><w:drawing><wp:inline xmlns:wp='http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing'/></w:drawing></w:r>"
            "</w:p>"
        )
        self.assertTrue(paragraph_has_drawing(p))
        safe_replace_in_paragraph(p, "{{token}}", "REPLACED")
        # Drawing element must still be present.
        drawings = p.findall(f".//{{{self.W}}}drawing")
        self.assertEqual(len(drawings), 1, "drawing element must survive replacement")
        # Replacement must have happened in the text run.
        text_runs = [
            r for r in p.findall(f"{{{self.W}}}r")
            if r.find(f"{{{self.W}}}drawing") is None
        ]
        joined = "".join(
            (t.text or "")
            for r in text_runs
            for t in r.findall(f"{{{self.W}}}t")
        )
        self.assertIn("REPLACED", joined)
        self.assertNotIn("{{token}}", joined)

    def test_safe_replace_in_paragraph_falls_back_to_simple_when_no_drawing(self) -> None:
        from scripts.template_engine import safe_replace_in_paragraph

        p = self._p_from_xml(
            "<w:p>"
            "<w:r><w:t>before {{token}} </w:t></w:r>"
            "<w:r><w:t>after</w:t></w:r>"
            "</w:p>"
        )
        safe_replace_in_paragraph(p, "{{token}}", "REPLACED")
        self.assertEqual(self._text_of(p), "before REPLACED after")

    def test_overwrite_paragraph_text_preserves_first_run_style(self) -> None:
        from scripts.template_engine import overwrite_paragraph_text_preserve_run_style

        p = self._p_from_xml(
            "<w:p>"
            "<w:r><w:rPr><w:b/></w:rPr><w:t>old text</w:t></w:r>"
            "<w:r><w:t>more old</w:t></w:r>"
            "</w:p>"
        )
        overwrite_paragraph_text_preserve_run_style(p, "fresh content")
        self.assertEqual(self._text_of(p), "fresh content")
        rpr = p.findall(f"{{{self.W}}}r")[0].find(f"{{{self.W}}}rPr")
        self.assertIsNotNone(rpr.find(f"{{{self.W}}}b"))

    def test_set_run_text_creates_t_when_missing(self) -> None:
        from scripts.template_engine import set_run_text

        p = self._p_from_xml("<w:p><w:r><w:rPr/></w:r></w:p>")
        run = p.find(f"{{{self.W}}}r")
        set_run_text(run, "injected")
        ts = run.findall(f"{{{self.W}}}t")
        self.assertEqual(len(ts), 1)
        self.assertEqual(ts[0].text, "injected")
        self.assertEqual(ts[0].get(f"{{http://www.w3.org/XML/1998/namespace}}space"), "preserve")

    def test_replace_in_paragraph_with_no_drawing_table_cell_pattern(self) -> None:
        """Multiple placeholders in one paragraph - common in 4.x tables."""
        from scripts.template_engine import replace_text_across_runs

        p = self._p_from_xml(
            "<w:p>"
            "<w:r><w:t>调研时间：{{field.meta.survey_period}}</w:t></w:r>"
            "</w:p>"
        )
        replace_text_across_runs(p, "{{field.meta.survey_period}}", "2025年11月1日-11月30日")
        self.assertEqual(self._text_of(p), "调研时间：2025年11月1日-11月30日")

    def test_bookmark_body_range_finds_multi_paragraph_boundary(self) -> None:
        from lxml import etree
        from scripts.template_engine import bookmark_body_range

        xml = (
            f"<w:document xmlns:w='{self.W}'><w:body>"
            "<w:p><w:bookmarkStart w:id='41' w:name='tpl_items'/><w:r><w:t>start</w:t></w:r></w:p>"
            "<w:p><w:r><w:t>middle</w:t></w:r></w:p>"
            "<w:p><w:r><w:t>end</w:t></w:r><w:bookmarkEnd w:id='41'/></w:p>"
            "</w:body></w:document>"
        )
        root = etree.fromstring(xml.encode("utf-8"))
        body = root.find(f"{{{self.W}}}body")
        self.assertEqual(bookmark_body_range(body, "tpl_items"), (0, 2))


class FieldPlaceholderTemplateTest(unittest.TestCase):
    """Cover Task 5: the bundled docx now carries six {{field.*}} placeholders.

    These tests assert *both* that the template was modified as expected and
    that the renderer's new ``_apply_field_placeholders`` pass replaces the
    tokens before any legacy substring substitutions run.
    """

    EXPECTED_TOKENS = (
        "{{field.meta.product}}",
        "{{field.meta.region}}",
        "{{field.meta.survey_period_display}}",
        "{{field.meta.sample_size}}",
        "{{field.report_title}}",
        "{{field.header_text}}",
        "{{field.service.unit}}",
        "{{field.service.date}}",
        "{{field.attachments.attachment1_name}}",
        "{{field.attachments.attachment2_name}}",
        "{{field.attachments.attachment2_filename}}",
    )

    def test_bundled_template_contains_all_field_placeholders(self) -> None:
        from scripts.template_preflight import scan_template_placeholders

        template_path = ROOT / "templates" / "efficacy-report-template.docx"
        occurrences = scan_template_placeholders(template_path)
        for token in self.EXPECTED_TOKENS:
            with self.subTest(token=token):
                self.assertIn(token, occurrences,
                              f"{token} not present in {template_path.name}")

    def test_v0_baseline_template_has_no_placeholders(self) -> None:
        """Sanity: the pre-migration fixture is preserved unchanged."""
        from scripts.template_preflight import scan_template_placeholders

        baseline = ROOT / "tests" / "fixtures" / "templates" / "efficacy-report-template-v0.docx"
        occurrences = scan_template_placeholders(baseline)
        self.assertEqual(occurrences, {})

    def test_apply_field_placeholders_replaces_all_tokens(self) -> None:
        from docx.oxml.ns import qn
        from scripts.render_from_template import TemplateRenderer

        template_path = ROOT / "templates" / "efficacy-report-template.docx"
        payload = {
            "meta": {
                "product": "心达康胶囊",
                "region": "湖南省",
                "survey_period_display": "2025年7月1日—7月31日",
                "sample_size": 1234,
            },
            "report_title": "心达康胶囊问卷调研分析报告",
            "header_text": "心达康胶囊问卷调研分析报告",
            "service": {
                "unit": "测试服务商",
                "date": "2026-02-15",
            },
            "attachments": {
                "attachment1_name": "心达康胶囊患者调查问卷",
                "attachment2_name": "问卷调查明细表",
            },
        }
        renderer = TemplateRenderer(template_path, payload)
        replaced = renderer._apply_field_placeholders({
            "field.meta.product": payload["meta"]["product"],
            "field.meta.region": payload["meta"]["region"],
            "field.meta.survey_period_display": payload["meta"]["survey_period_display"],
            "field.meta.sample_size": str(payload["meta"]["sample_size"]),
            "field.report_title": payload["report_title"],
            "field.header_text": payload["header_text"],
            "field.service.unit": payload["service"]["unit"],
            "field.service.date": payload["service"]["date"],
            "field.attachments.attachment1_name": payload["attachments"]["attachment1_name"],
            "field.attachments.attachment2_name": payload["attachments"]["attachment2_name"],
            "field.attachments.attachment2_filename": "明细文件",
        })
        self.assertGreater(replaced, 0, "expected at least one replacement")

        # After the pass no {{field.*}} tokens may remain anywhere in body.
        body_text = "".join(
            (t.text or "")
            for p in renderer.body.iter(qn("w:p"))
            for t in p.findall(".//" + qn("w:t"))
        )
        for token in self.EXPECTED_TOKENS:
            self.assertNotIn(token, body_text, f"{token} leaked after render")
        # And the substituted values should be present.
        self.assertIn("心达康胶囊", body_text)
        self.assertIn("湖南省", body_text)
        self.assertIn("2025年7月1日—7月31日", body_text)
        self.assertIn("1234", body_text)


class BlockPlaceholderTemplateTest(unittest.TestCase):
    """Cover Task 6: fixed narrative blocks use explicit block anchors."""

    EXPECTED_TOKENS = (
        "{{block.preface}}",
        "{{block.project_background}}",
        "{{block.project_execution}}",
        "{{block.questionnaire_note}}",
        "{{block.summary.overall_analysis}}",
        "{{block.summary.recommendations}}",
        "{{block.disclaimer.items}}",
    )

    def test_bundled_template_contains_all_block_placeholders(self) -> None:
        from scripts.template_preflight import scan_template_placeholders

        template_path = ROOT / "templates" / "efficacy-report-template.docx"
        occurrences = scan_template_placeholders(template_path)
        for token in self.EXPECTED_TOKENS:
            with self.subTest(token=token):
                self.assertEqual(
                    len(occurrences.get(token, [])),
                    1,
                    f"{token} must appear exactly once",
                )

    def test_apply_block_placeholder_clones_prototype_and_preserves_style(self) -> None:
        from docx import Document
        from docx.oxml.ns import qn
        from scripts.render_from_template import TemplateRenderer

        with tempfile.TemporaryDirectory() as tmp:
            template_path = Path(tmp) / "block.docx"
            doc = Document()
            prototype = doc.add_paragraph()
            first = prototype.add_run("{{block.")
            first.bold = True
            prototype.add_run("preface}}")
            doc.add_paragraph("after")
            doc.save(template_path)

            renderer = TemplateRenderer(template_path, {})
            count = renderer._apply_block_placeholder(
                "block.preface",
                ["第一段", "第二段", "第三段"],
            )

            self.assertEqual(count, 3)
            texts = [
                "".join(t.text or "" for t in child.findall(".//" + qn("w:t")))
                for child in renderer.body
                if child.tag == qn("w:p")
            ]
            self.assertEqual(texts[:4], ["第一段", "第二段", "第三段", "after"])
            first_run = renderer.body[0].find(qn("w:r"))
            self.assertIsNotNone(first_run.find(qn("w:rPr") + "/" + qn("w:b")))


class RepeatPlaceholderTemplateTest(unittest.TestCase):
    """Cover Task 7: attachment and 5.1 repeats have explicit bookmarks."""

    EXPECTED = {
        "{{repeat.key_issue_items}}": "tpl_key_issue_items",
        "{{repeat.attachment_questions}}": "tpl_attachment_questions",
        "{{repeat.result_sections}}": "tpl_result_sections",
    }

    def test_bundled_template_contains_repeat_tokens_and_bookmarks(self) -> None:
        from zipfile import ZipFile
        from lxml import etree
        from docx.oxml.ns import qn
        from scripts.template_preflight import scan_template_placeholders

        template_path = ROOT / "templates" / "efficacy-report-template.docx"
        occurrences = scan_template_placeholders(template_path)
        with ZipFile(template_path) as zipped:
            root = etree.fromstring(zipped.read("word/document.xml"))
        bookmark_names = {
            node.get(qn("w:name"))
            for node in root.findall(".//" + qn("w:bookmarkStart"))
        }
        for token, bookmark in self.EXPECTED.items():
            with self.subTest(token=token):
                self.assertEqual(len(occurrences.get(token, [])), 1)
                self.assertIn(bookmark, bookmark_names)

    def test_preflight_rejects_missing_repeat_bookmark(self) -> None:
        from scripts.template_contract import load_manifest
        from scripts.template_preflight import preflight_template

        helper = TemplatePreflightTest()
        with tempfile.TemporaryDirectory() as tmp:
            body = "<w:p><w:r><w:t>{{repeat.items}}</w:t></w:r></w:p>"
            manifest_path, _ = helper._make_manifest_with_template(
                Path(tmp),
                body,
                manifest_overrides={
                    "required_payload_paths": [],
                    "required_singletons": ["{{repeat.items}}"],
                    "repeat_bookmarks": {
                        "{{repeat.items}}": "tpl_items",
                    },
                },
            )
            contract = load_manifest(manifest_path)
            result = preflight_template(contract, {}, mode="warning")
            self.assertIn(
                "MISSING_BLOCK_BOUNDARY",
                {error["code"] for error in result["errors"]},
            )

    def test_result_section_repeat_clones_single_prototype(self) -> None:
        from docx import Document
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        from scripts.render_from_template import TemplateRenderer

        with tempfile.TemporaryDirectory() as tmp:
            template_path = Path(tmp) / "result-repeat.docx"
            doc = Document()
            anchor = doc.add_paragraph("{{repeat.result_sections}}")
            start = OxmlElement("w:bookmarkStart")
            start.set(qn("w:id"), "61")
            start.set(qn("w:name"), "tpl_result_sections")
            anchor._p.insert(0, start)
            doc.add_paragraph("4.1原型", style="Heading 2")
            doc.add_paragraph("原型小标题", style="Heading 3")
            analysis = doc.add_paragraph("原型分析")
            end = OxmlElement("w:bookmarkEnd")
            end.set(qn("w:id"), "61")
            analysis._p.append(end)
            doc.save(template_path)

            sections = [
                {
                    "section_number": f"4.{index}",
                    "section_title": f"维度{index}",
                    "visual_groups": [],
                    "subtopics": [
                        {
                            "subtitle": f"问题{index}分析",
                            "question_refs": [],
                            "paragraphs": [f"第{index}段分析"],
                        }
                    ],
                }
                for index in range(1, 4)
            ]
            renderer = TemplateRenderer(
                template_path,
                {"result_analysis": {"sections": sections}},
            )
            renderer.replace_analysis_sections()
            texts = [
                "".join(t.text or "" for t in paragraph.findall(".//" + qn("w:t"))).strip()
                for paragraph in renderer.body
                if paragraph.tag == qn("w:p")
            ]
            self.assertEqual(
                [text for text in texts if text.startswith("4.")],
                ["4.1 维度1", "4.2 维度2", "4.3 维度3"],
            )
            self.assertNotIn("{{repeat.result_sections}}", texts)


class TemplateCleanupTest(unittest.TestCase):
    """Cover Task 9 cleanup gates."""

    def test_bundled_template_contains_overview_media_anchors(self) -> None:
        from scripts.template_preflight import scan_template_placeholders

        occurrences = scan_template_placeholders(
            ROOT / "templates" / "efficacy-report-template.docx"
        )
        self.assertEqual(len(occurrences.get("{{media.overview_pie}}", [])), 1)
        self.assertEqual(len(occurrences.get("{{media.overview_bar}}", [])), 1)

    def test_renderer_no_longer_contains_legacy_business_locators(self) -> None:
        source = (ROOT / "scripts" / "render_from_template.py").read_text(encoding="utf-8")
        self.assertNotIn("self.body[24]", source)
        self.assertNotIn('replacements["广东省"]', source)
        self.assertNotIn('replacements["厄贝沙坦氢氯噻嗪片"]', source)
        self.assertNotIn("def _global_replace_in_xml", source)


class TaskUnitHelpersTest(unittest.TestCase):
    """Cover task-unit JSON I/O helpers used by parallel orchestration."""

    def test_save_and_load_task_unit(self) -> None:
        from scripts.run_report_pipeline import save_task_unit, load_task_results

        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            save_task_unit(run_dir, "chapter4-batch-1", "q01", "分析正文第一题")
            save_task_unit(run_dir, "chapter4-batch-1", "q02", "分析正文第二题")

            results = load_task_results(run_dir, "chapter4-batch-1")
            self.assertEqual(results["q01"], "分析正文第一题")
            self.assertEqual(results["q02"], "分析正文第二题")

    def test_load_task_results_returns_empty_for_missing_task(self) -> None:
        from scripts.run_report_pipeline import load_task_results

        with tempfile.TemporaryDirectory() as tmp:
            results = load_task_results(Path(tmp), "nonexistent")
            self.assertEqual(results, {})

    def test_save_task_unit_creates_tasks_directory(self) -> None:
        from scripts.run_report_pipeline import save_task_unit

        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            self.assertFalse((run_dir / "tasks").exists())
            save_task_unit(run_dir, "task-1", "q01", "正文")
            self.assertTrue((run_dir / "tasks").exists())
            self.assertTrue((run_dir / "tasks" / "task-1.json").exists())

    def test_concurrent_saves_to_same_task_preserve_every_unit(self) -> None:
        from scripts.run_report_pipeline import load_task_results, save_task_unit

        unit_count = 32
        start = threading.Barrier(unit_count)

        def save(index: int) -> None:
            start.wait()
            save_task_unit(run_dir, "summary-key-issue", f"unit-{index}", f"正文-{index}")

        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            with concurrent.futures.ThreadPoolExecutor(max_workers=unit_count) as executor:
                list(executor.map(save, range(unit_count)))

            results = load_task_results(run_dir, "summary-key-issue")
            self.assertEqual(len(results), unit_count)
            for index in range(unit_count):
                self.assertEqual(results[f"unit-{index}"], f"正文-{index}")


class PreflightErrorMessageFormatTest(unittest.TestCase):
    """Verify that preflight error messages follow the 实际值/期望值/修改方法 format."""

    def test_4x_short_paragraph_error_contains_actual_and_expected(self) -> None:
        from scripts.build_payload import require_ai_analysis_paragraphs

        with self.assertRaises(ValueError) as ctx:
            require_ai_analysis_paragraphs(
                ["过短的正文。"],
                section_number="4.1",
                question_ref="q01",
                subtitle="血压控制效果分析",
            )
        msg = str(ctx.exception)
        self.assertIn("4.1 / q01 / 血压控制效果分析", msg)
        self.assertIn("字", msg)
        self.assertIn("250", msg)

    def test_4x_extra_paragraphs_error_contains_actual_count(self) -> None:
        from scripts.build_payload import require_ai_analysis_paragraphs

        with self.assertRaises(ValueError) as ctx:
            require_ai_analysis_paragraphs(
                ["第一段内容。", "第二段内容。"],
                section_number="4.2",
                question_ref="q03",
                subtitle="用药行为分析",
            )
        msg = str(ctx.exception)
        self.assertIn("4.2 / q03 / 用药行为分析", msg)
        self.assertIn("2", msg)
        self.assertIn("1", msg)

    def test_4x_rejects_overlong_sentence(self) -> None:
        from scripts.build_payload import require_ai_analysis_paragraphs

        paragraph = (
            "数据显示39.13%的患者能够按照既定方案完成日常管理，说明主流反馈已经形成较稳定的执行基础，"
            "患者对相关要求的理解、记录、复诊沟通和风险识别均表现出一定一致性，且在不同生活场景下仍能"
            "维持相对连续的行为节奏，但少数人面对工作变化、外出安排和信息不足时可能出现执行松动，"
            "需要结合个体情况持续观察并及时解释。"
            "其余反馈显示少数患者仍存在理解偏差。"
            "后续需通过随访沟通巩固已有基础，并针对波动人群补充清晰的执行提示和记录工具，"
            "使患者能够在不同场景中保持稳定行为，同时结合家庭支持和复诊计划持续评估执行变化与实际效果。"
        )
        self.assertGreaterEqual(len(paragraph), 250)
        self.assertLessEqual(len(paragraph), 300)

        with self.assertRaisesRegex(ValueError, "单句"):
            require_ai_analysis_paragraphs(
                [paragraph],
                section_number="4.1",
                question_ref="q01",
                subtitle="血压控制效果分析",
            )

    def test_4x_rejects_redundant_stock_closing(self) -> None:
        from scripts.build_payload import require_ai_analysis_paragraphs

        paragraph = (
            "数据显示39.13%的患者已形成稳定执行基础，说明当前管理要求能够被多数人理解并落实。"
            "少数患者仍会受到生活节奏、信息来源和复诊衔接影响，需要结合真实场景继续观察。"
            "后续需通过随访表和沟通记录识别波动人群，并补充清晰的解释材料，使既有认知转化为连续行动。"
            "该维度的反馈表现良好且后续优化方向明确可操作。"
            "该维度的反馈表现良好且后续优化方向明确可操作。"
            "同时还要结合患者年龄、既往经验和家庭支持差异安排分层沟通，确保关键要求能够被准确理解并长期执行，"
            "并通过复诊反馈持续校正支持内容，形成记录、解释和跟踪相互衔接的管理闭环。"
        )
        self.assertGreaterEqual(len(paragraph), 250)
        self.assertLessEqual(len(paragraph), 300)

        with self.assertRaisesRegex(ValueError, "重复|套话"):
            require_ai_analysis_paragraphs(
                [paragraph],
                section_number="4.1",
                question_ref="q01",
                subtitle="血压控制效果分析",
            )

    def test_5_1_error_preserves_analytical_judgment_phrase(self) -> None:
        from scripts.build_payload import choose_key_issue_analysis

        # Paragraph is correct length (250-350 chars) but lacks analytical judgment word
        # Use a long enough string that doesn't contain 说明/表明/反映/提示/判断
        bad_para = "A" * 300
        with self.assertRaises(ValueError) as ctx:
            choose_key_issue_analysis([bad_para], 1)
        msg = str(ctx.exception)
        self.assertIn("analytical judgment", msg)

    def test_5_3_error_preserves_concrete_tools_phrase(self) -> None:
        from scripts.build_payload import choose_recommendations

        # Intro is valid (40-120 chars, has 基于 and 建议)
        # Items are 80-180 chars, have target keywords (针对/围绕), but no carrier keywords
        # Need 3 items to pass the 3-5 count check, then reach the carrier check
        bad_recs = [
            "基于本次调研结果，为进一步优化患者管理并解决当前存在的重点问题，加强患者支持服务和持续改进工作，提升整体服务水平并加强管理能力，提出以下建议。",
            "1. 针对患者用药执行不稳定的问题，应持续完善干预方式并明确执行步骤，帮助患者理解规范用药的重要性，形成长期稳定习惯并提升整体管理质量，同时优化后续服务流程和复诊沟通机制，为后续患者管理提供更全面的参考依据和执行标准，持续改进患者服务体验。",
            "2. 围绕血压监测不规律的问题，应加强监测频率和复诊沟通的管理，帮助患者形成规律监测习惯，优化治疗方案的执行效果，为后续患者管理提供更全面的数据支持和决策参考，提升整体服务质量水平和管理效率，同时优化患者体验和满意度评价。",
            "3. 针对患者饮食控制不严格的问题，应完善饮食指导方案并明确标准，帮助患者建立合理饮食结构，促进治疗效果的提升并改善生活方式，为长期健康管理提供更全面的支持和执行参考。",
        ]
        with self.assertRaises(ValueError) as ctx:
            choose_recommendations(bad_recs, [])
        msg = str(ctx.exception)
        self.assertTrue("concrete tools or carriers" in msg or "载体" in msg)


if __name__ == "__main__":
    unittest.main()
