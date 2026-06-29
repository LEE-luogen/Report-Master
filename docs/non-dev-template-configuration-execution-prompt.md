# 执行提示词：非研发模板配置优化

你是「报告大师」项目的工程协作者。你的任务是把现有系统从“工程人员配置模板”优化为“非研发人员也能配置模板、生成报告”的产品体验。

## 背景

项目路径：

```text
/Users/lee/Developer/PersonalProjects/个人研发项目/报告大师
```

系统架构：

```text
Web (Next.js) → BullMQ Queue → Worker (Node.js)
                                   ├── content-service (Python FastAPI)
                                   └── template-service (Python FastAPI)
```

当前问题：

1. 前端把大量工程概念暴露给用户，例如 `placeholder`、`binding_path`、`contract_version`、`payload path`、`q01/q02`。
2. 非研发人员无法独立完成 Word 模板配置。
3. content-service 的 Skill 已有强规则、预检、局部重试、诊断能力，但 Web 没有产品化这些能力。
4. 模板配置页像字段绑定工具，不像业务人员能理解的“模板体检”和“样例预览”工具。
5. 新建报告页要求用户手填重点问题题号，而不是从解析后的问卷题目中选择。

优化方案文档已经写好，必须先完整阅读：

```text
docs/non-dev-template-configuration-optimization-plan.md
```

## 目标

把报告大师优化为以下体验：

```text
上传问卷 → 系统识别题目 → 选择重点问题 → 选择可用模板 → 生成报告
```

模板配置人员的体验：

```text
上传 Word 模板 → 模板体检 → 自动匹配报告内容 → 修复缺失位置 → 样例预览 → 发布模板
```

研发概念必须下沉到高级模式、日志和诊断包中。默认用户界面不应出现：

- `placeholder`
- `binding_path`
- `contract_version`
- `payload`
- `artifact`
- `preflight`
- `q01/q02`
- `field.meta.product`
- `sections.preface.content`

除非用户进入“高级模式”。

## 必须遵守的实施原则

1. 先读现有代码，再改代码。
2. 保持现有架构，不重写系统。
3. 优先做能形成闭环的最小改造，不做大而全的重构。
4. 不删除底层契约；只把底层契约从默认用户界面中隐藏。
5. Web 负责业务语言，service 负责规则和执行，Worker 负责异步状态。
6. 所有新增用户文案必须面向非研发人员。
7. 失败信息必须告诉用户下一步该做什么。
8. 保留高级模式，用于实施人员或研发人员追踪字段路径和底层 manifest。
9. 不要在用户界面用营销式说明；这是 B 端生产工具，要清晰、克制、可操作。

## 需要重点阅读的文件

产品与方案：

```text
README.md
docs/dev-plan.md
docs/non-dev-template-configuration-optimization-plan.md
docs/schemas/README.md
```

Web：

```text
apps/web/src/app/(console)/reports/new/page.tsx
apps/web/src/app/(console)/reports/[jobId]/page.tsx
apps/web/src/app/(console)/templates/page.tsx
apps/web/src/app/(console)/templates/template-list-client.tsx
apps/web/src/app/(console)/templates/[templateId]/placeholders/page.tsx
apps/web/src/app/(console)/templates/[templateId]/placeholders/placeholder-designer-client.tsx
apps/web/src/app/api/data-sources/route.ts
apps/web/src/app/api/report-jobs/route.ts
apps/web/src/app/api/template-versions/route.ts
apps/web/src/server/data-sources/repository.ts
apps/web/src/server/templates/repository.ts
apps/web/src/worker/index.ts
```

content-service：

```text
apps/content-service/SKILL.md
apps/content-service/app.py
apps/content-service/scripts/parse_questionnaire.py
apps/content-service/scripts/build_structured_content.py
```

template-service：

```text
apps/template-service/app.py
apps/template-service/scripts/manifest_builder.py
apps/template-service/scripts/template_preflight.py
apps/template-service/templates/efficacy/manifest.json
```

## 实施范围

按阶段执行。每个阶段都要形成可验证的结果。

### 阶段 1：前端语言降噪

目标：默认界面不再暴露工程词。

改造点：

1. 报告详情页：
   - “执行时间线”改为“生成进度”。
   - “产物文件”改为“生成文件”。
   - 技术状态翻译为业务状态：
     - `queued` → 等待生成
     - `parsing` → 读取问卷
     - `generating_content` → 生成报告内容
     - `rendering_template` → 填充 Word 模板
     - `validating` → 检查报告文件
     - `completed` → 已完成
     - `failed/content_failed/template_failed` → 生成失败
   - 错误信息展示“下一步建议”。
   - 错误码只在高级详情中展示。

2. 模板列表页：
   - “预检状态”改为“检查状态”。
   - “占位符”入口改为“模板体检”或“配置模板”。
   - 上传说明改为“上传 Word 模板，系统会检查可填充的位置”。

