# 报告大师：模板优先与多 Profile 路由设计方案

日期：2026-06-29  
状态：待评审  
适用项目：`报告大师`、`report-contracts`  
首期接入对象：Fix-JLK、GKTJ-Pt、江苏康彩患者问卷报告

## 1. 文档目的

本方案解决报告大师当前流程和架构仍以单一报告类型为中心的问题，并为后续接入不同结构的报告 Skill 建立稳定边界。

本方案重点回答：

1. 为什么新建报告必须先选择模板。
2. 如何决定是否显示“选择重点问题”等条件步骤。
3. Report Profile、模板能力和报告任务分别负责什么。
4. 如何移除前端、Worker 和 template-service 中的旧模板硬编码。
5. 江苏康彩 Skill 应如何先契约化，再进入 content-service 和 template-service。
6. 契约、后端、前端和具体 Skill 的正确实施顺序。

## 2. 背景

报告大师当前架构为：

```text
Web / API → BullMQ Worker
                 ├── content-service：生成 content-v1
                 └── template-service：填充 Word 模板
```

现有链路围绕 Fix-JLK 患者问卷报告建立，隐含了以下假设：

- 所有报告都需要选择两个重点问题。
- 所有内容都符合 `content-v1`。
- 所有模板都能由 `efficacy-v1` 渲染器处理。
- 所有任务都使用相同的五步向导。
- 模板可以在业务信息和重点问题填写完成后再选择。

这些假设对新报告类型不成立。

江苏康彩报告具有独立结构：报告概述、调研背景、核心目的、维度逐题分析、核心优势、存在不足、针对性建议和未来展望。它明确不包含重点问题分析、附件和图表，也使用独立的 Word 原型块渲染方式。

因此，江苏康彩不能通过“新增一个模板选项”接入。系统必须先具备基于 Profile 和模板能力动态组织任务的能力。

## 3. 当前问题

### 3.1 前端步骤顺序错误

当前新建报告页面固定使用：

```text
基础信息 → 上传问卷 → 选择重点问题 → 选择模板 → 确认生成
```

问题在于用户尚未选择模板时，系统无法知道：

- 是否需要重点问题；
- 需要选择几题；
- 是否允许选择重点问题；
- 是否需要主题、品牌、服务商或其他扩展字段；
- 模板接受哪种报告内容结构。

### 3.2 前端写死重点问题规则

当前页面存在以下硬编码：

- `STEPS` 永远包含 `key_issue`。
- 上传问卷后默认选前两题。
- 最多允许选择两题。
- 第三步必须恰好选择两题。
- 提交时永远生成 `key_issue_question_refs`。
- 右侧摘要永远展示“已选 N / 2”。

这使前端承担了本应属于报告契约和模板能力的业务规则。

### 3.3 任务输入契约全局强制重点问题

`report_job_input.v1` 与对应 Zod Schema 都要求：

```text
key_issue_question_refs.length === 2
```

导致即使模板完全不使用重点问题，API 仍要求调用方伪造两个题号。

### 3.4 契约注册表缺少报告类型

当前 `report-contracts` 只有：

- `fix-jlk-patient-questionnaire`
- `gktj-patient-questionnaire`

江苏康彩没有 Profile、内容 Schema、字段目录和模板能力声明，系统无法判断它与任一模板是否兼容。

### 3.5 模板协议不兼容

报告大师当前模板协议使用 `template-placeholder-v1`。

江苏康彩模板使用：

- 封面文本框替换；
- anchors；
- prototype markers；
- 维度、问题、表格和总结原型块克隆。

它已有的 `manifest.json` 是渲染器内部清单，不是报告大师模板能力契约。

### 3.6 Worker 和 template-service 硬编码旧模板

当前 Worker 固定发送：

```json
{
  "template_id": "efficacy-v1"
}
```

template-service 的 `_resolve_manifest_path()` 同样只接受 `efficacy-v1`。

这意味着数据库中即使选中了其他模板版本，最终渲染仍然可能使用内置旧模板。

### 3.7 Skill 职责与服务边界混合

江苏康彩 Skill 当前一次完成：

```text
解析问卷 → 读取 AI 文案 → 绑定题目 → 内容预检
→ 构建渲染 payload → 模板预检 → Word 渲染 → 最终验证
```

作为独立流水线这是可用的，但不能原样嵌入报告大师，否则会绕过 content-service 与 template-service 的职责边界。

