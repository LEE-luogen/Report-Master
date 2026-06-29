# 报告契约工程设计方案

日期：2026-06-29  
项目代号：`report-contracts`  
文档用途：用于创建一个独立项目，专门定义、验证和治理报告内容契约；后续由执行 AI 按配套实施计划落地，由报告大师项目负责人最终审核。

## 1. 项目目标

建立一套独立于 Skill、Word 模板和报告大师运行时代码的“报告契约体系”，使新增报告 Skill 时可以先完成契约建模，再分别改造内容生成器和模板渲染器。

项目完成后必须能够回答并机器校验以下问题：

1. 某个报告类型需要哪些输入字段、章节、列表、图表和附件。
2. 某个 Skill 生成的 JSON 是否符合对应报告类型。
3. 某个 Word 模板是否声明支持该报告类型及契约版本。
4. 契约升级是否构成破坏性变更。
5. 报告大师应该如何选择正确的 Skill、Schema 和模板。
6. 一个新 Skill 在接入前还缺少哪些契约材料。

首期必须完整覆盖两个真实报告类型：

- 当前报告大师使用的 `Fix-JLK` 患者问卷报告。
- 待接入的 `GKTJ-Pt-skill` 患者端问卷报告。

## 2. 背景

当前报告大师采用三层架构：

```text
Web / Worker
    ├── content-service：生成 structured_content JSON
    └── template-service：消费 JSON，填充 Word 模板
```

现有 `content-v1` 不是通用报告协议，而是针对 `Fix-JLK` 报告结构建立的专用协议。它固定要求：

- 前言；
- 项目背景；
- 问卷结果维度分析；
- 重点问题分析；
- 总结与建议。

`GKTJ-Pt-skill` 使用不同结构：

- 引言；
- 每题一节的数据分析；
- 积极反馈；
- 待改进反馈；
- 综合分析与建议；
- 问卷附件。

因此，直接把 `GKTJ-Pt-skill` 删除 Word 渲染代码后塞进当前 `content-v1`，会导致语义错误、大量可选字段和模板兼容性不明确。先制作占位符模板也不成立，因为模板的绑定路径必须来自已经稳定的内容契约。

## 3. 核心决策

### 3.1 使用最小公共信封，不使用万能章节 Schema

所有报告内容共享一个很薄的公共信封：

```json
{
  "contract_version": "report-content-envelope-v1",
  "profile_id": "gktj-patient-questionnaire",
  "profile_version": "1.0.0",
  "content_schema": "gktj-patient-content-v1",
  "meta": {},
  "content": {},
  "quality": {}
}
```

公共信封只负责路由、版本识别和质量状态。`content` 的具体结构由每个报告类型自己的 JSON Schema 定义。

这样可以同时获得：

- 跨报告类型统一的发现和路由能力；
- 每个报告类型明确、严格的章节语义；
- 新报告类型不污染已有 Schema；
- 模板能够准确声明兼容范围。

### 3.2 Report Profile 是契约治理的基本单位

每个报告类型对应一个版本化 Profile：

```text
profiles/<profile-id>/v<major>/
├── profile.json
├── content.schema.json
├── field-catalog.json
├── template-capability.schema.json
├── examples/
└── fixtures/invalid/
```

Profile 必须定义：

- 报告类型身份与版本；
- 输入要求；
- 内容 Schema；
- 稳定字段目录；
- 质量检查边界；
- 模板能力要求；
- 正例和反例。

### 3.3 契约项目不执行 LLM，也不渲染 Word

本项目只负责：

- 保存 Schema 和 Profile；
- 校验内容 JSON；
- 校验 Profile 完整性；
- 校验模板兼容声明；
- 检测明显的破坏性变更；
- 输出机器可读诊断。

本项目不负责：

- 调用大模型写报告；
- 解析 Excel；
- 修改 Word OOXML；
- 生成图表图片；
- 提供 Web 页面；
- 承担报告大师运行时任务编排。

