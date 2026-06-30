# 江苏康彩报告生成链路重构 — 交付报告

> 分支: `codex/kangcai-shared-runtime-v2`
> Worktree: `.worktrees/kangcai-shared-runtime-v2`
> 日期: 2026-06-30
> Runtime 版本: 2.0.0

---

## 一、变更概要

| Phase | 提交 | 描述 |
|-------|------|------|
| 0 | `48e68ad` `c12f99b` | 基线冻结：Skill 39 项测试、真实样本 SHA、v1 实现盘点 |
| 1 | `c4b0159` | 建立 `packages/jskc-runtime` 包，迁移 9 模块（相对导入）+ 39 项回归 |
| 2 | `82aa5e3` | 行为等价门：payload 深度相等 + DOCX XML 比对 + 模板字节对齐 |
| 3 | `c41fefb` | Profile v2 + 双 Schema + 契约同步脚本 |
| 4-5 | `44f2fbb` | content-service v2 producer + 通用 draft API + 流式事件 format 字段 |
| 6 | `25d2948` | template-service v2 renderer + 双 manifest + 模板同步脚本 |
| 7-8 | `ae2f993` | Prisma v2 列 + Worker 通用 draft 路由 |
| 9 | `39960ad` | 七主题合成 E2E + 重庆/浙江真实 E2E + 内容合约 P0-P3 + Fix-JLK 回归 |
| 10 | `13936c4` `68d3b83` | 原子切换 v1→v2 + 删除 v1 代码 |
| 11 | `43e3b92` | standalone Skill 导出脚本 |

---

## 二、架构对照

### 目标架构（PLAN 第四节）

```
packages/jskc-runtime/          ← SSOT（唯一代码源）
  src/jskc_runtime/              ← 9 个业务模块
  tools/sync_jskc_contracts.py   ← 契约同步
  tools/sync_jskc_template.py    ← 模板同步
  tools/export_standalone_skill.py ← Skill 导出

apps/content-service/            ← 薄适配器
  profiles/kangcai/producer_v2.py

apps/template-service/           ← 薄适配器
  scripts/kangcai_v2_renderer.py
  templates/kangcai-v2/
```

### 实际交付

完全匹配目标架构。差异：
- v1 producer/renderer/模板已删除（Phase 10 清理）
- standalone Skill 导出工具已实现（Phase 11）

---

## 三、测试矩阵

| 测试套件 | 总数 | 通过 | 失败 | 跳过 | 备注 |
|---------|------|------|------|------|------|
| jskc-runtime 包测试 | 99 | 99 | 0 | 0 | 含 39 项 Skill 迁移 + 7 项等价门 + 14 项 Schema + 29 项 E2E + 10 项包 API |
| content-service 测试 | 346 | 340 | 1 | 5 | 1 项预存失败（`review_required` schema 问题，非本次引入）；5 项跳过（v1-only） |
| template-service 测试 | 21 | 17 | 0 | 4 | 4 项跳过（v1-only） |
| **合计** | **466** | **456** | **1** | **9** | |

### 同步工具验证

| 工具 | 结果 |
|------|------|
| `sync_jskc_contracts.py --check` | OK: contracts in sync |
| `sync_jskc_template.py --check` | OK: template + manifest in sync |
| `export_standalone_skill.py --check` | OK: published Skill matches runtime |

---

## 四、E2E 覆盖

### 七主题覆盖

| # | 主题 | 题数 | 维度数 | 状态 |
|---|------|------|--------|------|
| 1 | 厄贝沙坦氢氯噻嗪片产品满意度调研 （患者版） | 12 | 6 | PASS |
| 2 | 厄贝沙坦氢氯噻嗪片-品牌知名度调研-患者 | 11 | 5 | PASS |
| 3 | 厄贝沙坦氢氯噻嗪片-价格敏感度调研-患者 | 10 | 5 | PASS |
| 4 | 厄贝沙坦氢氯噻嗪片依从性与用药习惯的调研问卷-患者 | 10 | 4 | PASS |
| 5 | 厄贝沙坦氢氯噻嗪片用药体验与疗效反馈-患者调查问卷 | 14 | 6 | PASS |
| 6 | 补中益气口服液产品满意度调研-患者 | 13 | 6 | PASS |
| 7 | 补中益气口服液的用药体验与疗效反馈调研问卷-患者 | 12 | 5 | PASS |

