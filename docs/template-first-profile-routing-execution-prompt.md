# 执行提示词：模板优先与多 Profile 路由

你是报告大师项目的执行工程师。请先完整阅读以下设计文档，不得只读摘要：

`/Users/lee/Developer/PersonalProjects/个人研发项目/报告大师/docs/superpowers/specs/2026-06-29-template-first-profile-routing-design.md`

设计文档是本任务的权威依据。开始后先检查当前代码、测试和已有契约，再制定逐任务实施计划并执行。

必须按以下顺序推进：

```text
1. 在 report-contracts 完成江苏康彩 Profile 和模板能力契约
2. 在报告大师完成后端 requirements、任务输入 v2 和数据库快照
3. 把前端改为“先选模板”的动态向导
4. 为 Worker、content-service、template-service 增加 Profile/renderer 注册路由
5. 接入江苏康彩 producer、renderer、模板和七个固定主题
6. 完成回归后清理 efficacy-v1 等旧硬编码
```

关键要求：

- 模板选择必须是新建报告第一步。
- 是否显示“选择重点问题”由后端返回的模板 requirements 决定。
- Fix-JLK 必须选择两道重点题；江苏康彩不得显示该步骤。
- 前端不得通过模板名称、模板 ID 或 Profile ID 写条件分支。
- `key_issue_question_refs` 不再是所有报告任务的全局必填字段。
- 服务端必须重新校验动态输入，不能只相信前端。
- Worker 按 `profile_id` 路由内容 producer，按 `renderer_id` 路由模板 renderer。
- content-service 只生成标准内容信封，不生成 Word。
- template-service 不解析问卷、不调用 LLM。
- 江苏康彩契约必须基于完整 `report_payload` 语义，不基于 AI 草稿 JSON。
- 不得把江苏康彩强塞进现有 `content-v1`。
- 不得保留 `efficacy-v1` 静默回退。
- 保留历史任务和 `report-job-input-v1` 的迁移期兼容能力。

实施时使用测试驱动方式，每个阶段形成独立、可评审、可回滚的提交。不得把契约、基础设施和江苏康彩接入压成一个无法审查的大提交。

完成前必须证明：

- Fix-JLK 模板显示重点问题步骤并严格要求两题。
- 江苏康彩模板没有重点问题步骤。
- 模板与 Profile 不兼容时任务无法创建。
- Worker 和 template-service 不再硬编码单一模板。
- 江苏康彩七个主题通过契约和端到端验证。
- 当前江苏康彩 Skill 的关键回归场景继续通过。
- 现有 Fix-JLK 报告生成、诊断、下载和历史任务无回归。
- TypeScript 类型检查、前端测试、Python 测试和契约测试全部通过。

过程汇报只说明当前阶段、测试结果、设计冲突和真实阻塞，不逐文件汇报，也不为可逆实现细节停下来询问。

最终回复必须包含：改动摘要、提交列表、测试结果、迁移情况、剩余风险、设计文档验收项对应关系。未满足任一完成门禁时，不得宣称完成。

