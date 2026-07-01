# 康彩 v2“生成优先、人工复核”实施方案

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Do not dispatch subagents unless the user explicitly requests parallel agents. Use the checkboxes to track progress.

**Goal:** 只有结构缺失、事实冲突、配置错误或无法渲染时阻止报告；字数、段数和文案质量问题必须列出，但仍生成、预览和下载 DOCX，交给人工修改。

**Architecture:** JSON Schema 只守住可消费结构。共享 runtime 维护唯一的质量策略，preflight 把质量问题写入 warnings；现有 Worker 使用 `review_required` 完成渲染和下载，不新增状态、不增加康彩业务分支。

**Tech Stack:** Python 3.14、jsonschema、pytest、FastAPI、Next.js/TypeScript、Node 内置 test runner、DOCX/OOXML。

---

## 1. 用户验收标准

报告满足以下条件即可使用：

1. 大纲、章节顺序和每道题的位置与模板一致。
2. 每个必要章节和题目都有可读内容；允许篇幅偏短、条数偏少、措辞需要润色。
3. 产品、地区、调查周期、有效样本数、题目、选项、人数和百分比不能被 AI 篡改。
4. 自动检查列出问题位置、实际情况、建议标准和人工修改方法。
5. 有质量问题时任务状态为 `review_required`，但仍可预览和下载。

### Blocker：必须阻止

- JSON 不能解析或顶层不是对象。
- `meta/overview/background/objectives/question_analysis/summary` 缺失、类型错误或没有任何可渲染内容。
- 服务端权威元数据缺失或冲突。
- 题目缺失、错绑、错题号或与主题库完全不一致。
- 人数、百分比、总样本数不自洽，或正文引用问卷中不存在的具体数据。
- Profile、Schema、format、renderer、模板或模板能力不匹配。
- DOCX 不能生成、不能打开或最终完整性校验失败。

### Warning：列出但继续生成

- overview、background、objectives、intro、insights、summary 偏短或偏长。
- background、objectives、insights、summary 列表条数偏离建议范围，但至少有一项内容。
- category label 偏短、偏长、重复或不统一。
- 量化描述不足、文案重复或空泛。
- 营销化、绝对化或不妥的医疗结论措辞。

模型 repair 只处理解析、类型、required 和额外字段等结构错误；不得为了消除 Warning 反复调用模型。

---

## 2. 强制边界

- 继续使用已有 `review_required`，禁止新增 `completed_with_warnings`。
- 不修改通用 Worker 路由来识别康彩名称、Profile ID 或 renderer ID。
- 不把事实错误降级为 warning，也不静默吞掉 blocker。
- 质量阈值只能存在于一个共享策略模块，禁止 Schema、prompt、preflight 和测试各存一份。
- 不处理 AGENTS.md 中 I1/I4/I7、既有 Web lint 和无关脚本修改。
- 保留当前工作区其他人的 `scripts/dev-*.sh`、`.runtime/`、`.trae/` 和另一 worktree 状态，不回滚、不整理、不混入提交。
- 本次不扩展更多题号格式，只支持已知的 `1.`、`1．`、`1、`、`1)`、`1,`、`1：`、`第1题：`。
- 不改变报告四章大纲、模板和 renderer。

---

## 3. 当前基线与未解决问题

执行前运行并记录：

```bash
git status --short
git branch --show-current
git rev-parse --short HEAD
git worktree list
git branch --all
git stash list
```

已知基线：主工作区分支 `chore/phase-6-routing-cleanup`，HEAD `48d02d5`，五个目标 Python 文件存在未提交修改。

必须解决：

1. prompt 实际输出 `objectives: 3–5–5–5 条`、`insights: 3–4–4–4 段`。
2. 名为带序号 E2E 的测试没有给题干添加序号。
3. input Schema 把建议字数和条数作为硬错误。
4. runtime preflight 把文案质量问题加入 errors，导致 envelope 构建失败。
5. prompt、Schema 和 preflight 仍保存重复阈值。
6. 没有“有警告但仍渲染并下载”的康彩完整测试。
7. 没有当前 HEAD 上的全新真实模型完整 E2E。

---

## 4. 文件职责

### 新建

- `packages/jskc-runtime/src/jskc_runtime/quality_policy.py`：质量建议范围和 warning code 的唯一来源。
- `packages/jskc-runtime/tests/test_warning_first_policy.py`：硬错误、软警告、envelope、DOCX 行为测试。

### 修改

- `packages/jskc-runtime/src/jskc_runtime/schemas/report-content-input.schema.json`：只保留结构、类型、required 和非空底线。
- `packages/jskc-runtime/src/jskc_runtime/content_preflight.py`：事实错误进入 errors；质量问题进入 warnings。
- `packages/jskc-runtime/src/jskc_runtime/api.py`：有 warning 时 envelope quality 为 `review_required`。
- `apps/content-service/profiles/kangcai/producer_v2.py`：prompt 从质量策略读取；repair 只处理结构错误；修正范围格式。
- 两个现有 Python 测试文件：补 warning-first 和真正带序号的 E2E。
- Web input Schema 副本：只能通过同步工具更新。
- `review-plan.md`、`review-summary.md`：改为新的验收口径和当前证据。

