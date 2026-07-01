# 江苏康彩 v2 内容生成与大纲映射修复 — 交付报告

- **任务名称**：江苏康彩 v2 内容生成与大纲映射修复
- **完成时间**：2026-07-01
- **工作分支**：`codex/kangcai-shared-runtime-v2`
- **基准 HEAD**：`68f9547`
- **当前 HEAD**：分支 `codex/kangcai-shared-runtime-v2` 最新提交
- **契约版本**：`report-content-envelope-v1`
- **Profile ID**：`jiangsu-kangcai-patient-questionnaire`
- **Profile Version**：`2.0.0`
- **Content Schema**：`jiangsu-kangcai-content-v2`
- **Renderer ID**：`kangcai-docx-v2`
- **Runtime Version**：`2.0.0`

---

## 1. 完成度总览

| 验收项 | 状态 | 说明 |
|--------|------|------|
| 完整 JSON 骨架 | ✅ | `producer_v2.JSON_OUTPUT_SKELETON` 覆盖 meta/overview/background/objectives/question_analysis/summary |
| Runtime Schema 读取 | ✅ | `load_report_content_input_schema()` 作为 Structured Output / 修复提示的 Schema 源 |
| JSON Mode / Structured Output 降级 | ✅ | 先尝试 `json_schema`，不支持时自动降级到 `json_object` |
| Schema 修复重试 | ✅ | 最多 2 次修复重试，重试后仍失败返回全量错误 |
| 服务端确定性 `meta` 覆盖 | ✅ | `_authoritative_meta` + `_inject_authoritative_meta` 覆盖 AI 提供的 meta |
| 全量 Schema 错误返回 | ✅ | `_format_schema_failure` 返回错误总数 + 全量路径 |
| 阻止未验证 JSON 进入草稿产物 | ✅ | `saveDraftContent` 区分 `validated`；失败时 JSON 只入 `diagnostics` |
| 阻止未验证 JSON 进入 Preview Builder | ✅ | `validateKangcaiDraftShape` 失败返回 `null`，Workbench 降级 |
| Draft/Final Preview 四章统一 | ✅ | 报告概述 / 调研基本信息 / 样本统计与关键分析 / 总结 |
| 禁止旧章节 | ✅ | 不再出现 概述/项目背景/调研目标/问卷结果分析/调研结果 |
| content-service 回归测试 | ✅ | `test_kangcai_v2_api.py` 15 项全部通过 |
| Runtime 跨层一致性测试 | ✅ | `test_presentation_contract_consistency.py` 通过 |
| Web 四章映射测试 | ✅ | `preview-builders.test.ts` / `build-workspace.test.ts` 通过 |
| Worker 草稿隔离测试 | ✅ | `stream.test.ts` 通过 |
| Fix-JLK 回归测试 | ✅ | Profile 仍为 markdown，markdown 草稿预览正常 |
| 类型检查 | ✅ | `npm run typecheck` 通过 |
| Web 构建 | ✅ | `npm run build` 通过 |
| 离线端到端 DOCX 验证 | ✅ | 已重跑：`/generate` → `/render` → DOCX 四章正确 |
| ESLint（本次改动相关文件） | ✅ | 通过 |
| ESLint（仓库既有文件） | ⚠️ | 8 项未修复；非本次改动引入，详见下方 |
| 移除未使用 vitest 依赖 | ✅ | `apps/web` 已卸载 `vitest` / `@vitest/ui`；`package*.json` 无残留 |
| 真实 AI E2E | ⚠️ 未运行 | worktree 根目录缺少 `.env`，且 `.env`/环境均未配置 `OPENAI_API_KEY` |

---

## 2. 关键产物路径

