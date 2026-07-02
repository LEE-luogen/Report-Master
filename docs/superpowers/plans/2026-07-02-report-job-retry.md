# Report Job Retry Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 为失败报告增加“重新生成”，复用原任务快照创建一条可审计、幂等的新任务并立即入队。

**Architecture:** 使用专用 retry API 在服务端复制原任务，避免前端重建输入或读取最新配置。数据库自关联保存来源，唯一 request ID 保证幂等；UI 只负责确认、提交和跳转。

**Tech Stack:** Next.js App Router、TypeScript、Prisma/PostgreSQL、BullMQ、React、Node test runner。

---

## 开始前基线

- [ ] 阅读根目录 `AGENTS.md`、设计文档 `docs/superpowers/specs/2026-07-02-report-job-retry-design.md`、`apps/web/package.json` 和现有 API 测试模式。
- [ ] 执行并记录：

```bash
git status --short
git branch --show-current
git rev-parse --short HEAD
git worktree list
git branch --all
git stash list
```

- [ ] 当前已有 `packages/jskc-runtime/**` 修改和未跟踪运行文件，必须保留；本功能仅修改 Web、Prisma migration 和本文档列出的文件。

## 文件结构

- Modify: `apps/web/prisma/schema.prisma` — retry 自关联和幂等键。
- Create: `apps/web/prisma/migrations/20260702093000_add_report_job_retry/migration.sql` — 数据库迁移。
- Modify: `apps/web/src/server/report-jobs/repository.ts` — 查询来源、幂等创建、记录事件。
- Create: `apps/web/src/server/report-jobs/retry.ts` — 纯业务规则、复制字段和允许状态。
- Create: `apps/web/src/server/report-jobs/retry.test.ts` — 领域规则和复制边界测试。
- Create: `apps/web/src/app/api/report-jobs/[jobId]/retry/route.ts` — HTTP、队列投递及失败收敛。
- Create: `apps/web/src/app/api/report-jobs/[jobId]/retry/route.test.ts` — API 契约与幂等测试。
- Modify: `apps/web/src/app/(console)/reports/[jobId]/diagnostics-panel.tsx` — 现有风格按钮和确认弹窗。
- Modify: `apps/web/src/app/(console)/reports/[jobId]/report-workbench.tsx` — 传入任务状态、ID 与重试动作。
- Create: `apps/web/src/app/(console)/reports/[jobId]/retry-report-button.test.ts` — UI 行为测试；若项目没有 React DOM 测试环境，则将可见性和状态判断提取为纯函数并用 Node test runner 测试。

### Task 1: 数据模型与迁移

- [ ] **Step 1: 先写 Prisma 模型预期**

在 `ReportJob` 增加：

```prisma
retryOfJobId  String? @map("retry_of_job_id")
retryRequestId String? @unique @map("retry_request_id")

retryOf    ReportJob?  @relation("ReportJobRetries", fields: [retryOfJobId], references: [id], onDelete: SetNull)
retryJobs  ReportJob[] @relation("ReportJobRetries")

@@index([retryOfJobId])
```

- [ ] **Step 2: 创建非破坏性 migration**

迁移只增加两列、唯一索引、普通索引和自引用外键；不得修改既有状态枚举或历史数据。

```sql
ALTER TABLE "report_jobs" ADD COLUMN "retry_of_job_id" TEXT;
ALTER TABLE "report_jobs" ADD COLUMN "retry_request_id" TEXT;
CREATE UNIQUE INDEX "report_jobs_retry_request_id_key" ON "report_jobs"("retry_request_id");
CREATE INDEX "report_jobs_retry_of_job_id_idx" ON "report_jobs"("retry_of_job_id");
ALTER TABLE "report_jobs" ADD CONSTRAINT "report_jobs_retry_of_job_id_fkey"
  FOREIGN KEY ("retry_of_job_id") REFERENCES "report_jobs"("id")
  ON DELETE SET NULL ON UPDATE CASCADE;
```

- [ ] **Step 3: 验证 Prisma**

```bash
cd apps/web
npx prisma validate
npm run prisma:generate
npm run typecheck
```

预期：三条命令退出码均为 0。

- [ ] **Step 4: 提交垂直检查点**

```bash
git add apps/web/prisma/schema.prisma apps/web/prisma/migrations/20260702093000_add_report_job_retry/migration.sql
git commit -m "feat(web): track report job retries"
```