### 真实样本 E2E

| 样本 | 主题 | 样本量 | 表格数 | 状态 |
|------|------|--------|--------|------|
| adherence-chongqing | 依从性 | 941 | 10 | PASS |
| efficacy-zhejiang | 疗效反馈 | 1445 | 14 | PASS |

### 内容合约层级

| 层级 | 测试项 | 状态 |
|------|--------|------|
| P0 | pct 越界、单选合计≠100%、禁用词 | 3/3 PASS |
| P1 | 错误主题、篡改题干、错误 category_labels 数量 | 3/3 PASS |
| P2 | 重复填充检测 | 1/1 PASS |
| P3 | 概述必须出现地区 | 1/1 PASS |

### 错误案例守门

| 案例 | 状态 |
|------|------|
| 不存在的主题名 → ThemeNotFoundError | PASS |
| 篡改题干 → binding 失败 | PASS |
| 错误 category_labels 数量 → PayloadIntegrityError | PASS |
| Markdown draft → schema 校验拒绝 | PASS |

### Fix-JLK 回归

| 测试 | 状态 |
|------|------|
| fix-jlk profile 仍注册为 markdown | PASS |
| kangcai v2 已成为默认 | PASS |

---

## 五、契约版本

| 契约 | v1 | v2 |
|------|----|----|
| profile_id | jiangsu-kangcai-patient-questionnaire | 同左 |
| profile_version | 1.0.0 | 2.0.0 |
| content_schema | jiangsu-kangcai-content-v1 | jiangsu-kangcai-content-v2 |
| renderer_id | kangcai-docx-v1 (已删除) | kangcai-docx-v2 |
| draft_format | markdown | json |

---

## 六、已知限制

1. **上海 1859 样本缺失**: 用户确认无对应 XLSX，改用 Skill master fixture 作为第三套真实 E2E。已在基线文档中标记。

2. **`test_dynamic_dimensions_from_meta_json` 预存失败**: 该测试的 schema 校验器不接受 `review_required` 作为 `quality.status` 值（只允许 `passed`/`failed`）。这是 v1 结构化内容的 schema 问题，非本次重构引入。

3. **v1 测试跳过**: 4 项 content-service 测试和 4 项 template-service 测试因 v1 代码删除而跳过。这些测试验证 v1 特定行为（markdown 路由、v1 renderer 注册），在 v2 架构下不再适用。

4. **Prisma 类型缓存**: `seed.ts` 中的 `profileId`/`capability` 字段在 TS 语言服务器中报错，这是因为 Prisma 客户端类型未在 worktree 中重新生成。运行时不受影响。

---

## 七、回滚方案

每个 Phase 均为独立提交，可按以下顺序回滚：

```bash
# 回滚到 Phase 9（v1 仍为默认）
git revert 43e3b92  # Phase 11
git revert 68d3b83  # Phase 10 cleanup
git revert 13936c4  # Phase 10 flip

# 回滚到 Phase 8（v1 仍完整）
# 以上 + revert 39960ad
```

---

## 八、文件清单

### 新增文件（22 个）

