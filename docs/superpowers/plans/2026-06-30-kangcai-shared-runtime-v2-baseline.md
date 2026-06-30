# 江苏康彩共享运行时 v2 - Phase 0 基线

> 分支：`codex/kangcai-shared-runtime-v2`
> Worktree：`.worktrees/kangcai-shared-runtime-v2`
> 起始 HEAD：`586bb5f`（`chore: ignore local worktrees`）
> 执行时间：2026-06-30 Asia/Shanghai
> Python：3.14.0 (`/Library/Frameworks/Python.framework/Versions/3.14/bin/python3`)

## 1. 独立 Skill 39 项测试基线

来源：`/Users/lee/Developer/CompanyProjects/贝医项目/爱诺模版测试集合/爱诺skill合集/江苏康彩-skill`

```
python3 -m unittest discover -s tests -v
Ran 39 tests in 0.545s
OK
```

完整测试名单（节选关键）：

- `ThemeLibraryTests`（5）：主题库 7 主题、82 题形状、依从主题源题序 `1,3,5,9,2,4,6,7,8,10`。
- `PercentParsingTests`（9）：百分比解析与 1% probe。
- `QuestionBindingTests`（5）：题干标准化与篡改检测。
- `PreflightTests`（7）：禁用词、pct 越界、单选合计、真实问卷通过。
- `TemplatePreflightTests`（1）。
- `FinalValidatePayloadTests`（3）：篡改标题/表格逐单元格检测。
- `RealQuestionnaireE2ETests`（3）：依从-重庆、疗效-浙江、疗效 q6_d=1%。
- `StructureTests`（2）：模板无 chart/embed、SKILL.md 依赖声明。

## 2. 真实样本登记（只读回归夹具）

| 名称 | 路径 | SHA-256 |
|---|---|---|
| 依从-重庆 XLSX | `tests/fixtures/real/adherence-chongqing.xlsx` | `c5fb743c71a034215322abdb8bae3cd6f42432c4abc4a5f57d23f38a524a4a1b` |
| 依从-重庆 content.json | `tests/fixtures/real/adherence-chongqing-content.json` | `0c15392d9155ea54ae58f6364929550544d33692861e1ffaf4f4216999cc1681` |
| 疗效-浙江 XLSX | `tests/fixtures/real/efficacy-zhejiang.xlsx` | `35be491022872a2a00b262cea704f74156919e07ef022cb826b22ccb462b515f` |
| 疗效-浙江 content.json | `tests/fixtures/real/efficacy-zhejiang-content.json` | `6268edad0b5542b343930931c3a9922c98165faf18932c50c9609e8874c9310e` |
| 用户提供的重庆 XLSX | `/Users/lee/Developer/CompanyProjects/贝医项目/报告生成所需内容/05-2.问卷选项统计-依从患者-重庆市.xlsx` | `c5fb743c71a034215322abdb8bae3cd6f42432c4abc4a5f57d23f38a524a4a1b`（与 Skill 一致） |

**已确认**：用户提供的"05-2.问卷选项统计-依从患者-重庆市.xlsx" 与 Skill 自带 `adherence-chongqing.xlsx` 字节完全一致。

**PLAN 中"上海 1859"**：用户在 Phase 0 沟通中说明只是示意，不存在对应真实 XLSX。本任务真实 E2E 范围设为：

- 重庆 依从 (n=941)
- 浙江 疗效 (n=1445)
- 第三套以 Skill master/satisfaction fixture 或合成数据补齐，交付报告显式说明。

## 3. Skill 资产 SHA-256

| 文件 | SHA-256 |
|---|---|
| `assets/templates/kangcai-report-template.docx` | `7f66a5fda829ecda93fddeab38a212dc156c6ae180f96222193fcb83327f5516` |
| `assets/templates/manifest.json` | `a398753fa3b011c14de8040562f45fb06c729380e263c63036a40b3bd72c75e4` |
| `data/theme_library.json` | `35d80312f04425beefc297240e2fa490c2e84bf1ac80c5dd728a4acfce214855` |

## 4. 当前项目测试基线

### apps/content-service

```
python3 -m unittest discover -s tests
Ran 346 tests in 4.451s
FAILED (failures=2, skipped=9)
```

**2 项失败，均为预存在问题，与本任务无关：**

1. `tests.test_ai_markdown_pipeline.TestAIMarkdownPipeline.test_01_generate_markdown_endpoint`
   - 失败原因：OpenAI API 鉴权失败 `Authentication Fails (governor)`，外部环境问题。
2. `tests.test_structured_content_v1.StructuredContentV1Test.test_dynamic_dimensions_from_meta_json`
   - 失败原因：`structured_content.v1.schema.json` 的 `quality.status` 枚举为 `["passed","failed"]`，但代码当前返回 `"review_required"`。预存在的 schema 偏移，与康彩无关。

本任务**不修复**这两项，但需确保不增加新的失败、不在最终验证中倒退到 >2 项 failures。