## 4. 设计目标

### 4.1 产品目标

- 新建报告第一步选择模板。
- 选择模板后，页面只展示该模板真正需要的步骤和字段。
- 不需要重点问题的模板不得出现重点问题步骤。
- 切换模板时，系统重新解析任务要求并清理不适用数据。
- 用户无法选择与报告类型不兼容的模板。

### 4.2 架构目标

- 使用 Report Profile 表达报告内容语义。
- 使用 Template Capability 表达模板兼容范围和输入需求。
- 后端是任务要求的唯一权威来源。
- 前端只根据后端返回的要求生成步骤，不硬编码模板规则。
- Worker 按 `profile_id` 和 `renderer_id` 路由。
- content-service 只生成标准内容信封。
- template-service 只消费标准内容信封并渲染 Word。
- 新增 Skill 时不修改全局流程分支。

### 4.3 兼容目标

- 现有 Fix-JLK 报告链路继续工作。
- 已创建的历史任务仍可查看和下载。
- 旧 `content-v1` 至少保留一个迁移周期。
- 旧草稿可以明确迁移或失效，不能静默错用。

## 5. 非目标

本次不处理：

- 通用低代码表单设计器。
- 让业务人员任意编辑 Profile Schema。
- 在同一任务中混用多个 Profile。
- 自动推断未知 Skill 的契约。
- 将所有现有渲染器重写为一个万能 Word 引擎。
- 删除所有旧 API 和旧 Schema。
- 改变报告内容的医学或业务写作规则。

## 6. 核心设计原则

### 6.1 模板先于条件步骤

模板选择必须发生在所有模板相关输入之前。只有选定模板版本，系统才能解析它对应的 Profile 和输入要求。

### 6.2 报告语义属于 Profile

Profile 定义：

- 报告包含哪些章节；
- 内容字段和数据类型；
- 哪些字段可选；
- 跨字段语义校验；
- 可被模板绑定的稳定字段目录。

模板不能重新定义同名字段的语义。

### 6.3 模板声明消费能力

模板能力声明定义：

- 支持哪个 Profile 及版本范围；
- 接受哪个内容 Schema；
- 使用哪个 renderer；
- 要求哪些内容路径；
- 需要哪些任务输入；
- 支持哪些图表或模板部件。

### 6.4 后端解析，前端呈现

前端不得通过模板名称、模板 ID 或 Profile ID 编写条件分支。后端加载 Profile 和模板能力后，返回规范化的 `ReportRequirements`，前端只负责呈现。

### 6.5 内容与表现分离

以下属于内容契约：

- 报告章节；
- 分析正文；
- 题目、选项、人数和百分比；
- 维度、顺序和稳定引用。

以下属于模板或 renderer：

- 字体、字号、颜色；
- 分页、行距；
- 文本框；
- OOXML 原型块；
- Word 表格样式。

## 7. 方案选择

### 7.1 方案 A：先改前端并按模板名跳过步骤

做法：把模板移动到第一步，前端判断模板名称是否包含“江苏康彩”，决定是否显示重点问题。

优点：改动快。

缺点：

- 业务规则继续散落在前端。
- 模板改名会破坏逻辑。
- API 仍强制两个题号。
- Worker 和 template-service 仍硬编码旧模板。
- 每新增一个 Skill 都要增加分支。

结论：不采用。

### 7.2 方案 B：先一次性重写完整多 Profile 平台

做法：同时重构契约、数据库、全部 API、服务和前端。

优点：终态统一。

缺点：

- 改动面过大。
- 旧链路回归风险高。
- 很难定位问题属于契约、内容还是模板。

结论：不采用。

### 7.3 方案 C：契约优先的纵向闭环

做法：

1. 先补齐最小契约和模板能力。
2. 后端先支持能力解析和现有 Fix-JLK。
3. 前端改为模板优先动态向导。
4. 再接入江苏康彩内容和渲染适配器。
5. 最后移除兼容期硬编码。

优点：每一阶段都可测试，旧链路持续可用。

结论：采用。

## 8. 目标架构

```text
TemplateVersion
  ├── Template Capability
  │     ├── profile_id / version range
  │     ├── content_schema
  │     ├── renderer_id
  │     └── input_requirements
  │
  └── Word template + renderer manifest
             │
             ▼
GET ReportRequirements
             │
             ▼
Template-first dynamic wizard
             │
             ▼
ReportJob v2 + requirements snapshot
             │
             ▼
Worker
  ├── profile_id  → content producer
  └── renderer_id → template renderer
             │
             ▼
content envelope → compatible template → docx
```

