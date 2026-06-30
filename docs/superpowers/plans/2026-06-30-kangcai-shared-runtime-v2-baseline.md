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
- Python 3.14 + macOS 环境基线确认；CI/容器需补 `pip install -e packages/jskc-runtime`（Phase 1）。