### Task 2: 重试领域逻辑

- [ ] **Step 1: 写失败测试**

创建纯函数测试，覆盖允许状态和复制边界：

```ts
assert.equal(isRetryableStatus("failed"), true);
assert.equal(isRetryableStatus("content_failed"), true);
assert.equal(isRetryableStatus("template_failed"), true);
assert.equal(isRetryableStatus("completed"), false);

const clone = buildRetryCreateInput(source, "request-uuid");
assert.equal(clone.retryOfJobId, source.id);
assert.equal(clone.retryRequestId, "request-uuid");
assert.deepEqual(clone.jobInputs, source.jobInputs);
assert.deepEqual(clone.requirementsSnapshot, source.requirementsSnapshot);
assert.equal(clone.status, "queued");
assert.equal("errorCode" in clone, false);
assert.equal("outputDocxUrl" in clone, false);
```

- [ ] **Step 2: 确认测试以缺少实现失败**

```bash
cd apps/web
node --import tsx --import tsconfig-paths/register --test src/server/report-jobs/retry.test.ts
```

预期：FAIL，提示模块或导出不存在。

- [ ] **Step 3: 实现纯函数**

`retry.ts` 导出：

```ts
export const RETRYABLE_STATUSES = new Set([
  "failed",
  "content_failed",
  "template_failed",
]);

export function isRetryableStatus(status: string): boolean {
  return RETRYABLE_STATUSES.has(status);
}

export function buildRetryCreateInput(source: RetrySourceJob, requestId: string) {
  return {
    title: source.title,
    themeId: source.themeId,
    productId: source.productId,
    templateVersionId: source.templateVersionId,
    dataSourceId: source.dataSourceId,
    region: source.region,
    surveyPeriod: source.surveyPeriod,
    keyIssueQuestionRefs: source.keyIssueQuestionRefs,
    serviceUnit: source.serviceUnit,
    validCount: source.validCount,
    outputFormat: source.outputFormat,
    remark: source.remark,
    createdById: source.createdById,
    profileId: source.profileId,
    profileVersion: source.profileVersion,
    contentSchema: source.contentSchema,
    rendererId: source.rendererId,
    jobInputs: source.jobInputs,
    requirementsSnapshot: source.requirementsSnapshot,
    retryOfJobId: source.id,
    retryRequestId: requestId,
    status: "queued" as const,
  };
}
```

不得复制 URL、错误、诊断、timings、started/completed/failed 时间或事件。

- [ ] **Step 4: 运行测试并提交**

```bash
cd apps/web
node --import tsx --import tsconfig-paths/register --test src/server/report-jobs/retry.test.ts
git add src/server/report-jobs/retry.ts src/server/report-jobs/retry.test.ts
git commit -m "feat(web): define report retry snapshot rules"
```

### Task 3: 幂等创建与 Retry API

- [ ] **Step 1: 写 API 失败测试**

为 route handler 注入 `findSourceJob`、`findByRequestId`、`createRetryJob`、`enqueue`、`markEnqueueFailed`，覆盖：

```text
404 原任务不存在或不属于当前用户
409 原任务状态不可重试
422 request_id 不是 UUID
409 数据源文件不可用
503 队列未配置
201 首次创建并入队
200 相同 request_id 返回已有任务且不再次入队
503 入队失败，同时新任务变为 failed/QUEUE_ENQUEUE_FAILED
```

- [ ] **Step 2: 确认测试失败**

```bash
cd apps/web
node --import tsx --import tsconfig-paths/register --test 'src/app/api/report-jobs/[jobId]/retry/route.test.ts'
```

- [ ] **Step 3: 实现 repository 方法**

增加：

```ts
findRetryJobByRequestId(requestId: string)
createRetryReportJob(sourceJobId: string, requestId: string)
```

创建必须在事务内再次读取来源任务和状态，并写入两条事件：新任务 `retry_queued` 指向原任务，原任务 `retry_created` 指向新任务。捕获唯一键冲突后查询并返回已有任务。

- [ ] **Step 4: 实现 API**

请求体使用：

```ts
const RetryRequestSchema = z.object({ request_id: z.string().uuid() });
```

响应沿用 `ok/fail/newRequestId`。队列任务名仍为 `report.generate`，payload 为 `{ reportJobId: newJob.id }`，BullMQ `jobId` 使用新任务 ID。不得调用 `handleV1Input`、`handleV2Input` 或 `buildRequirements`。