| 产物 | 路径 |
|------|------|
| content-service 入口 | [`apps/content-service/app.py`](file:///Users/lee/Developer/PersonalProjects/个人研发项目/报告大师/.worktrees/kangcai-shared-runtime-v2/apps/content-service/app.py) |
| Kangcai v2 Producer | [`apps/content-service/profiles/kangcai/producer_v2.py`](file:///Users/lee/Developer/PersonalProjects/个人研发项目/报告大师/.worktrees/kangcai-shared-runtime-v2/apps/content-service/profiles/kangcai/producer_v2.py) |
| content-service 测试 | [`apps/content-service/tests/test_kangcai_v2_api.py`](file:///Users/lee/Developer/PersonalProjects/个人研发项目/报告大师/.worktrees/kangcai-shared-runtime-v2/apps/content-service/tests/test_kangcai_v2_api.py) |
| 失败形状夹具 | [`apps/content-service/tests/fixtures/kangcai_v2_invalid_real_failure_shape.json`](file:///Users/lee/Developer/PersonalProjects/个人研发项目/报告大师/.worktrees/kangcai-shared-runtime-v2/apps/content-service/tests/fixtures/kangcai_v2_invalid_real_failure_shape.json) |
| Runtime API / 契约 | [`packages/jskc-runtime/src/jskc_runtime/api.py`](file:///Users/lee/Developer/PersonalProjects/个人研发项目/报告大师/.worktrees/kangcai-shared-runtime-v2/packages/jskc-runtime/src/jskc_runtime/api.py) |
| Runtime Schema 校验 | [`packages/jskc-runtime/src/jskc_runtime/schema_validation.py`](file:///Users/lee/Developer/PersonalProjects/个人研发项目/报告大师/.worktrees/kangcai-shared-runtime-v2/packages/jskc-runtime/src/jskc_runtime/schema_validation.py) |
| Runtime 跨层一致性测试 | [`packages/jskc-runtime/tests/test_presentation_contract_consistency.py`](file:///Users/lee/Developer/PersonalProjects/个人研发项目/报告大师/.worktrees/kangcai-shared-runtime-v2/packages/jskc-runtime/tests/test_presentation_contract_consistency.py) |
| Preview Builder | [`apps/web/src/server/report-workspace/preview-builders.ts`](file:///Users/lee/Developer/PersonalProjects/个人研发项目/报告大师/.worktrees/kangcai-shared-runtime-v2/apps/web/src/server/report-workspace/preview-builders.ts) |
| Workspace Builder | [`apps/web/src/server/report-workspace/build-workspace.ts`](file:///Users/lee/Developer/PersonalProjects/个人研发项目/报告大师/.worktrees/kangcai-shared-runtime-v2/apps/web/src/server/report-workspace/build-workspace.ts) |
| Worker Stream 工具 | [`apps/web/src/worker/stream.ts`](file:///Users/lee/Developer/PersonalProjects/个人研发项目/报告大师/.worktrees/kangcai-shared-runtime-v2/apps/web/src/worker/stream.ts) |
| Worker 主流程 | [`apps/web/src/worker/index.ts`](file:///Users/lee/Developer/PersonalProjects/个人研发项目/报告大师/.worktrees/kangcai-shared-runtime-v2/apps/web/src/worker/index.ts) |
| TypeScript 配置 | [`apps/web/tsconfig.json`](file:///Users/lee/Developer/PersonalProjects/个人研发项目/报告大师/.worktrees/kangcai-shared-runtime-v2/apps/web/tsconfig.json) |
| 离线 E2E 验证脚本 | [`scripts/e2e_offline_verify.py`](file:///Users/lee/Developer/PersonalProjects/个人研发项目/报告大师/.worktrees/kangcai-shared-runtime-v2/scripts/e2e_offline_verify.py) |
| 本交付报告 | [`docs/superpowers/plans/2026-07-01-kangcai-v2-fix-completion.md`](file:///Users/lee/Developer/PersonalProjects/个人研发项目/报告大师/.worktrees/kangcai-shared-runtime-v2/docs/superpowers/plans/2026-07-01-kangcai-v2-fix-completion.md) |

---

## 3. 测试结果

### Python

```text
jskc-runtime:     108 passed
content-service:   15 passed
```

运行命令：

```bash
cd packages/jskc-runtime && PYTHONPATH=src python3 -m pytest tests/ -v
PYTHONPATH=$(pwd)/apps/content-service:$(pwd)/packages/jskc-runtime/src python3 -m pytest apps/content-service/tests/test_kangcai_v2_api.py -v
```

### TypeScript / Node.js

```text
Test Files  3 passed (3)
     Tests  35 passed (35)
```

运行命令：

```bash
cd apps/web
node --import tsx --import tsconfig-paths/register \
  --test src/server/report-workspace/preview-builders.test.ts \
         src/server/report-workspace/build-workspace.test.ts \
         src/worker/stream.test.ts
npm run typecheck
npm run build
```

### 离线端到端 DOCX 验证

使用 master 问卷与 master content 夹具，调用本地服务完成：

1. `POST http://127.0.0.1:18760/generate` → 生成 v2 envelope
2. `POST http://127.0.0.1:18761/render` → 生成 DOCX
3. 解压 DOCX 校验 `word/document.xml`：
   - 包含四章：`报告概述`、`调研基本信息`、`样本统计与关键分析`、`总结`
   - 不包含旧章节：`项目背景`、`调研目标`、`问卷结果分析`、`调研结果`

运行命令：

```bash
# 手动启动 content-service (18760) 与 template-service (18761) 后执行
python3 scripts/e2e_offline_verify.py
```

结果：`Offline E2E verification passed.`（已重跑验证）

---

## 4. 既有 Lint 问题（非本次改动引入）

运行 `npm run lint -- --max-warnings=0` 仍有 8 个问题，均不在本次改动范围内：

| 文件 | 问题 |
|------|------|
| `src/app/(console)/console-shell.tsx:182` | `setState` 在 `useEffect` 中同步调用（error） |
| `src/app/(console)/reports/new/page.tsx:303,367` | 多余的 `eslint-disable` 指令（warning） |
| `src/app/api/options/route.ts:6` | `userId` 声明未使用（warning） |
| `src/server/report-profiles/requirements.ts:23` | `profile` 声明未使用（warning） |
| `src/server/storage.ts:2` | `dirname` 导入未使用（warning） |
| `src/services/content.ts:2` | `ReportJobInputV1` 导入未使用（warning） |

如需我清理这些既有问题，可以告诉我。

---

## 5. 真实 AI E2E 阻塞说明

完整真实 AI E2E（新建任务 → AI 草稿 → Workbench 预览 → 最终 DOCX）需要启动：

- PostgreSQL（`DATABASE_URL`）
- Redis（`REDIS_URL`）
- content-service / template-service
- Web Next.js / Worker

环境检查：

- 主仓库根目录存在 `.env`（含 DATABASE_URL/REDIS_URL/STORAGE_ROOT 等），但**当前 worktree 根目录没有 `.env`**；
- PostgreSQL `127.0.0.1:5432` 与 Redis `127.0.0.1:6379` 均可连接；
- `.env` 与当前 shell 环境均**未配置 `OPENAI_API_KEY`**，而 Kangcai v2 草稿生成依赖此密钥调用 DeepSeek/OpenAI API。

因此真实 AI E2E 仍无法运行。建议补齐 `OPENAI_API_KEY`（以及可选的 `OPENAI_BASE_URL` / `OPENAI_MODEL`）后，在 worktree 根目录创建/链接 `.env`，再执行：

```bash
./restart-dev.sh
# 在 Web UI 中新建报告任务，或调用 POST /api/report-jobs
```

---

## 6. 主要改动摘要

- `producer_v2.py`：新增完整 JSON 骨架、Runtime Schema 提示、Structured Output / JSON Mode 降级、确定性 meta 覆盖、最多 2 次 Schema 修复重试、全量错误信息。
- `app.py`：`/generate-draft-stream` 支持 `unvalidated_delta` / `diagnostic` / `completed` 事件并携带 `format` 区分符。
- `schema_validation.py`：提供 `load_report_content_input_schema` 供 Producer 读取完整 Schema。
- `api.py`：在 envelope 中暴露 `presentation_contract`，`PRESENTATION_CONTRACT` 四章与模板/manifest 一致。
- `preview-builders.ts`：Kangcai v2 Preview Builder 顶层严格四章；Draft 需通过 `validateKangcaiDraftShape` 才能构建预览。
- `build-workspace.ts`：JSON 草稿无效时返回 `degraded`，不再把未经验证的 JSON 构造成正式大纲。
- `stream.ts` / `worker/index.ts`：未验证 JSON 快照保存为 `diagnostics/report_content.unvalidated.json.txt`，不进入 `draftContentUrl`；失败路径仅对 markdown 保留草稿 URL。
- `tsconfig.json`：新增 `baseUrl` 使 `@/` 路径别名在 Node.js 内置测试运行器中可被 `tsconfig-paths` 解析。
- 新增测试与夹具覆盖失败草稿、四章映射、Runtime/模板/DOCX 一致性、Fix-JLK 回归。
- 整理提交时移除 `apps/web` 未使用的 `vitest` / `@vitest/ui` 依赖。
- `app.py`：`/generate-draft-stream` 在 profile 解析失败时的错误事件 format 字段使用稳定的 `"markdown"` 默认值，消除 `if False` 死代码。