### apps/template-service

```
python3 -m unittest discover -s tests
Ran 12 tests in 0.700s
OK
```

### apps/web

待执行（Phase 7 数据库迁移后一并验证）。

## 5. 当前 v1 康彩实现盘点（待 Phase 10 删除）

- `apps/content-service/profiles/kangcai/producer.py`（含 dim_size=5、六章 Markdown prompt、默认洞察/总结）。
- `apps/template-service/scripts/kangcai_renderer.py`（OOXML、表格、章节、段落样式硬编码）。
- `apps/template-service/scripts/build_kangcai_template.py`。
- `apps/template-service/scripts/renderer_registry.py` 注册 `kangcai-docx-v1`。
- `apps/template-service/templates/kangcai/`（错误模板）。
- `apps/web/src/worker/{index,stream}.ts` 中按 Profile ID 硬分支的 markdown 草稿处理。
- `apps/web/report-contracts/profiles/jiangsu-kangcai-patient-questionnaire/v1/`（v1 Profile）。

**清理顺序**：必须在 v2 验证通过、新模板默认且 v1 任务迁移完成后才删除。Phase 10 前禁止删除。

## 6. 阻塞项与偏差

- 上海 1859 样本缺失（用户确认无）→ 真实 E2E 覆盖 2 套真实 + 1 套合成或 Skill master fixture。
- content-service 2 项预存失败不在本任务修复范围。
- Python 3.14 + macOS 环境基线确认。

## 7. Phase 1+ 环境约束（用户硬约束）

- **禁止向系统 Python 全局执行 editable install**。所有 Phase 必须使用
  worktree 内 `.venv`（带 `--system-site-packages` 以复用 `openpyxl`、
  `python-docx`、`jsonschema` 等），或通过 `PYTHONPATH=packages/jskc-runtime/src`
  方式验证。
- 容器/CI 构建仍保留 `pip install -e packages/jskc-runtime` 路径，
  但本地开发不允许污染系统 site-packages。
- 迁移模块必须使用 package 相对导入 (`from .question_binding import bind`)，
  禁止保留任何 `sys.path.insert()` 或裸模块导入。
- `build_payload()` 的 `分类N` fallback 必须由严格 preflight 阻止；
  对应 Phase 1 落地：在 `payload.build()` 中加入对 `category_labels` 数量
  与原 Skill `preflight_content` 同等强度的最终守门，确保即使绕过
  preflight 直接调用 `build()` 也不会向生产输出 `分类N` 占位文本。

## 8. 真实 E2E 三套覆盖方案（PLAN 第十节"上海 1859"偏差）

| # | 样本 | 来源 | 覆盖目的 |
|---|------|------|----------|
| 1 | 重庆-依从 n=941 | Skill `tests/fixtures/real/adherence-chongqing.xlsx`（用户 XLSX SHA 一致） | 跨题号重排（1,3,5,9,2,4,6,7,8,10）路径 |
| 2 | 浙江-疗效 n=1445 | Skill `tests/fixtures/real/efficacy-zhejiang.xlsx` | 14 题/6 维度的最大主题 |
| 3 | 满意度 master fixture | Skill `tests/fixtures/master-questionnaire.xlsx` + `master-content.json`（公司已合成且通过 Skill 39 项回归） | 12 题/6 维度 satisfaction 主题；上海 1859 真实 XLSX 缺失，使用此 master 替代 |

交付报告将明确披露第 3 套是 master 合成数据，并标记"上海 1859 真实样本待用户补齐后单独回归"。

## 9. v1 清理时序硬约束

PLAN 第十一节要求"不得先删除旧实现"。本任务严格遵守的顺序：

1. **Phase 1-6 期间 v1 完全保留**：
   - 不修改 `apps/web/report-contracts/profiles/.../v1/`。
   - 不修改 `apps/content-service/profiles/kangcai/producer.py`。
   - 不修改 `apps/template-service/scripts/kangcai_renderer.py`。
   - 不修改 `renderer_registry.py` 中 `kangcai-docx-v1` 注册。
   - 不修改 Worker 与预览中的 v1 处理路径。
2. **Phase 4-6 期间 v2 以新文件并存**：v2 producer/renderer/profile 全部新建，
   旧文件原样保留，仅在 `renderer_registry` / `profile-registry` 注册表中追加 v2 条目。
3. **Phase 7-9 v2 全量通过测试后**：
   - 切换 Profile 注册的 `defaultVersion`。
   - 已完成（completed）任务保持不动。
   - 未开始（v1 draft/queued）任务通过迁移脚本切换。
4. **Phase 10 才执行删除**：v1 producer/renderer/profile 整体物理删除，
   并在同一提交中删除 v1 测试夹具（含"5.1 重点问题分析"）。
5. **回滚策略**：Phase 10 前任一阶段失败可直接 revert 到上一提交，v1 仍工作。