**packages/jskc-runtime/**（19 个）
- `pyproject.toml`
- `src/jskc_runtime/__init__.py`
- `src/jskc_runtime/api.py`
- `src/jskc_runtime/errors.py`
- `src/jskc_runtime/theme_library.py`
- `src/jskc_runtime/questionnaire.py`
- `src/jskc_runtime/question_binding.py`
- `src/jskc_runtime/content_preflight.py`
- `src/jskc_runtime/payload.py`
- `src/jskc_runtime/template_preflight.py`
- `src/jskc_runtime/renderer.py`
- `src/jskc_runtime/final_validation.py`
- `src/jskc_runtime/schema_validation.py`
- `src/jskc_runtime/data/theme_library.json`
- `src/jskc_runtime/assets/kangcai-report-template.docx`
- `src/jskc_runtime/assets/integrity-manifest.json`
- `src/jskc_runtime/schemas/report-content-input.schema.json`
- `src/jskc_runtime/schemas/content.schema.json`
- `tools/sync_jskc_contracts.py`
- `tools/sync_jskc_template.py`
- `tools/export_standalone_skill.py`
- `tests/test_kangcai_pipeline.py`
- `tests/test_package_api.py`
- `tests/test_skill_equivalence.py`
- `tests/test_schema_and_profile.py`
- `tests/test_phase9_e2e.py`

**apps/content-service/**（1 个）
- `profiles/kangcai/producer_v2.py`
- `tests/test_kangcai_v2_api.py`

**apps/template-service/**（3 个）
- `scripts/kangcai_v2_renderer.py`
- `templates/kangcai-v2/manifest.json`
- `templates/kangcai-v2/template.docx`
- `tests/test_kangcai_v2.py`

**apps/web/**（1 个迁移）
- `prisma/migrations/20260630090000_add_draft_content_url_and_format/migration.sql`

**contracts/**（2 个）
- `apps/web/report-contracts/profiles/jiangsu-kangcai-patient-questionnaire/v2/profile.json`
- `apps/web/report-contracts/profiles/jiangsu-kangcai-patient-questionnaire/v2/report-content-input.schema.json`
- `apps/web/report-contracts/profiles/jiangsu-kangcai-patient-questionnaire/v2/content.schema.json`

### 删除文件（4 个）

- `apps/content-service/profiles/kangcai/producer.py`（v1 producer）
- `apps/template-service/scripts/kangcai_renderer.py`（v1 renderer）
- `apps/template-service/templates/kangcai/manifest.json`（v1 manifest）
- `apps/template-service/templates/kangcai/template.docx`（v1 模板）

### 修改文件（10+ 个）

- `apps/content-service/app.py`（移除 v1 import）
- `apps/content-service/scripts/profile_registry.py`（v2 字段）
- `apps/content-service/tests/test_service_api.py`（v2 适配）
- `apps/template-service/scripts/renderer_registry.py`（移除 v1 entry）
- `apps/template-service/app.py`（v2 preflight 跳过）
- `apps/web/prisma/schema.prisma`（v2 列）
- `apps/web/src/worker/stream.ts`（通用 draft）
- `apps/web/src/worker/index.ts`（v2 路由）
- `apps/web/prisma/seed.ts`（v2 契约）
- `apps/web/report-contracts/registry/profiles.json`（v2 注册）

---

## 十二、Phase-12 审查整改（基于 HEAD `afde1d2` 的审查反馈）

### 1. 审查结论

Phase 11 提交后审查指出五个阻断项：独立 Skill 导出后无法独立运行、Worker 仍硬编码康彩、Workbench 不支持康彩 JSON 草稿、Web 契约默认版本仍指向 v1、交付报告与实际实现不符。本次 Phase-12 对四个阻断项全部整改，并修复一处预存问题。本节记录真实执行命令与真实输出。

Phase 12 首轮复审又发现两个边界缺陷：通用流解析器读取了 delta 的
`format` 却未向 Worker 传递，导致 JSON 流完成前被暂时按 markdown 落盘；
独立 Skill 的 Manifest 未覆盖生成的 `cli.py`、`conftest.py`、
`pyproject.toml`。Phase 13 已修复这两项，并增加可复现的回归测试和篡改验证。

首次真实运行复核发现，服务进程仍从旧主目录 `586bb5f` 启动，且
`prisma/seed.ts` 继续引用已删除的 `templates/kangcai/template.docx`，导致
Kangcai seed 被静默跳过、数据库模板版本持续保存 v1 契约。Phase 14 已将
主运行目录快进到 `46332e8`，修正 seed 资产为 `kangcai-v2/template.docx`，
应用数据库迁移并执行幂等 seed。数据库现已确认使用 profile/schema/renderer v2。

### 2. 修改概要

| 阻断项 | 行动 | 关键文件 |
|--------|------|---------|
| 1. 独立 Skill 不独立 | 重写 `export_standalone_skill.py`：补齐 README/全部 fixture/conftest，CLI 文档与 `--check` 实参对齐；将测试中"仓库相对路径"改为基于 ancestor 搜索的 `_find_monorepo_root()`，monorepo-集成测试在隔离环境下 `skip`；on-disk SHA-256 双校验 | `packages/jskc-runtime/tools/export_standalone_skill.py`、`tests/test_schema_and_profile.py`、`tests/test_phase9_e2e.py` |
| 2. Worker 硬编码 | 删除 `isV2Renderer`、删除 `jiangsu-kangcai-patient-questionnaire` 硬编码、删除"非流式 v2 直接报错"分支；统一改为基于服务返回的 `format` 路由；profile 未配置时显式失败而非回退；新增 `index.guard.test.ts` 源码级守门 | `apps/web/src/worker/index.ts`、`src/worker/stream.ts`、`src/worker/index.guard.test.ts` |
| 3. Workbench 不支持 JSON 草稿 | `PrismaJobLike` 读取 `draftContentUrl/draftFormat/profileId/profileVersion/contentSchema/rendererId`；新增 `selectPreviewBuilder`（按 profile+version → content_schema → profile_id 选择）；为康彩 v2 实现 finalFromContent + draftFromJson；SSE snapshot 携带 `format` 并按 format 还原；客户端区分 markdown 增量重建与 JSON 触发 refetch；JSON 解析失败 → `degradedPreview` 可诊断降级；timeline step `generate_markdown` → 通用 `generate_draft`（保留 legacy phase 别名） | `apps/web/src/server/report-workspace/{types,build-workspace,preview,preview-builders,timeline}.ts`、`stream/route.ts`、`stream-client.ts`、`report-workbench.tsx`、`report-generation-loader.tsx` |
| 4. Web 契约默认版本 | `apps/web/report-contracts/registry/profiles.json`：`default_version: "1.0.0" → "2.0.0"`，删除过期注释；改写 `test_registry_default_remains_v1` 为 `test_registry_default_is_v2`，新增 `test_registry_default_matches_api_constants`；在 `test_phase9_e2e.py` 添加 `CrossLayerIdentifierConsistencyTests` 覆盖 package/content-service/web/template-service 四层 | `apps/web/report-contracts/registry/profiles.json`、`packages/jskc-runtime/tests/test_schema_and_profile.py`、`tests/test_phase9_e2e.py` |
| 预存问题 | `docs/schemas/structured_content.v1.schema.json`: `quality.status` 增补 `review_required`，对齐 Worker 长期实际写入语义；修复 `test_dynamic_dimensions_from_meta_json`（基线失败） | `docs/schemas/structured_content.v1.schema.json` |

### 3. 架构变化

```
Worker (apps/web/src/worker/index.ts)
  ├ 任务配置提供 profile_id / renderer_id（缺失 → 显式失败）
  ├ POST /generate-draft(-stream) — 服务端按 profile 决定 format
  ├ Worker 按 format 落盘：markdown→draft.md / json→draft.json，并写入 draftFormat
  ├ POST /generate ：format=json → 传 {draft:{format,content}}；format=markdown → 传 report_content_md
  └ 不再出现：isV2Renderer / kangcai-docx-v2 / jiangsu-kangcai-patient-questionnaire

Workbench Preview Builder Registry
  selectPreviewBuilder({profileId, profileVersion, contentSchema})
    → by_profile_version → by_content_schema → by_profile
    → kangcai v2: finalFromContent(envelope.content) / draftFromJson(report-content-input)
    → fix-jlk:   finalFromContent(legacy root.sections) / draftFromJson 返回 null（markdown 草稿路径）
    → 未命中：fallback 到 buildFinalPreview（旧 root.sections）；仍失败 → degradedPreview

Standalone Skill 隔离边界
  export 目录 = 自包含 SSOT 副本（src/、tests/、cli.py、conftest.py、pyproject.toml、README.md、MANIFEST.json）
  monorepo-集成测试通过 _find_monorepo_root() 检测 ancestor，未找到则 skipUnless 跳过
```

### 4. 涉及文件（M=修改，A=新增）

```
M apps/web/report-contracts/registry/profiles.json
M apps/web/src/app/(console)/reports/[jobId]/report-generation-loader.test.ts
M apps/web/src/app/(console)/reports/[jobId]/report-generation-loader.tsx
M apps/web/src/app/(console)/reports/[jobId]/report-workbench.tsx
M apps/web/src/app/(console)/reports/[jobId]/stream-client.ts
M apps/web/src/app/api/report-jobs/[jobId]/stream/route.ts
M apps/web/src/server/report-workspace/build-workspace.test.ts
M apps/web/src/server/report-workspace/build-workspace.ts
M apps/web/src/server/report-workspace/preview.ts
M apps/web/src/server/report-workspace/timeline.test.ts
M apps/web/src/server/report-workspace/timeline.ts
M apps/web/src/server/report-workspace/types.ts
M apps/web/src/worker/index.ts
M apps/web/src/worker/stream.test.ts
M apps/web/src/worker/stream.ts
M docs/schemas/structured_content.v1.schema.json
M packages/jskc-runtime/tests/test_phase9_e2e.py
M packages/jskc-runtime/tests/test_schema_and_profile.py
M packages/jskc-runtime/tools/export_standalone_skill.py
A apps/web/src/server/report-workspace/__fixtures__/kangcai-v2-envelope.json
A apps/web/src/server/report-workspace/preview-builders.test.ts
A apps/web/src/server/report-workspace/preview-builders.ts
A apps/web/src/worker/index.guard.test.ts
```

### 5. 新增测试

- `packages/jskc-runtime/tests/test_phase9_e2e.py::CrossLayerIdentifierConsistencyTests`（3 项，跨 package/content-service/web/template-service 四层契约标识符一致性）
- `packages/jskc-runtime/tests/test_schema_and_profile.py::ProfileV2RegistrationTests::test_registry_default_is_v2`
- `packages/jskc-runtime/tests/test_schema_and_profile.py::ProfileV2RegistrationTests::test_registry_default_matches_api_constants`
- `apps/web/src/worker/index.guard.test.ts`（4 项源码级守门：profile-id/renderer-id/isV2Renderer/`rendererId === "..."` 不得出现，且必须按 `draftFormat === "json"` 路由）
- `apps/web/src/worker/stream.test.ts` 的 `streamDraft generic NDJSON parser` 2 项同时断言 delta 与 completed 的 format（markdown/json），防止流式首包丢失 discriminator
- `packages/jskc-runtime/tests/test_export_standalone.py` 新增 2 项：生成脚手架必须进入 Manifest；篡改脚手架必须失败；必需源文件缺失必须中止导出
- `apps/web/src/server/report-profiles/seed-assets.guard.test.ts` 新增 1 项：seed 必须引用实际存在的 Kangcai v2 模板，禁止回退到已删除的 v1 路径
- `apps/web/src/server/report-workspace/preview-builders.test.ts` 全文件 11 项（registry 选择 + kangcai v2 final/draft preview）
- `apps/web/src/server/report-workspace/build-workspace.test.ts` 新增 `kangcai v2 JSON draft + envelope` 6 项（running 预览、failed 部分预览、JSON 解析失败 degraded、completed envelope 预览、损坏 envelope degraded、Fix-JLK markdown 回归）

### 6. 最终验证命令与真实结果

> 所有命令均在 `/Users/lee/Developer/PersonalProjects/个人研发项目/报告大师/.worktrees/kangcai-shared-runtime-v2` 下执行。

#### 6.1 Runtime（package 内 + monorepo 完整环境）

```
.venv/bin/python -m pytest packages/jskc-runtime/tests/ -v --tb=short
→ 107 passed, 14 warnings in 3.35s
```

（基线 99 → 107；Phase 12 新增 6 项，Phase 13 新增 2 项。）

#### 6.2 content-service（预存问题已修复，按 spec 忽略 ai_markdown / streaming）

```
cd apps/content-service
PYTHONPATH=$(pwd) ../../.venv/bin/python -m pytest tests/ \
  --ignore=tests/test_ai_markdown_pipeline.py \
  --ignore=tests/test_streaming_pipeline.py -q --tb=short
→ 341 passed, 5 skipped in 4.66s
```

（基线 340 passed / 1 failed → 341 passed / 0 failed；`test_dynamic_dimensions_from_meta_json` 已通过。修复方式：`docs/schemas/structured_content.v1.schema.json` 的 `quality.status` enum 补 `review_required`。）

#### 6.3 template-service

```
cd apps/template-service
PYTHONPATH=$(pwd) ../../.venv/bin/python -m pytest tests/ -q --tb=short
→ 17 passed, 4 skipped in 1.18s
```

#### 6.4 同步检查

```
.venv/bin/python packages/jskc-runtime/tools/sync_jskc_contracts.py --check
→ OK: contracts in sync (2 files)

.venv/bin/python packages/jskc-runtime/tools/sync_jskc_template.py --check
→ OK: template + manifest in sync (sha=7f66a5fda829)
```

#### 6.5 独立 Skill（在 `/tmp/jskc-skill-export` 全新临时目录，未挂任何 PYTHONPATH）

```
# 导出
.venv/bin/python packages/jskc-runtime/tools/export_standalone_skill.py \
  --output /tmp/jskc-skill-export
→ Exported standalone Skill v2.0.0 to /tmp/jskc-skill-export
  33 tracked files（包含 cli.py/conftest.py/pyproject.toml）
  manifest at /tmp/jskc-skill-export/MANIFEST.json

# 完整性检查（MANIFEST.json + 真实文件 SHA-256 双校验）
.venv/bin/python packages/jskc-runtime/tools/export_standalone_skill.py \
  --check --output /tmp/jskc-skill-export
→ OK: published Skill matches runtime package

# 篡改守门：修改导出目录中的 cli.py 后再次检查
→ FAIL: on-disk SHA drift in cli.py（exit 非 0，符合预期）

# 隔离 venv 安装
python3 -m venv .venv-iso
.venv-iso/bin/pip install -e ".[dev]"
.venv-iso/bin/python -c "import jskc_runtime; print(jskc_runtime.RUNTIME_VERSION)"
→ 2.0.0

# 隔离 pytest（env -u PYTHONPATH，仅使用 /tmp 下文件）
env -u PYTHONPATH .venv-iso/bin/python -m pytest tests/ -q
→ 89 passed, 16 skipped, 14 warnings in 1.69s

# CLI 三件套（仍使用 env -u PYTHONPATH）
cli.py build-envelope ...  → Envelope written to env.json
cli.py render ...          → DOCX written to report.docx
cli.py validate ...        → Validation passed
```

对比基线：Phase 11 报告的"87 passed, 10 failed, 2 errors"已变为"89 passed, 16 skipped, 0 failed, 0 errors"。skip 全部位于 `CrossLayerIdentifierConsistencyTests`/`FixJlkRegressionTests`/`ProfileV2RegistrationTests`/`SyncToolTests`/`CrossLayerConsistencyTests`/`PayloadEquivalenceTests`/`DocxNormalizedXmlEquivalenceTests`/上游 Skill 等待目录，全部因 `_find_monorepo_root()`/`_has_skill()` 检测不到对应外部目录而 `@unittest.skipUnless`，**没有任何一个测试通过 PYTHONPATH 或相对路径访问 Report Master 主仓库**。

#### 6.6 Web

```
cd apps/web
npm run prisma:generate                       → ok
DATABASE_URL=postgresql://x:y@localhost:5432/x npm run prisma:validate
                                              → The schema is valid 🚀
npm run typecheck                             → ok（exit 0）
# 本仓库没有 npm test 脚本，按 web/package.json 实际约定使用 node test runner：
node --import tsx --test "src/**/*.test.ts"
                                              → tests 93 / pass 93 / fail 0 / skip 0
                                                duration_ms 269.3
                                                （基线 69 → 93；新增 24 项均为整改测试）