## 9. 契约设计

### 9.1 Report Profile

Report Profile 继续由独立项目 `report-contracts` 管理。

首期必须存在：

```text
fix-jlk-patient-questionnaire      1.0.0
gktj-patient-questionnaire         1.0.0
jiangsu-kangcai-patient-questionnaire 1.0.0
```

江苏康彩建议使用：

```text
profile_id: jiangsu-kangcai-patient-questionnaire
profile_version: 1.0.0
content_schema: jiangsu-kangcai-content-v1
```

### 9.2 江苏康彩内容边界

江苏康彩 Profile 必须基于完整的 `report_payload.json` 语义建模，而不是基于 AI 草稿 `report_content.json`。

原因：

- `report_content.json` 只有解释性文案。
- 题目、维度、人数、百分比和顺序来自问卷与主题库。
- template-service 不应再次解析问卷或执行题目绑定。
- content-service 输出必须已经是可供模板确定性消费的完整内容。

建议结构：

```json
{
  "contract_version": "report-content-envelope-v1",
  "profile_id": "jiangsu-kangcai-patient-questionnaire",
  "profile_version": "1.0.0",
  "content_schema": "jiangsu-kangcai-content-v1",
  "meta": {
    "report_title": "...",
    "product": "...",
    "region": "...",
    "survey_period": "...",
    "sample_size": 1859,
    "generated_at": "..."
  },
  "content": {
    "report_meta": {
      "theme": "...",
      "brand": "...",
      "service_provider": "..."
    },
    "overview": "...",
    "background": ["...", "..."],
    "objectives": ["..."],
    "survey_info": {},
    "dimensions": [
      {
        "dimension_ref": "d01",
        "name": "...",
        "questions": [
          {
            "question_ref": "q01",
            "source_number": 1,
            "display_number": 1,
            "analysis_title": "...",
            "question_text": "...",
            "intro": "...",
            "table": {
              "headers": ["分类", "评价标准", "患者人数", "占比"],
              "rows": []
            },
            "insights": ["..."]
          }
        ]
      }
    ],
    "summary": {
      "overall": "...",
      "strengths": [],
      "gaps": [],
      "recommendations": [],
      "outlook": []
    }
  },
  "quality": {
    "status": "passed",
    "errors": [],
    "warnings": []
  }
}
```

不进入内容契约的字段：

- `cover`：由 renderer 根据 meta 投影。
- `binding_passed`：进入 `quality`。
- 模板 anchors 和 prototype markers：属于 renderer manifest。
- 模板 SHA-256：属于模板资产管理。

### 9.3 Template Capability

模板能力声明建议扩展为：

```json
{
  "contract_version": "template-capability-v2",
  "template_id": "kangcai-patient-v1",
  "template_version": "1.0.0",
  "accepts": {
    "profile_id": "jiangsu-kangcai-patient-questionnaire",
    "profile_version_range": ">=1.0.0 <2.0.0",
    "content_schema": "jiangsu-kangcai-content-v1"
  },
  "renderer_id": "kangcai-docx-v1",
  "required_content_paths": [
    "/content/overview",
    "/content/background",
    "/content/objectives",
    "/content/dimensions",
    "/content/summary"
  ],
  "input_requirements": [
    {
      "key": "key_issue_question_refs",
      "type": "question_refs",
      "required": false,
      "min_items": 0,
      "max_items": 0
    }
  ],
  "supported_chart_types": [],
  "required_template_parts": [
    "cover_textboxes",
    "prototype_library",
    "dimension_repeat_anchor"
  ]
}
```

Fix-JLK 模板声明：

```json
{
  "key": "key_issue_question_refs",
  "type": "question_refs",
  "required": true,
  "min_items": 2,
  "max_items": 2
}
```

### 9.4 ReportRequirements

后端解析 Profile 与 Template Capability 后，返回前端统一结构：