### 禁止修改

- Worker 状态机、下载许可和 Workbench 基础逻辑；它们已支持 `review_required`。
- `content.schema.json`；最终 envelope 仍必须满足稳定渲染结构。
- DOCX 模板、renderer 和报告大纲。

---

## 5. Task 1：建立质量策略 SSOT

- [ ] 在 `test_warning_first_policy.py` 先写失败测试，断言建议范围包括：overview 120–300、background 2 段且每段 100–320、objectives 3–5 条且每条 20–140、intro 40–160、label 2–12、insights 3–4 段且每段 50–220、overall 80–300，以及 summary 四类建议条数。
- [ ] 运行 `.venv/bin/python -m pytest packages/jskc-runtime/tests/test_warning_first_policy.py -q`，确认因模块不存在而失败。
- [ ] 创建 `quality_policy.py`，导出 `QUALITY_RANGES` 和稳定 code：`CONTENT_LENGTH_REVIEW`、`CONTENT_COUNT_REVIEW`、`CATEGORY_LABEL_REVIEW`、`QUANTIFICATION_REVIEW`、`WORDING_REVIEW`。
- [ ] 策略模块不得保存 Schema required、题目绑定或元数据规则。
- [ ] 测试通过后只提交策略模块和测试：`git commit -m "feat(runtime): define canonical report quality policy"`。

---

## 6. Task 2：Schema 只负责可消费结构

- [ ] 先写测试：结构完整但每项只有一个短句时 Schema 通过；缺章节、错误类型、空字符串、空数组、空题目分析或缺少题内字段时失败。
- [ ] 必填字符串统一保留 `minLength: 1`，删除质量型 maxLength。
- [ ] 必填数组统一保留 `minItems: 1`，删除建议数量的 maxItems。
- [ ] `question_analysis` 保留对象类型、patternProperties、题内 required 和 additionalProperties=false；题目集合完整性由主题绑定检查。
- [ ] summary 五个字段继续 required；各列表至少一个可渲染对象，title/body/actions 非空。
- [ ] 运行同步工具，禁止手改 Web 副本：

```bash
.venv/bin/python packages/jskc-runtime/tools/sync_jskc_contracts.py
.venv/bin/python packages/jskc-runtime/tools/sync_jskc_contracts.py --check
```

- [ ] 运行 Schema/Profile 测试后提交：`git commit -m "refactor(runtime): reserve input schema for blocking structure"`。
- [ ] 这是向后兼容的放宽，Profile 继续使用 v2，不升版本。

---

## 7. Task 3：Preflight 分类而非一律失败

- [ ] 先写测试：短 intro、少一段 insight、summary 条数偏少、label 重复和不妥措辞都返回 `passed=True/errors=[]/warnings!=[]`。
- [ ] 同时验证缺题、错绑、meta 冲突、虚假百分比和人数比例不自洽仍返回 `passed=False/errors!=[]`。
- [ ] `_check_length`、建议条数、label 质量、量化覆盖、重复 filler 和 banned wording 只追加到 warns。
- [ ] binding、meta、numeric consistency 和引用数据真实性只追加到 errs。
- [ ] 每个 warning 必须包含 `code/severity/location/actual/expected/fix/message`，severity 固定为 `review_required`。
- [ ] `passed` 只由 `not errs` 决定；禁止把最终 errs 整体降级，否则会放过事实错误。
- [ ] `api.build_envelope()` 在 blocker 时继续抛 `ContentPreflightError`；成功时有 warning 则设置：

```python
quality = {
    "status": "review_required" if warnings else "passed",
    "errors": [],
    "warnings": warnings,
    "binding": preflight.get("binding", {}),
}
```

- [ ] 运行 runtime pipeline/phase9 测试后提交：`git commit -m "feat(runtime): downgrade report quality findings to warnings"`。

---

## 8. Task 4：Producer 不再为质量阈值 repair

- [ ] 测试必须精确断言完整 prompt 行，不能只判断数字出现：

```python
assert "- objectives: 3–5 条，每条 20–140 字" in system
assert "- insights（每道题 3–4 段）: 每段 50–220 字" in system
assert "3–5–5–5" not in system
assert "3–4–4–4" not in system
assert "建议范围" in system
assert "不会阻止报告生成" in system
```

- [ ] 删除 `_schema_min_max()`；Schema 不再保存质量阈值，prompt 从 `QUALITY_RANGES` 读取。
- [ ] 使用单一范围格式器：相同上下限显示单值，否则显示 `lo–hi`；禁止将已格式化范围再次拼接。
- [ ] prompt 把字数和条数称为“建议范围”，不得写“低于直接失败”。
- [ ] JSON 解析失败、类型、required、additionalProperties 等结构错误允许 repair；质量 warning 不 repair。
- [ ] `_MAX_SCHEMA_REPAIR_ATTEMPTS` 恢复为 2；服务端权威字段错误仍立即失败。
- [ ] 测试短但非空的完整 JSON 第一次即 completed，`_repair_json_draft` 调用 0 次。
- [ ] 运行康彩 content-service 专项测试后提交：`git commit -m "fix(content): generate kangcai drafts despite quality warnings"`。

