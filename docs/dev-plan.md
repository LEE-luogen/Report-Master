# 报告大师 开发计划

## 1. 阶段总览

| 阶段 | 目标 | 主要产物 | 状态 |
|---|---|---|---|
| 1 | 项目骨架 + 协议 schema | docs/schemas/* · 目录结构 · README | ✅ 完成 |
| 2 | skill 改造为内容生成器 | apps/content-service/scripts/build_structured_content.py · 调整后的 build_payload | ✅ 完成 |
| 3 | content-service FastAPI 化 | apps/content-service/app.py + pytest | ✅ 完成 |
| 4 | template-service | apps/template-service：scan / preflight / render | ⏳ |
| 5 | Next.js 骨架 + Prisma | apps/web 初始化 + DB migration | ⏳ |
| 6 | BullMQ 异步任务流 | worker + job 状态机 | ⏳ |
| 7 | 工作台 + 新建报告流程 | /dashboard、/reports/new | ⏳ |
| 8 | 模板管理 + 占位符设计器三栏 | /templates、/templates/:id/placeholders | ⏳ |
| 9 | 报告记录、诊断、下载 | /reports/:id、/reports/:id/diagnostics | ⏳ |
| 10 | 端到端验证 | 一次完整链路：上传问卷→选模板→生成→下载 docx | ⏳ |

## 2. 数据库（Prisma）

参见设计文档 6.1：`users / report_themes / products / templates / template_versions / placeholders / data_sources / report_jobs / report_job_events`。

- 审计字段：`created_at / updated_at / created_by`
- 软删除：`deleted_at`
- 发布类对象：`status / published_at / published_by`

## 3. API 矩阵

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/data-sources` | 上传问卷 Excel |
| POST | `/api/templates` | 创建模板 |
| POST | `/api/templates/:id/versions` | 上传模板版本（自动扫描占位符） |
| PATCH | `/api/placeholders/:id` | 绑定占位符 |
| POST | `/api/template-versions/:id/preflight` | 用样例内容预检 |
| POST | `/api/template-versions/:id/publish` | 发布模板版本 |
| POST | `/api/report-jobs` | 创建生成任务 |
| GET | `/api/report-jobs/:id` | 查询任务状态 |
| GET | `/api/report-jobs/:id/download` | 下载完成的 docx |
| GET | `/api/report-jobs/:id/diagnostics` | 查看失败诊断 |
| POST | `/internal/content/generate` | content-service 生成内容 |
| POST | `/internal/template/scan` | template-service 扫描占位符 |
| POST | `/internal/template/render` | template-service 渲染 docx |

## 4. 任务状态机

```
draft → queued → parsing → generating_content
                      ├→ content_failed
                      └→ rendering_template
                              ├→ template_failed
                              └→ validating
                                       ├→ failed
                                       └→ completed
```

每阶段必须记录 `report_job_events` 行：phase / level / message / payload。

## 5. 验收清单

### Skill 改造（阶段 2-3）
- [x] `python3 -m pytest -q` 全绿（116 passed），未删除旧测试
- [x] 新增 `test_structured_content_v1.py` 覆盖 6 场景：合格输出、重点题号缺失、4.x 字数不足、5.3 缺载体、固定维度命中、动态维度命中
- [x] FastAPI `/generate` 对样例返回 200 + JSON Schema 合法 （`test_service_api.py` 6 场景通过）

### 模板服务（阶段 4）
- [ ] `/scan` 能枚举 efficacy 模板全部占位符
- [ ] 未绑定必填项时 `/preflight` 返回失败 + 明确错误
- [ ] `/render` 输出 docx 与原 pipeline 等价（章节、表格、图表存在性）
- [ ] 渲染结果不残留 `{{...}}` 与 None/nan/null

### Web（阶段 5-9）
- [ ] 工作台不是营销 hero，含真实数据卡片
- [ ] 新建报告页 5 步可前后切换、含 loading/empty/error/success；五步为：① 基础信息 ② 上传问卷 ③ 选择重点问题 ④ 选择模板 ⑤ 确认生成
- [ ] 模板设计器三栏布局，点击占位符联动右侧字段树
- [ ] 失败诊断以抽屉展开，不跳页

### 端到端（阶段 10）
- [ ] 一次完整链路 ≤ 60s
- [ ] 任一阶段失败：无可下载 docx，诊断完整

## 6. 风险

- Word OOXML 复杂度 → 模板服务必须复用现有 render_from_template.py
- 长任务超时 → BullMQ + 前端 SSE/轮询
- 字段漂移 → schema 版本化 + 模板发布前样例预检