### 3.4 源 Skill 只读，迁移结果进入新项目

现有 Skill 是行为参考和迁移输入，不应原地修改。执行 AI 必须把规则提炼到新 Profile 中，并记录来源映射。只有契约通过审核后，后续项目才能据此改造 Skill 为内容生成器。

## 4. 总体架构

```text
源 Skill / 现有 Schema / 样例报告
              │
              ▼
       Contract Extraction
              │
              ▼
┌──────────────────────────────────────┐
│ report-contracts                     │
│                                      │
│ Core Schemas                         │
│ ├── content envelope                 │
│ ├── profile definition               │
│ ├── field catalog                    │
│ └── template capability declaration  │
│                                      │
│ Profile Registry                     │
│ ├── fix-jlk-questionnaire            │
│ └── gktj-patient-questionnaire       │
│                                      │
│ Validator CLI                        │
│ ├── validate-profile                 │
│ ├── validate-content                 │
│ ├── check-template                   │
│ └── compare-schema                   │
└──────────────────────────────────────┘
              │
              ▼
报告大师 content-service / template-service / Web
```

## 5. 契约模型

### 5.1 公共内容信封

公共信封必须包含：

| 字段 | 含义 |
|---|---|
| `contract_version` | 固定为 `report-content-envelope-v1` |
| `profile_id` | 报告类型稳定标识 |
| `profile_version` | Profile 的语义化版本 |
| `content_schema` | 专属内容 Schema 标识 |
| `meta` | 所有报告共享的基础元数据 |
| `content` | 由 Profile 专属 Schema 校验的正文 |
| `quality` | 校验状态、错误、警告和检查时间 |

公共 `meta` 首期只保留稳定且确实通用的字段：

- `report_title`
- `product`
- `region`
- `survey_period`
- `sample_size`
- `generated_at`

报告类型专属元数据放入 `content` 或 Profile 扩展区，不为了“看起来统一”强行提升到公共层。

### 5.2 Profile Definition

`profile.json` 至少包含：

```json
{
  "profile_id": "gktj-patient-questionnaire",
  "profile_version": "1.0.0",
  "display_name": "GKTJ 患者问卷调研报告",
  "content_schema": "gktj-patient-content-v1",
  "status": "draft",
  "source_refs": [],
  "required_inputs": [],
  "template_requirements": [],
  "compatibility": {
    "previous_versions": []
  }
}
```

`status` 只允许：

- `draft`：正在建模，禁止生产使用；
- `review`：材料齐全，等待负责人审核；
- `published`：审核通过，可供系统集成；
- `deprecated`：仍可验证历史数据，但禁止新任务使用。

### 5.3 字段目录

`field-catalog.json` 是模板配置和业务界面的稳定字段来源。每个字段必须包含：

- 稳定 `field_id`；
- 中文业务名称；
- JSON Pointer 路径；
- 数据类型；
- 是否必需；
- 是否可重复；
- 适用的占位符类型；
- 示例值；
- 业务说明。

模板不得依赖自然语言章节标题查找内容，只能绑定字段目录中的稳定路径。

### 5.4 模板能力声明

模板兼容声明必须至少包含：

```json
{
  "template_id": "gktj-patient-default",
  "template_version": "1.0.0",
  "accepts": {
    "profile_id": "gktj-patient-questionnaire",
    "profile_version_range": ">=1.0.0 <2.0.0",
    "content_schema": "gktj-patient-content-v1"
  },
  "required_fields": [],
  "supported_chart_types": [],
  "required_template_parts": []
}
```

只有 Profile、版本范围、内容 Schema、必需字段和图表能力全部匹配，模板才可被报告大师选择。

## 6. 首期 Profile 设计

### 6.1 Fix-JLK Profile

目标：把报告大师当前 `content-v1` 明确标记为一个专属报告类型，而不是继续假定它是全系统通用协议。

建议标识：

```text
profile_id: fix-jlk-patient-questionnaire
content_schema: fix-jlk-content-v1
```