```json
{
  "template_version_id": "...",
  "profile": {
    "id": "jiangsu-kangcai-patient-questionnaire",
    "version": "1.0.0",
    "display_name": "江苏康彩患者问卷报告"
  },
  "renderer_id": "kangcai-docx-v1",
  "required_inputs": [
    {"key": "product_id", "type": "product", "required": true},
    {"key": "theme_id", "type": "theme", "required": true},
    {"key": "region", "type": "region", "required": true},
    {"key": "survey_period", "type": "date_range", "required": true},
    {"key": "data_source_id", "type": "questionnaire", "required": true}
  ],
  "optional_steps": [],
  "constraints": {
    "accepted_data_source_types": ["xlsx"]
  }
}
```

Fix-JLK 的 `optional_steps` 包含：

```json
{
  "key": "key_issue_question_refs",
  "component": "question-selector",
  "label": "选择重点问题",
  "required": true,
  "min_items": 2,
  "max_items": 2
}
```

`component` 只能使用后端与前端共同维护的白名单。首期只支持：

- `question-selector`

不实现任意动态表单 DSL。

### 9.5 Report Job Input v2

不再全局强制重点问题。建议新增 `report-job-input-v2`：

```json
{
  "contract_version": "report-job-input-v2",
  "template_version_id": "...",
  "data_source_id": "...",
  "inputs": {
    "product_id": "...",
    "theme_id": "...",
    "region": "江苏省",
    "survey_period": "...",
    "service_unit": "...",
    "key_issue_question_refs": ["q01", "q02"]
  },
  "output_format": "docx"
}
```

`key_issue_question_refs` 是否存在以及数量要求，由服务端根据模板能力验证。

客户端不得提交任意 `profile_id` 或 `renderer_id` 作为权威值。服务端必须通过 `template_version_id` 解析，并把解析结果作为任务快照保存。

## 10. 数据库设计

### 10.1 TemplateVersion

建议新增：

```text
profileId          String
profileVersion     String
contentSchema      String
rendererId         String
capability         Json
```

说明：

- `manifest` 继续保存 renderer 内部模板清单。
- `capability` 保存跨系统模板能力声明。
- 两者不能混为同一个 JSON。
- 发布模板前必须验证 capability 与 Profile 兼容。

### 10.2 ReportJob

建议新增：

```text
profileId             String
profileVersion        String
contentSchema         String
rendererId            String
jobInputs              Json
requirementsSnapshot   Json
```

调整：

- `keyIssueQuestionRefs` 改为可选或保留为空数组，仅用于兼容旧查询。
- 新逻辑统一从 `jobInputs` 读取动态参数。
- Profile 与 renderer 字段保存创建任务时的快照，模板后续升级不得改变历史任务。

### 10.3 迁移原则

- 历史任务回填 `fix-jlk-patient-questionnaire/1.0.0`。
- 历史 `rendererId` 回填为 `fix-jlk-efficacy-docx-v1`。
- 历史 `keyIssueQuestionRefs` 复制进 `jobInputs`。
- 旧列不立即删除。
- 至少经过一个稳定发布周期后再评估清理。

## 11. API 设计

### 11.1 已发布模板列表

修改：

```text
GET /api/templates/published
```

每个模板版本增加：

```json
{
  "profile_id": "...",
  "profile_version": "...",
  "renderer_id": "...",
  "capability_status": "passed",
  "summary": {
    "requires_key_issue_selection": false
  }
}
```

列表只返回：

- 模板已发布；
- Profile 已发布；
- capability 校验通过；
- renderer 已注册。

### 11.2 获取模板任务要求

新增：

```text
GET /api/template-versions/:id/report-requirements
```

职责：

1. 加载模板版本。
2. 检查模板已发布。
3. 加载 Profile。
4. 校验模板能力兼容性。
5. 检查 renderer 已注册。
6. 返回规范化 `ReportRequirements`。

错误码：

- `TEMPLATE_VERSION_NOT_FOUND`
- `TEMPLATE_NOT_PUBLISHED`
- `PROFILE_NOT_FOUND`
- `PROFILE_VERSION_UNSUPPORTED`
- `TEMPLATE_PROFILE_MISMATCH`
- `TEMPLATE_CAPABILITY_INVALID`
- `RENDERER_NOT_REGISTERED`

### 11.3 创建报告任务

修改：

```text
POST /api/report-jobs
```

服务端流程：

1. 校验 `report-job-input-v2` 基础结构。
2. 根据 `template_version_id` 重新解析 requirements。
3. 校验问卷、品种、主题引用。
4. 根据 requirements 校验动态参数。
5. 验证重点题存在于当前问卷且数量合法。
6. 保存 requirements 快照。
7. 创建任务并入队。

