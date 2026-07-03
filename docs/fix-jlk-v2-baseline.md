# Fix-JLK v2 接入 — Task 0 基线检查点

> **任务**：报告 Skill 共享 Runtime 与系统接入实施方案（Fix-JLK v2 / 江苏康彩复审 / GKTJ-Pt）
> **本次范围**：Task 0 冻结基线 + Task 1-6 实施 + Phase A 验收。Phase B/C 见 `2026-07-03-report-skill-runtime-integration.md` §10。

## 1. 工作区基线（2026-07-03 启动时）

- 报告大师仓库：`/Users/lee/Developer/PersonalProjects/个人研发项目/报告大师`
- 主 checkout 分支：`main` HEAD `795364e`
- 未跟踪文件（**禁止纳入本项目提交**）：
  - `.runtime/`
  - `docs/mimo-system-test-execution-prompt.md`
  - `docs/system-test-plan.md`
  - `docs/superpowers/plans/2026-07-03-report-skill-runtime-integration.md`（实施方案本身）
- stash：空
- worktree（启动时）：仅主 checkout
- 其它分支（**不与本次合并**）：
  - `codex/kangcai-e2e-integration` @ `046e44b`，领先 main 9 文件 60 增 89 删
  - `remotes/origin/main`

## 2. Worktree 与分支

- worktree 路径：`.worktrees/fix-jlk-runtime-v2`
- 功能分支：`codex/fix-jlk-runtime-v2`
- HEAD（创建时）：`795364e`（与 main 一致）
- 创建方式：`git worktree add -b codex/fix-jlk-runtime-v2 .worktrees/fix-jlk-runtime-v2 main`

## 3. 外部 Fix-JLK 三个 commit 范围

- 外部仓库：`/Users/lee/Developer/CompanyProjects/贝医项目/Fix-JLK-skill_副本`
- 外部分支：`codex/fix-jlk-feedback` HEAD `26dc582`
- diffstat 范围 `5f5e32c..26dc582`：12 文件，687 增 / 165 删

| commit | 范围 | 影响层 |
|---|---|---|
| `8d58a4d` fix: reject internal question refs in report body | 新增 `_internal_ref_guard.py`（99 行）；preflight 阻断 `q\d+` 与"第N段"；final validator 兜底扫描可见文本；新增 239 行测试 | Runtime `validation.py` + `content.py` preflight；test |
| `e943398` fix: clean up report rendering and disclaimer output | 删除 disclaimer payload 与最终页面；三选项表格去除第四列；ASCII 引号规范化；render 改 142 行；manifest 改 7 行 | Runtime `content.py`；template-service `render_from_template.py` 适配；docx 模板/manifest 升级；test |
| `26dc582` fix: normalize survey dimension labels | `data/dimension_library.json` 改 2 行（具体维度名/子标题） | Runtime `data/dimension_library.json`；test 回归 |

**没有 docx 二进制变化**（`render_from_template.py` 改的是逻辑，不动模板文件）。但 v2 模板必须包含新 manifest 字段（disclaimer 移除 + 表格列规范化 + 引号规范）。

## 4. 现有仓库系统接入状态

| 报告类型 | Profile | content producer | renderer | 系统状态 |
|---|---|---|---|---|
| Fix-JLK | `fix-jlk-patient-questionnaire@1.0.0` | 已注册，Markdown | `fix-jlk-efficacy-docx-v1` | 已接入，与外部 Skill 无自动同步 |
| 江苏康彩 | `jiangsu-kangcai-patient-questionnaire@2.0.0` | 已注册，JSON | `kangcai-docx-v2` | 已使用 `jskc-runtime` 作为 SSOT |
| GKTJ-Pt | 无 | 无 | 无 | 未接入 |

## 5. .env 验证（仅记录变量名，不打印密钥）

来源：`apps/content-service/.env`

| 变量 | 状态 |
|---|---|
| `OPENAI_BASE_URL` | 已设置 → `https://api.deepseek.com` |
| `OPENAI_MODEL` | 已设置 → `deepseek-v4-pro` ⚠️ 真实 E2E 阶段验证模型可用性 |
| `OPENAI_API_KEY` | 已设置（未打印） |
| `DEEPSEEK_API_KEY` | 未设置 |
| `ANTHROPIC_API_KEY` | 未设置 |