---

## 9. Task 5：真正验证题干序号

- [ ] 恢复 `question_binding.py` 原有可读中文常量和消息，只保留前缀剥离相关业务修改，去掉无意义 Unicode escape diff。
- [ ] E2E 解析 master 问卷后，必须对每道题执行 `q["text"] = f'{q["number"]}.{q["text"]}'`。
- [ ] 测试不能停在 `run_preflight()`；必须调用 `build_envelope()`，验证全部 binding 均 `prefix_stripped=True`，且 envelope 可构建。
- [ ] 保留负例：错误题号、交换题干失败；`1型糖尿病`、`1.5mg` 不剥离。
- [ ] 运行 `test_kangcai_pipeline.py` 后提交：`git commit -m "fix(runtime): bind safely numbered questionnaire stems"`。

---

## 10. Task 6：证明警告不阻拦 DOCX 和下载

- [ ] 构造结构完整但 intro/insights 偏短、summary 条数偏少的内容。
- [ ] 断言 `build_envelope()` 成功、`quality.status=review_required`、warnings 含定位和人工修改建议。
- [ ] 调用 `render_validated()` 生成 DOCX，打开 ZIP 并解析 `word/document.xml`，验证四章存在且文件完整。
- [ ] 运行 Web 既有 review_required 测试：

```bash
cd apps/web
node --import tsx --import tsconfig-paths/register --test \
  src/server/report-workspace/build-workspace.test.ts \
  src/server/report-workspace/timeline.test.ts \
  'src/app/api/report-jobs/[jobId]/download/handler.test.ts'
```

- [ ] 证明 review_required 在 Workbench 显示警告、最终步骤不是 failed、有 outputDocxUrl 时下载返回 200。
- [ ] 不新增 Worker 代码；如果现有测试失败，先定位现有契约不一致，再做最小修复并单独说明。
- [ ] 提交：`git commit -m "test(runtime): render reports with review warnings"`。

---

## 11. Task 7：全量守门和真实任务

### 当前 HEAD 验证

逐条执行，不得使用历史结果：

```bash
git diff --check
.venv/bin/python packages/jskc-runtime/tools/sync_jskc_contracts.py --check
.venv/bin/python -m pytest packages/jskc-runtime/tests -q
.venv/bin/python -m pytest apps/content-service/tests/test_kangcai_v2_valid_count.py apps/content-service/tests/test_kangcai_v2_api.py -q
.venv/bin/python -m pytest apps/content-service/tests -q
bash scripts/tests/test-dev-scripts.sh
cd apps/web
npm run lint
npm run typecheck
node --import tsx --import tsconfig-paths/register --test $(find src -name '*.test.ts' -print)
npm run build
```

每条命令记录 exit code、passed、failed、skipped、excluded。外部 API 连接失败必须单独标记，不得写成通过。

### 正式启动

只能从主工作区启动：

```bash
./scripts/dev-down.sh
./scripts/dev-up.sh --check
./scripts/dev-up.sh
./scripts/dev-status.sh
```

`dev-status.sh` 必须确认 branch、HEAD、cwd、PID 和四个服务都属于当前代码。

### 全新真实模型任务

- [ ] 创建新任务，不复用旧 task ID。
- [ ] 验证上传、解析、AI 生成、preflight、预览、模板渲染、最终校验和下载。
- [ ] 记录 task ID、commit SHA、模型、response format、repair 次数、warnings 数量、诊断和 DOCX 路径、最终状态与下载 HTTP 状态。
- [ ] 打开 DOCX，确认四章、大纲、题目、关键元数据和文件完整性。
- [ ] 真实任务无 warning 时不得伪称验证了 warning 分支；warning 分支由确定性离线 E2E 证明。

### 冻结条件

以下全部满足后冻结康彩 v2，不再继续优化：

- 正常真实任务成功并可下载。
- 确定性 warning E2E 仍能生成、预览和下载。
- 结构与事实负例仍明确失败。
- 当前 HEAD 测试证据已记录。
- review 文档不再把 warning 写成失败，也不把局部阶段写成完整 E2E。

---

## 12. 最终交接格式

交付报告必须列出：工作目录、分支、HEAD、dirty 状态；blocker/warning 分类；修改理由；每条验证命令结果；真实 task ID/model/format/artifact；剩余未完成项。

最终允许的任务行为只有三种：

- `completed`：无质量警告，可下载。
- `review_required`：有质量警告，可预览、可下载、可人工修改。
- `*_failed`：仅结构、事实、配置、渲染或文件完整性失败。

目标工作流：

```text
AI 生成 → 自动检查 → 有问题则 review_required → 仍生成并下载 DOCX → 人工修改
```

禁止回到：

```text
AI 生成 → 一两字不达标 → 整份失败 → 反复调用模型
```