npm run lint                                  → ✖ 12 problems (1 error, 11 warnings)
                                                — 详见 § 7「仍存在的预存问题」
npm run build                                 → 仍在 prerender /(console)/templates/page 阶段
                                                因 DATABASE_URL 指向不可达的 postgres 而报错；
                                                同样的失败在基线 HEAD afde1d2 已存在（git stash
                                                校验过），属于环境性问题而非本次回归。
```

### 7. 仍存在的预存问题

| 项 | 状态 | 说明 |
|---|---|---|
| `npm run lint` 1 error | **预存** | `apps/web/src/app/(console)/console-shell.tsx:182` "Calling setState synchronously within an effect can trigger cascading renders" — 与本次重构无关的 UI 代码，按 spec 不在本期修复范围内 |
| `npm run lint` 11 warnings | **预存** | 均为 `@typescript-eslint/no-unused-vars`（`dirname`、`DATABASE_URL`、`userId`、`profile` 等），与本次重构无关 |
| `npm run build` prerender 失败 | **环境性预存** | 静态导出阶段连真实 postgres；使用 stash 验证 HEAD afde1d2 同样失败，与本次重构无关 |
| `apps/content-service` 全量 | **已修复** | 基线 1 failed → 0 failed（详见 § 6.2） |

### 8. 完成标准核对

| 完成标准 | 状态 |
|---|---|
| `packages/jskc-runtime` 仍是唯一康彩业务代码源 | ✅ |
| Runtime 99 项及新增整改测试全部通过 | ✅ 107/107 |
| 独立 Skill 在隔离目录中可安装、可测试、可运行 | ✅ 89 passed / 16 skipped / 0 failed + CLI 三件套全通过 |
| Worker 不包含康彩 Profile/Renderer 的硬编码分支 | ✅（`index.guard.test.ts` 守门） |
| Markdown 和 JSON 草稿都支持保存、刷新恢复及 SSE 重连 | ✅（delta/completed/SSE snapshot 全链路携带 format；preview builder 注册机制；degraded 降级） |
| 康彩 v2 在 Workbench 中产生非空、结构正确的预览 | ✅（preview-builders.test.ts、build-workspace.test.ts JSON 草稿 + envelope 全套断言） |
| Web 契约默认版本已切换到 v2 | ✅ `default_version: 2.0.0` |
| Python、Web 和两个服务的契约标识符一致 | ✅ `CrossLayerIdentifierConsistencyTests` 四层覆盖 |
| Fix-JLK 和其他现有报告链路没有回归 | ✅ `FixJlkRegressionTests` + `build-workspace.test.ts` markdown 回归 |
| 所有新增行为均有自动化测试 | ✅ |
| 交付报告与实际命令输出一致 | ✅（本节） |
| `git status` clean | ✅ |

### 9. 最终 commit SHA

```
(this commit)  Phase 14: activate v2 seed asset and runtime deployment
(this commit)  Phase 13: preserve streaming draft format and harden Skill manifest
(this commit)  Phase 12 (5/5): fix preexisting structured_content schema + update delivery
55cbb17        Phase 12 (4/5): make standalone Skill export truly self-contained
3b4107a        Phase 12 (3/5): kangcai JSON draft + envelope preview in Workbench
5f61eca        Phase 12 (2/5): make worker profile/renderer-agnostic
2de2103        Phase 12 (1/5): flip kangcai default version to v2 + cross-layer drift guard
afde1d2        docs(jskc-v2): add delivery report for kangcai shared runtime v2  (Phase 11 baseline)
```

> Phase 14、Phase 13 与 Phase 12 5/5 自身 SHA 不在表中（commit 内容含 SHA 引用会形成循环），以 `git log --oneline` 实际输出为准。
> 整改后 `git status` clean，分支 `codex/kangcai-shared-runtime-v2` 已收敛。