首期允许从当前 `structured_content.v1.schema.json` 无损复制并改名，不要求同时修改报告大师代码。

### 6.2 GKTJ-Pt Profile

建议标识：

```text
profile_id: gktj-patient-questionnaire
content_schema: gktj-patient-content-v1
```

`content` 至少包含：

```text
introduction.paragraphs[]
question_analyses.items[]
feedback.positive[]
feedback.improvement[]
recommendations.items[]
attachments.questions[]
```

每个逐题分析项至少包含：

- `question_ref`
- `sequence`
- `heading`
- `analysis`
- `statistics.options[]`
- `chart.chart_ref`
- `chart.chart_type`
- `chart.categories[]`
- `chart.values[]`

必须由 Schema 或独立语义校验器保证：

- 逐题分析数量等于附件题目数量；
- `question_ref` 唯一且顺序一致；
- 每题恰好对应一个图表；
- 分析正文长度为 300–400 个清洗后的中文字符；
- 附件不包含百分比；
- 积极反馈和待改进反馈均非空；
- 不允许缺失的章节被空字符串伪装为存在。

JSON Schema 负责结构性规则；涉及跨数组数量、顺序和文本清洗后长度的规则由 Python 语义校验器负责。

## 7. 版本治理

统一采用语义化版本：

- Patch：描述、示例或不改变合法数据集合的修正。
- Minor：新增可选字段，旧生产者和消费者仍兼容。
- Major：删除字段、改名、改变类型、收紧必需条件、改变章节语义。

禁止直接覆盖已发布版本。任何 `published` Profile 的文件内容必须视为不可变；修改必须创建新版本目录。

## 8. 错误模型

所有 CLI 校验失败必须输出稳定结构：

```json
{
  "status": "failed",
  "errors": [
    {
      "code": "CONTENT_FIELD_MISSING",
      "path": "/content/introduction/paragraphs",
      "message": "缺少引言段落",
      "expected": "至少 1 段",
      "actual": 0
    }
  ],
  "warnings": []
}
```

首期错误码至少覆盖：

- `PROFILE_INVALID`
- `PROFILE_NOT_FOUND`
- `PROFILE_VERSION_UNSUPPORTED`
- `CONTENT_SCHEMA_MISMATCH`
- `CONTENT_FIELD_MISSING`
- `CONTENT_SEMANTIC_INVALID`
- `TEMPLATE_PROFILE_MISMATCH`
- `TEMPLATE_FIELD_UNSUPPORTED`
- `TEMPLATE_CHART_UNSUPPORTED`
- `BREAKING_CHANGE_DETECTED`

## 9. 参考资料与优先级

执行 AI 必须读取以下资料。所有源目录均按只读处理。

### 9.1 报告大师现状

- `/Users/lee/Developer/PersonalProjects/个人研发项目/报告大师/README.md`
- `/Users/lee/Developer/PersonalProjects/个人研发项目/报告大师/docs/dev-plan.md`
- `/Users/lee/Developer/PersonalProjects/个人研发项目/报告大师/docs/schemas/README.md`
- `/Users/lee/Developer/PersonalProjects/个人研发项目/报告大师/docs/schemas/structured_content.v1.schema.json`
- `/Users/lee/Developer/PersonalProjects/个人研发项目/报告大师/docs/schemas/template_placeholder.v1.schema.json`
- `/Users/lee/Developer/PersonalProjects/个人研发项目/报告大师/docs/schemas/report_job_input.v1.schema.json`
- `/Users/lee/Developer/PersonalProjects/个人研发项目/报告大师/apps/content-service/SKILL.md`
- `/Users/lee/Developer/PersonalProjects/个人研发项目/报告大师/apps/content-service/scripts/build_structured_content.py`
- `/Users/lee/Developer/PersonalProjects/个人研发项目/报告大师/apps/template-service/scripts/content_v1_bridge.py`

### 9.2 GKTJ-Pt Skill

