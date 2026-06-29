# 报告大师

面向药企/医学/患者管理团队的 B 端报告生产工具。

## 三层架构

```
Web (Next.js 编排) ── BullMQ ── Worker
                          │
                          ├─→ content-service (FastAPI, Python)   生成 structured_content.v1.json
                          └─→ template-service (FastAPI, Python)  填充 Word 模板并最终验收
```

- **Web/API**：用户、主题、品种、模板、任务 CRUD，状态展示，下载与诊断。
- **content-service**：基于 Fix-JLK-skill 改造，只生成内容 JSON 与 preflight 错误，**不生成 Word**。
- **template-service**：占位符扫描、字段绑定校验、模板填充、最终 docx 验收。

## 目录

```
报告大师/
├── apps/
│   ├── web/                    Next.js + Prisma + BullMQ
│   ├── content-service/        FastAPI - 内容生成 (Python)
│   └── template-service/       FastAPI - 模板填充 (Python)
├── packages/contracts/         共享 Zod schema + 生成的 TS 类型
├── docs/
│   ├── schemas/                3 份版本化 JSON Schema
│   ├── prd.md                  产品需求文档
│   └── dev-plan.md             开发计划
└── samples/                    示例问卷与 structured_content
```

## 协议契约

- `content-v1` — 内容输出
- `template-placeholder-v1` — 模板占位符
- `report-job-input-v1` — 任务入参

详见 [`docs/schemas/README.md`](docs/schemas/README.md)。

## 开发原则

1. skill 只生成内容，不渲染 Word。
2. 模板填充由 template-service 负责。
3. Web 只编排业务流程。
4. 报告生成必须异步，前端轮询任务状态。
5. 失败不得伪装成功，不交付半成品 docx。
6. 占位符靠稳定字段路径绑定，禁止依靠自然语言标题。
7. 所有 schema 版本化，破坏性变更升版本。

完整规则见 `/Users/lee/本地/Obsidian Vault/个人学习/报告大师规范.md`。