不得直接相信前端已经执行了条件校验。

### 11.4 兼容旧 API

迁移期继续接受 `report-job-input-v1`：

- 仅允许现有 Fix-JLK 模板。
- 服务端转换为 v2 内部结构。
- 返回弃用日志，不影响用户界面。
- 新前端只提交 v2。

## 12. 后端改造

### 12.1 Web Server

新增模板能力解析模块：

```text
apps/web/src/server/report-profiles/
├── registry.ts
├── requirements.ts
├── input-validation.ts
└── types.ts
```

职责：

- 从模板版本解析 Profile。
- 调用或复用 `report-contracts` 校验能力。
- 生成 `ReportRequirements`。
- 校验任务动态输入。

不得把这些规则写入 React 页面。

### 12.2 Worker 路由

Worker 使用两个显式注册表：

```ts
const contentProducers = {
  "fix-jlk-patient-questionnaire": generateFixJlkContent,
  "jiangsu-kangcai-patient-questionnaire": generateKangcaiContent,
};

const renderers = {
  "fix-jlk-efficacy-docx-v1": renderFixJlkDocx,
  "kangcai-docx-v1": renderKangcaiDocx,
};
```

任务执行时：

1. 从 ReportJob 快照读取 Profile 与 renderer。
2. 找不到 producer 或 renderer 时立即失败。
3. producer 输出标准公共信封。
4. 用 `report-contracts validate-content` 校验。
5. 用模板能力检查器校验兼容性。
6. 调用对应 renderer。
7. 运行输出验证。

禁止：

- 根据模板名称路由。
- 根据主题名称路由 renderer。
- 默认回退 `efficacy-v1`。
- 未注册时静默使用旧模板。

### 12.3 content-service

建议统一入口：

```text
POST /generate
```

请求包含：

- Profile 快照；
- 任务输入；
- 标准化问卷。

content-service 内部按 Profile 路由 producer。

Fix-JLK producer：复用现有生成逻辑，在出口包装公共信封。

江苏康彩 producer：

1. 解析标准化问卷。
2. 加载固定主题库。
3. 绑定 source question number。
4. 生成或接收解释性文案。
5. 执行内容 preflight。
6. 构建完整维度和表格内容。
7. 输出 `jiangsu-kangcai-content-v1` 信封。

不得在 content-service 中生成 Word。

### 12.4 template-service

template-service 改为 renderer registry：

```text
renderer_id → renderer implementation
```

每个 renderer 实现统一接口：

```python
render(content_envelope, template_asset, renderer_manifest) -> docx_bytes
validate_output(docx_bytes, content_envelope) -> validation_result
```

Fix-JLK renderer 继续复用现有 `content_v1_bridge.py` 和模板引擎。

江苏康彩 renderer 复用：

- prototype markers；
- anchors；
- 文本框替换；
- 表格对象克隆；
- payload 驱动的最终验证。

`_resolve_manifest_path()` 必须替换为模板资产注册和 renderer 路由，不再只接受 `efficacy-v1`。

## 13. 前端流程设计

### 13.1 新步骤顺序

目标流程：

```text
1. 选择模板
2. 填写基础信息
3. 上传问卷
4. 模板要求的附加步骤（0-N 个）
5. 确认生成
```

示例：

Fix-JLK：

```text
选择模板 → 基础信息 → 上传问卷 → 选择重点问题 → 确认生成
```

江苏康彩：

```text
选择模板 → 基础信息 → 上传问卷 → 确认生成
```

### 13.2 模板选择页

模板卡片至少展示：

- 模板名称和版本；
- 报告类型名称；
- 适用品种或主题；
- 是否需要选择重点问题；
- 是否包含图表；
- 检查状态；
- 不可用原因。

选择模板后调用 requirements API。只有获取成功后才能进入下一步。

### 13.3 动态 Stepper

删除固定 `STEPS`，改为：

```ts
const steps = buildSteps(requirements);
```

固定步骤：

- `template`
- `basic`
- `source`
- `confirm`

动态步骤来自 `requirements.optional_steps`。

首期只注册：

```text
question-selector → KeyIssueQuestionStep
```

未知组件必须阻断并提示模板配置错误，不能静默跳过。

### 13.4 基础信息联动

模板选择后，基础信息页根据 requirements：