- `/Users/lee/Developer/CompanyProjects/贝医项目/爱诺模版测试集合/爱诺skill合集/GKTJ-Pt-skill/SKILL.md`
- `/Users/lee/Developer/CompanyProjects/贝医项目/爱诺模版测试集合/爱诺skill合集/GKTJ-Pt-skill/references/report-payload-schema.md`
- `/Users/lee/Developer/CompanyProjects/贝医项目/爱诺模版测试集合/爱诺skill合集/GKTJ-Pt-skill/references/template-spec.md`
- `/Users/lee/Developer/CompanyProjects/贝医项目/爱诺模版测试集合/爱诺skill合集/GKTJ-Pt-skill/references/section-rules.md`
- `/Users/lee/Developer/CompanyProjects/贝医项目/爱诺模版测试集合/爱诺skill合集/GKTJ-Pt-skill/references/compliance-rules.md`
- `/Users/lee/Developer/CompanyProjects/贝医项目/爱诺模版测试集合/爱诺skill合集/GKTJ-Pt-skill/references/execution-rules.md`
- `/Users/lee/Developer/CompanyProjects/贝医项目/爱诺模版测试集合/爱诺skill合集/GKTJ-Pt-skill/scripts/build_payload.py`
- `/Users/lee/Developer/CompanyProjects/贝医项目/爱诺模版测试集合/爱诺skill合集/GKTJ-Pt-skill/04_outputs/questionnaire.json`

### 9.3 事实冲突处理

当资料相互冲突时使用以下优先级：

1. 可运行代码和测试所体现的实际行为。
2. 版本化 JSON Schema。
3. Skill 中明确的硬性校验规则。
4. references 文档。
5. README 或历史说明。

执行 AI 必须把冲突写入 `docs/source-conflicts.md`，不得自行静默选择。

## 10. 交付物

独立项目最终必须包含：

1. 四类核心 JSON Schema：公共信封、Profile、字段目录、模板能力声明。
2. `fix-jlk-patient-questionnaire` Profile 及完整正反例。
3. `gktj-patient-questionnaire` Profile 及完整正反例。
4. Python 校验库和 CLI。
5. Profile 注册表。
6. Schema 兼容性检查器。
7. 两份源 Skill 到目标契约的字段映射说明。
8. 契约版本治理规则。
9. 报告大师集成建议，但不修改报告大师代码。
10. 审核包：测试报告、覆盖矩阵、未决问题、来源冲突、关键设计决策。

## 11. 完成标准

只有同时满足以下条件才算完成：

- 所有 Schema 通过 Draft 2020-12 自校验。
- 两个 Profile 均通过 Profile 完整性校验。
- 每个 Profile 至少有 1 个完整正例、1 个最小正例和 5 个单一原因反例。
- 所有反例都以预期稳定错误码失败。
- `validate-content` 能根据公共信封自动找到专属 Schema。
- `check-template` 能拒绝 Profile、版本、字段或图表能力不匹配的模板。
- `compare-schema` 能识别删除必需字段、字段改名和类型收窄等破坏性变更。
- 测试全部通过，覆盖率不低于 90%。
- 没有修改任何参考源 Skill 或报告大师现有代码。
- 审核包不存在 `TBD`、`TODO` 或无法解释的跳过项。

## 12. 最终审核边界

执行 AI 负责实现和自检，但无权自行把 Profile 标记为 `published`。首期两个 Profile 最终状态必须为 `review`。

项目负责人最终审核以下内容：

- 章节语义是否与真实报告一致；
- 字段路径是否稳定并适合模板绑定；
- 正反例是否覆盖真实失败方式；
- GKTJ 逐题分析、图表和附件关系是否表达准确；
- Fix-JLK 是否无损覆盖当前 `content-v1`；
- 版本兼容判断是否过松或过严；
- 报告大师集成建议是否避免大爆炸重构。

审核通过后，才能分别启动“Skill 内容化改造”和“Word 占位符模板制作”两个后续项目。

