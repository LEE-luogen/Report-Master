# 协议总览

本目录定义报告大师 3 份核心契约，均按 `<name>.v1.json` 规则版本化。任何破坏性变更必须创建新版本文件（如 `structured_content.v2.schema.json`）并保留旧版本以便回溯。

| 文件 | contract_version | 作用域 | 生产方 → 消费方 |
|---|---|---|---|
| `structured_content.v1.schema.json` | `content-v1` | skill 输出的报告正文 | content-service → template-service / Web |
| `template_placeholder.v1.schema.json` | `template-placeholder-v1` | 模板占位符清单与字段绑定 | template-service → Web 设计器 |
| `report_job_input.v1.schema.json` | `report-job-input-v1` | 创建报告生成任务的入参 | Web 前端 → 业务 API |

## 字段路径稳定承诺

模板占位符的 `binding_path` 必须落在以下稳定路径上，禁止依赖自然语言标题查找：

```
meta.report_title
meta.product
meta.region
meta.survey_period
meta.survey_period_display
meta.sample_size
sections.preface.content
sections.project_background.content
sections.result_analysis.intro
sections.result_analysis.overview_charts
sections.result_analysis.dimensions
sections.summary.key_issue_items
sections.summary.key_issue_analysis
sections.summary.overall_analysis
sections.summary.recommendations
attachments.questions
```

## 占位符语法

只允许以下五类，格式硬约束：

```
{{field.<path>}}      单值字段
{{block.<path>}}      多段正文
{{repeat.<path>}}     重复结构（章节/题目）
{{table.<path>}}      表格
{{media.<path>}}      图片/图表
```

禁用形态：`{标题}`、`[前言]`、`<<正文>>`、`${reportTitle}`。