- 过滤可用品种和主题；
- 标记必填字段；
- 设置服务商默认值；
- 展示模板限制说明。

模板决定兼容范围，但不直接伪造产品或主题值。

### 13.5 上传问卷

上传后：

1. 解析问卷。
2. 用 Profile 规则检查格式。
3. 返回题目列表和样本量。
4. 如果存在动态问题选择步骤，提供题目数据。
5. 如果不存在，不自动选择任何重点题。

当前“上传后默认选择前两题”必须删除，默认选择策略只能由具体 requirements 显式声明。

### 13.6 切换模板

用户切换模板时：

- 重新加载 requirements。
- 清空旧模板专属动态参数。
- 保留仍然兼容的基础信息。
- 检查已上传问卷是否符合新 Profile。
- 不兼容时保留文件名但标记需要重新上传或重新解析。
- 将当前步骤重置到模板后的第一个有效步骤。

### 13.7 确认页

确认页只展示当前 requirements 中实际存在的内容。

江苏康彩确认页不得出现“重点问题”。

Fix-JLK 确认页展示两个已选问题及题干。

同时展示：

- 模板；
- 报告类型；
- 品种、主题、地区、时间；
- 问卷；
- 动态输入摘要；
- 输出格式。

### 13.8 右侧进度摘要

摘要项同样动态生成。禁止固定展示“已选 N / 2”。

### 13.9 草稿持久化

草稿升级为 v2：

```json
{
  "v": 2,
  "templateVersionId": "...",
  "requirementsFingerprint": "...",
  "fixedInputs": {},
  "dynamicInputs": {},
  "dataSource": {},
  "currentStepKey": "source"
}
```

恢复时：

1. 重新获取模板 requirements。
2. 对比 fingerprint。
3. 模板要求变化时清理不再合法的动态参数。
4. 不按旧步骤数字恢复，按 `currentStepKey` 恢复。

v1 草稿可以迁移基础字段，但必须重新选择模板并重新解析动态步骤。

## 14. 涉及文件

### 14.1 report-contracts 项目

项目路径：

```text
/Users/lee/Developer/PersonalProjects/个人研发项目/report-contracts
```

涉及：

```text
schemas/core/template-capability.*.schema.json
schemas/core/report-profile.*.schema.json
registry/profiles.json
profiles/fix-jlk-patient-questionnaire/v1/*
profiles/jiangsu-kangcai-patient-questionnaire/v1/*
src/report_contracts/compatibility.py
src/report_contracts/validator.py
tests/test_template_compatibility.py
tests/test_jiangsu_kangcai_semantics.py
docs/report-master-integration.md
```

### 14.2 Web 与数据库

```text
apps/web/prisma/schema.prisma
apps/web/prisma/migrations/<migration>/migration.sql
apps/web/src/app/(console)/reports/new/page.tsx
apps/web/src/app/api/templates/published/route.ts
apps/web/src/app/api/template-versions/[id]/report-requirements/route.ts
apps/web/src/app/api/report-jobs/route.ts
apps/web/src/server/report-profiles/registry.ts
apps/web/src/server/report-profiles/requirements.ts
apps/web/src/server/report-profiles/input-validation.ts
apps/web/src/server/report-profiles/types.ts
apps/web/src/server/report-jobs/schema.ts
apps/web/src/server/report-jobs/repository.ts
apps/web/src/server/report-jobs/reference-validation.ts
apps/web/src/server/templates/repository.ts
apps/web/src/worker/index.ts
apps/web/src/services/content.ts
apps/web/src/services/template.ts
```

建议拆分当前超长页面：

```text
apps/web/src/app/(console)/reports/new/
├── page.tsx
├── wizard-types.ts
├── wizard-steps.ts
├── draft-storage.ts
├── template-step.tsx
├── basic-info-step.tsx
├── questionnaire-step.tsx
├── key-issue-step.tsx
├── confirm-step.tsx
└── report-summary.tsx
```

### 14.3 content-service

```text
apps/content-service/app.py
apps/content-service/scripts/profile_registry.py
apps/content-service/profiles/fix_jlk/producer.py
apps/content-service/profiles/kangcai/producer.py
apps/content-service/profiles/kangcai/theme_library.json
apps/content-service/profiles/kangcai/content_preflight.py
apps/content-service/profiles/kangcai/question_binding.py
apps/content-service/tests/test_profile_routing.py
apps/content-service/tests/test_kangcai_content.py
```