- [ ] **Step 5: 处理入队失败**

捕获 `queue.add` 异常，更新新任务：

```ts
status: "failed"
failedAt: new Date()
errorCode: "QUEUE_ENQUEUE_FAILED"
errorMessage: "重新生成任务入队失败"
```

同时写 error event，并返回 503。原任务保持不变。

- [ ] **Step 6: 运行测试并提交**

```bash
cd apps/web
node --import tsx --import tsconfig-paths/register --test \
  src/server/report-jobs/retry.test.ts \
  'src/app/api/report-jobs/[jobId]/retry/route.test.ts'
git add src/server/report-jobs/repository.ts src/server/report-jobs/retry.ts \
  'src/app/api/report-jobs/[jobId]/retry/route.ts' \
  'src/app/api/report-jobs/[jobId]/retry/route.test.ts'
git commit -m "feat(web): retry failed report jobs"
```

### Task 4: 失败卡交互

- [ ] **Step 1: 写失败测试**

提取并测试：

```ts
assert.equal(canShowRetry("failed"), true);
assert.equal(canShowRetry("content_failed"), true);
assert.equal(canShowRetry("template_failed"), true);
assert.equal(canShowRetry("review_required"), false);
```

同时覆盖确认取消不调用 fetch、确认只调用一次、成功执行 `router.push('/reports/' + newId)`、失败保留页面并显示错误。

- [ ] **Step 2: 实现并保持现有风格**

`ReportDiagnosticsPanel` 接收：

```ts
jobId: string;
jobStatus: string;
onRetryCreated?: (jobId: string) => void;
```

在现有右上角控制区渲染 `[重新生成] [收起]`。复用 `Button` 与 `Dialog`，不得复制一套 CSS。确认文案：

```text
重新生成报告
将复用本次报告信息、模板版本和配置快照，并再次调用模型创建一条新的报告任务。原失败记录会保留。
```

按钮文案为“取消”和“确认重新生成”。请求期间为“正在创建…”，所有触发入口禁用。使用 `crypto.randomUUID()` 生成一次 request ID，并在本次提交重试时复用。

- [ ] **Step 3: API 错误呈现**

解析现有 `{ error: { message } }` 响应；在 Dialog 内用项目现有错误文本颜色显示，不使用 `alert()`。关闭后允许再次提交并生成新的 request ID。

- [ ] **Step 4: 运行测试并提交**

```bash
cd apps/web
node --import tsx --import tsconfig-paths/register --test \
  'src/app/(console)/reports/[jobId]/retry-report-button.test.ts'
git add 'src/app/(console)/reports/[jobId]/diagnostics-panel.tsx' \
  'src/app/(console)/reports/[jobId]/report-workbench.tsx' \
  'src/app/(console)/reports/[jobId]/retry-report-button.test.ts'
git commit -m "feat(web): add retry action to failed reports"
```

### Task 5: 全量验证与真实验收

- [ ] **Step 1: 静态与测试门禁**

```bash
git diff --check
cd apps/web
npm run lint
npm run typecheck
node --import tsx --import tsconfig-paths/register --test $(find src -name '*.test.ts' -print)
npm run build
cd ../..
bash scripts/tests/test-dev-scripts.sh
```

逐条记录退出码及 passed/failed/skipped/excluded；不得只记录“通过”。

- [ ] **Step 2: 数据库与标准启动**

```bash
./scripts/dev-down.sh
./scripts/dev-up.sh --check
./scripts/dev-up.sh
./scripts/dev-status.sh
```

确认 branch、HEAD、cwd、数据库迁移和四个服务身份一致。

- [ ] **Step 3: 浏览器真实验收**

使用现有失败任务：

```text
cmr2twcfb0003feqrvdlgs54u
```

验证按钮位置和现有风格、取消不创建任务、确认只创建一条任务、自动跳转、新任务无需重新填报、原任务仍可查看。记录原/新 task ID、commit SHA、队列结果和最终任务状态。

- [ ] **Step 4: 幂等和负例验收**

用同一 request ID 连续调用两次，确认返回同一新任务且只有一次 `retry_queued`。对 completed 任务调用 retry，确认返回 `REPORT_JOB_NOT_RETRYABLE`。

- [ ] **Step 5: 最终提交**

只提交本功能文件；再次执行 `git status --short`，确认未混入 runtime 在制修改。

```bash
git commit -m "test(web): verify report job retry flow"
```
