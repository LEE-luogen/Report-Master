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