### 14.4 template-service

```text
apps/template-service/app.py
apps/template-service/scripts/renderer_registry.py
apps/template-service/renderers/base.py
apps/template-service/renderers/fix_jlk.py
apps/template-service/renderers/kangcai.py
apps/template-service/templates/kangcai/template.docx
apps/template-service/templates/kangcai/renderer-manifest.json
apps/template-service/templates/kangcai/capability.json
apps/template-service/tests/test_renderer_registry.py
apps/template-service/tests/test_kangcai_renderer.py
```

### 14.5 共享 Schema

```text
docs/schemas/report_job_input.v2.schema.json
docs/schemas/template_capability.v2.schema.json
docs/schemas/README.md
packages/contracts/*
```

## 15. 实施顺序

### 阶段 0：冻结设计边界

交付：

- 本设计文档评审通过。
- 明确 Profile 与模板能力的责任边界。
- 明确江苏康彩内容契约基于完整 payload。

退出条件：不存在“重点问题由谁决定”等未决语义问题。

### 阶段 1：契约闭环

在 `report-contracts`：

1. 增加江苏康彩 Profile。
2. 扩展 Template Capability。
3. 为 Fix-JLK 补充重点题要求。
4. 为江苏康彩声明不需要重点题、不支持图表。
5. 增加正反例和交叉兼容测试。
6. 审核通过后标记为 published。

退出条件：机器可以回答“这个模板是否需要重点问题、支持哪个 Profile、使用哪个 renderer”。

### 阶段 2：后端能力层

1. 数据库保存 Profile、renderer 和 requirements 快照。
2. 增加 requirements API。
3. 增加 `report-job-input-v2`。
4. 服务端动态校验任务输入。
5. 用 Fix-JLK 完成第一条兼容链路。

退出条件：不依赖前端，API 已能正确接受或拒绝带/不带重点题的任务。

### 阶段 3：前端模板优先

1. 模板移动到第一步。
2. 获取 requirements 后动态构建步骤。
3. 改造确认页、摘要和草稿。
4. Fix-JLK 仍显示重点题并要求两题。
5. 使用测试模板验证无重点题流程。

退出条件：前端不存在固定五步和固定两题逻辑。

### 阶段 4：Worker 与服务路由

1. Worker 引入 producer/renderer registry。
2. content-service 支持 Profile 路由。
3. template-service 支持 renderer 路由。
4. 移除 `efficacy-v1` 默认回退。
5. 现有 Fix-JLK 完整回归。

退出条件：系统可以通过数据库模板版本决定 producer 和 renderer。

### 阶段 5：江苏康彩接入

1. 内容侧迁移解析、绑定、preflight 和 payload 构建。
2. 输出标准江苏康彩信封。
3. 模板侧迁移原型块 renderer 和最终验证。
4. 注册七个固定主题。
5. 完成真实问卷端到端测试。

退出条件：江苏康彩模板不显示重点题，七个主题可生成并通过最终 Word 校验。

### 阶段 6：兼容清理

1. 统计 v1 API 和 legacy Job 使用情况。
2. 删除 Worker 的旧模板硬编码。
3. 评估移除旧列和旧草稿结构。
4. 更新开发和运维文档。

## 16. 测试计划

### 16.1 契约测试

- 江苏康彩完整正例通过。
- 缺少维度、题目表格或总结时失败。
- Fix-JLK 模板与江苏康彩 Profile 交叉检查失败。
- 江苏康彩模板与 Fix-JLK Profile 交叉检查失败。
- Fix-JLK 要求两题。
- 江苏康彩不接受重点问题内容路径作为必需字段。

### 16.2 API 测试

- 已发布模板返回正确 requirements。
- 未发布模板不可创建任务。
- Profile 不存在时失败。
- renderer 未注册时失败。
- Fix-JLK 无重点题时失败。
- Fix-JLK 重点题不是两题时失败。
- 江苏康彩不提供重点题时成功。
- 绕过前端提交非法动态参数时后端拒绝。

### 16.3 前端测试

- 第一步为模板选择。
- 未选模板不能继续。
- Fix-JLK 显示重点问题步骤。
- 江苏康彩不显示重点问题步骤。
- 切换模板会清除失效重点题。
- 确认页不展示不存在的动态输入。
- 恢复草稿时按 step key 而不是数字恢复。

### 16.4 Worker 测试