3. 模板配置页：
   - 默认显示普通模式。
   - 普通模式使用业务语言：
     - 占位符 → 模板填充位置
     - 字段树 → 报告内容
     - 绑定内容路径 → 填充内容
     - 缺失策略 → 内容缺失时
   - 保留“高级模式”切换，进入后才显示字段路径和原始 key。

验收：

- 默认界面不出现 `binding_path`、`contract_version`、`payload`。
- 高级模式仍可追踪底层字段。

### 阶段 2：问卷解析前置与重点问题选择

目标：用户不再手填 `q01, q02`。

改造点：

1. 上传问卷后解析 Excel，返回题目列表。
2. 新建报告页展示题目清单：
   - 题号显示为“第 1 题”，不显示 `q01`。
   - 展示题干。
   - 展示样本量或选项统计摘要。
3. 重点问题改为勾选 2 题。
4. 提交时内部转换为 `key_issue_question_refs`。
5. 如果暂时无法完整前置解析，可以先复用 dataSource 解析结果或新增轻量 API，但用户界面必须先改成“选择题目”的模型。

验收：

- 用户不需要输入内部题号即可创建报告任务。
- 提交给 `/api/report-jobs` 的 payload 仍保持现有契约。

### 阶段 3：模板体检普通模式

目标：让实施人员能理解模板缺什么、哪里可以填。

改造点：

1. 在模板详情或配置页增加“模板体检结果”。
2. 将扫描到的占位符转换为业务条目：
   - 报告标题
   - 品种名称
   - 地区
   - 调研时间
   - 样本量
   - 前言
   - 项目背景
   - 问卷结果分析
   - 重点问题分析
   - 总结
   - 建议
   - 附件
3. 每个条目显示：
   - 状态：已识别 / 需确认 / 需修复
   - Word 中出现次数
   - 是否必需
   - 用户动作
4. 技术 key 和 binding path 只放到高级展开中。

验收：

- 非研发人员能从页面判断模板是否可发布。
- 页面上每个失败项都有可执行修复建议。

### 阶段 4：错误翻译层

目标：底层错误转成用户动作。

改造点：

1. 新增错误翻译模块，建议放在 Web server 层，例如：

```text
apps/web/src/server/diagnostics/user-message.ts
```

2. 输入：
   - errorCode
   - errorMessage
   - details
   - phase

3. 输出：
   - title
   - description
   - action
   - owner: `user | template_user | developer`
   - technicalDetails

4. 覆盖至少这些错误：
   - `SOURCE_PARSE_FAILED`
   - `CONTENT_PREFLIGHT_FAILED`
   - `CONTENT_GENERATION_FAILED`
   - `TEMPLATE_PREFLIGHT_FAILED`
   - `TEMPLATE_RENDER_FAILED`
   - `MISSING_PLACEHOLDER`
   - `INVALID_PLACEHOLDER`
   - `MISSING_PAYLOAD_PATH`
   - `MISSING_CHART_PART`

验收：

- 报告详情页和模板体检页展示用户动作，不只展示错误码。
- 高级详情可查看原始错误。

## 推荐先做的最小闭环

如果时间有限，优先完成下面这个闭环：

1. 前端文案降噪。
2. 报告详情页业务状态和错误建议。
3. 模板配置页普通模式/高级模式。
4. 新建报告页把重点问题输入框替换为“题目选择模型”。

这四项完成后，系统就从“研发工具”明显转向“业务工具”。

## 测试与验证

至少运行：

```bash
cd apps/web
npm run typecheck
npm run prisma:validate
```

如果改了 Python service，运行对应测试：

```bash
cd apps/content-service
python3 -m pytest -q
```

```bash
cd apps/template-service
python3 -m pytest -q
```

如果 `npm run lint` 因既有问题失败，需要说明失败位置是否与本次改动相关。不要把无关 lint 问题混入本次任务，除非它阻塞构建。

## 交付要求

最终交付需要说明：

1. 改了哪些用户可见流程。
2. 哪些工程概念被隐藏到了高级模式。
3. Skill 能力如何被产品化。
4. 哪些 API 或数据结构被新增或复用。
5. 运行了哪些验证命令，结果如何。
6. 如果有未完成项，明确剩余风险和下一步。

## 禁止事项

1. 不要删除现有 schema。
2. 不要破坏 `report-job-input-v1`、`structured_content.v1`、`template-placeholder-v1` 的内部契约。
3. 不要把 Skill 规则硬编码散落到多个前端组件里。
4. 不要让默认用户界面继续展示字段路径。
5. 不要把失败包装成成功。
6. 不要为了文案优化牺牲诊断可追踪性；高级模式必须保留底层信息。
7. 不要大规模重写 Worker 或两个 Python service，除非当前阶段明确需要。

## 最终判断标准

完成后，一个非研发模板配置人员应该能完成：

```text
上传 Word 模板 → 看懂模板检查结果 → 按提示修 Word → 生成样例 → 发布模板
```

一个业务用户应该能完成：

```text
上传问卷 → 看懂题目识别结果 → 勾选重点问题 → 选择模板 → 生成报告
```

整个过程中，他们不需要理解字段路径、schema 版本、payload 结构或内部题号。