**结论**：仓库可使用 `OPENAI_*` 走 OpenAI 兼容协议（实为 DeepSeek 代理）。**`deepseek-v4-pro` 不在 DeepSeek 公开模型列表**，Phase A 真实模型 E2E 阶段必须新建任务验证模型返回成功。

## 6. 任务交付范围

| Task | 内容 | 提交点 |
|---|---|---|
| Task 1 | v2 契约：Runtime `contracts.py` + 2 schema + Web `profile.json` + 1 失败测试 | `feat(fix-jlk): add versioned v2 content contracts` |
| Task 2 | Runtime 业务逻辑：`questionnaire.py` + `content.py` + `validation.py` + `dimension_library.json` + 2 测试 | `feat(fix-jlk): extract deterministic v2 runtime` |
| Task 3 | content-service v2 producer + 1 失败 API 测试 | `feat(content-service): register Fix-JLK v2 producer` |
| Task 4 | template-service v2 renderer + v2 docx 模板 + manifest + 1 失败测试 | `feat(template-service): add Fix-JLK v2 renderer` |
| Task 5 | Web 契约/seed/预览 + 守门测试 | `feat(web): publish Fix-JLK v2 template routing` |
| Task 6 | 独立 Skill 导出器 + drift test + `/private/tmp` 隔离 dry-run | `feat(fix-jlk): export standalone skill from runtime` |
| Task 9（部分） | 文档同步 `README.md` / `docs/dev-plan.md` / `docs/fix-jlk-v2-migration.md` | `docs: fix-jlk v2 migration notes` |
| Phase A 验收 | 主目录 checkout 功能分支 → 离线 E2E → 真实模型 E2E | 不在功能分支内提交，验收报告落 `docs/fix-jlk-v2-migration.md` |

## 7. 验收策略（来自你 Q2 决定）

不在 worktree 跑 E2E（AGENTS.md 3.3.4 禁止从 `.worktrees` 启动正式服务）。流程：

1. 在 `codex/fix-jlk-runtime-v2` worktree 完成 Task 1-6 全部 commit
2. **移除** worktree：`git worktree remove .worktrees/fix-jlk-runtime-v2`
3. 主目录切换到功能分支：`git checkout codex/fix-jlk-runtime-v2`
4. 启动：`./scripts/dev-up.sh --check` → `./scripts/dev-up.sh`
5. 离线 E2E：用 `apps/content-service/tests/` 现有 e2e 套件
6. 真实模型 E2E：新建任务 → 走完整链路 → 打开 docx 验证 → 失败则回 worktree 修复（不重新合 main）
7. 验收通过后**才允许**合 main；失败则在功能分支修复后回到步骤 4

## 8. 阻断与风险

- **R1**：`OPENAI_MODEL=deepseek-v4-pro` 非 DeepSeek 公开模型 id。Phase A 真实 E2E 可能返回 404/400。届时改为 `deepseek-chat` 或 `deepseek-reasoner` 验证。
- **R2**：外部 Fix-JLK `build_payload.py` 2037 行 + `render_from_template.py` 2071 行 + `final_validate_docx.py` 696 行。v2 Runtime 不要求全量代码迁移；只迁移"被本次 3 commit 修改的逻辑 + schema 契约"。**沙盘原则**：让 Runtime 是 producer 可调用的业务 SSOT，外部 Skill 形态（CLI 工具）由导出器从 Runtime 重建。
- **R3**：v2 docx 模板需在仓库内新建（外部 Skill 不提交产物）。基于方案 4.3 决策：从外部 Skill 模板副本（不带 disclaimer 段落 + 三选项表无第四列）作为 v2 起点。
- **R4**：`docs/superpowers/plans/2026-07-03-report-skill-runtime-integration.md` 是未跟踪文件，方案本身在主 checkout 而非 worktree。**worktree 内的 commit 不能引用主 checkout 里的方案文件**——Task 0 的"基线文档 commit"将作为 worktree 内的 `docs/fix-jlk-v2-baseline.md` 独立文件。

## 9. 下一条可执行命令

```bash
# 在 worktree 内开始 Task 1
cd .worktrees/fix-jlk-runtime-v2
mkdir -p packages/fix-jlk-runtime/src/fix_jlk_runtime/{data,schemas}
mkdir -p packages/fix-jlk-runtime/tests
mkdir -p apps/web/report-contracts/profiles/fix-jlk-patient-questionnaire/v2
```