- Profile 路由到正确 producer。
- renderer 路由到正确实现。
- 未注册 Profile/renderer 明确失败。
- 不存在 `efficacy-v1` 静默回退。
- 内容 Schema 不匹配时不进入渲染。
- 模板不兼容时不进入渲染。

### 16.5 服务测试

Fix-JLK：

- 现有测试全部通过。
- 旧内容可包装为公共信封。
- 现有 Word 输出无回归。

江苏康彩：

- 当前 Skill 的 39 项测试迁移后继续通过。
- 七个主题均有契约正例。
- 至少两个真实问卷完成端到端测试。
- 问题重排仍按 source question number 绑定。
- `1%` 不会变成 `100%`。
- 表格篡改和题目错位会被最终验证拒绝。

## 17. 验收标准

### 17.1 产品验收

- 新建报告第一步是选择模板。
- Fix-JLK 模板显示“选择重点问题”，且必须恰好选择两题。
- 江苏康彩模板不显示重点问题步骤。
- 步骤数量和右侧摘要随模板动态变化。
- 切换模板不会保留不适用的重点题。
- 确认页准确展示当前任务要求。

### 17.2 契约验收

- 江苏康彩 Profile 已注册并发布。
- 三个 Profile 均有内容 Schema、字段目录和模板能力声明。
- 模板能力能够机器表达重点题要求。
- 错误 Profile、版本、Schema 或 renderer 组合被拒绝。

### 17.3 后端验收

- `key_issue_question_refs` 不再是所有任务的全局必填项。
- 服务端按模板能力验证动态输入。
- ReportJob 保存 Profile 和 requirements 快照。
- 已发布模板列表不返回未通过能力检查的模板。
- Worker 中不存在固定 `template_id: efficacy-v1`。
- template-service 不再只支持一个 manifest。

### 17.4 服务边界验收

- content-service 不生成 Word。
- template-service 不解析问卷、不调用 LLM。
- 江苏康彩 renderer 只消费已验证的完整内容信封。
- 最终 Word 验证失败时不产生可下载文件。

### 17.5 回归验收

- 现有 Fix-JLK 报告生成、诊断和下载正常。
- 历史任务可查看和下载。
- v1 兼容入口在迁移期可用。
- 所有 TypeScript 类型检查、Python 测试和前端测试通过。

## 18. 风险与控制

### 18.1 模板能力与渲染 manifest 混淆

风险：继续把两类信息放进一个 `manifest` JSON。

控制：数据库和文件层明确区分 `capability` 与 `renderer-manifest`。

### 18.2 前端动态化过度

风险：演变为任意低代码表单引擎。

控制：首期只有白名单组件 `question-selector`，其余基础字段仍由固定页面实现。

### 18.3 Profile 粒度失控

规则：

- 仅版式变化：同一 Profile，不同模板。
- 可选章节变化：同一 Profile，由模板声明 required content paths。
- 章节语义或生成逻辑明显不同：新 Profile。

江苏康彩属于新 Profile。

### 18.4 旧任务被新模板行为影响

控制：ReportJob 保存 Profile、renderer 和 requirements 快照。

### 18.5 大爆炸迁移

控制：先用 Fix-JLK 验证新基础设施，再接江苏康彩；旧 v1 保留兼容入口。

## 19. 建议执行方式

本方案应拆成三个可独立审核的实施项目：

1. **契约项目**  
   在 `report-contracts` 增加江苏康彩 Profile，并升级模板能力契约。

2. **报告大师多 Profile 基础设施项目**  
   完成数据库、API、Worker、服务路由和模板优先动态向导，但先只跑 Fix-JLK。

3. **江苏康彩接入项目**  
   迁移内容 producer、renderer、模板资产、固定主题库和端到端测试。

每个项目必须独立形成：

- 设计或实施计划；
- 测试门禁；
- 可回滚提交；
- 审核报告。

不要把三个项目交给一个 AI 在一次无检查的长任务中同时完成。

## 20. 最终决策摘要

采用以下顺序：

```text
契约闭环
→ 后端 requirements 与任务校验
→ 前端模板优先动态向导
→ Worker/content/template 多 Profile 路由
→ 江苏康彩接入
→ 旧硬编码清理
```

最重要的约束：

```text
模板选择决定任务要求；
Profile 决定内容语义；
后端决定是否合法；
前端只负责呈现；
Worker 只按已注册 ID 路由。
```

