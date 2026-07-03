# fix-jlk-runtime

Fix-JLK 患者问卷报告的共享 Runtime（v2）。本包是报告大师仓库内 Fix-JLK 业务的**单一事实来源（SSOT）**：

- 内容契约：AI 草稿输入 schema、envelope 输出 schema
- 业务规则：维度库、内部题号 / 第 N 段守卫、payload 装配、envelope 校验
- 不依赖 FastAPI / Prisma / BullMQ / 外部绝对路径
- 由 `apps/content-service/profiles/fix_jlk/producer_v2.py` 适配 HTTP
- 由 `apps/template-service/scripts/fix_jlk_v2_renderer.py` 适配 Word
- 可由 `tools/export_standalone_skill.py` 导出为独立 Skill

## 版本

| 字段 | 值 |
|---|---|
| Runtime version | `2.0.0` |
| Profile | `fix-jlk-patient-questionnaire@2.0.0` |
| Content schema | `fix-jlk-content-v2` |
| Renderer | `fix-jlk-efficacy-docx-v2` |

v2 破坏性变更（来自外部 Fix-JLK 三个 commit）：

1. `8d58a4d` 阻止 `q\d+` / `第N段` 进入报告正文
2. `e943398` 删除 disclaimer payload 与最终页面，规范表格与中文引号
3. `26dc582` 修正维度及子标题名称

## 公共 API

```python
from fix_jlk_runtime import (
    PROFILE_ID, PROFILE_VERSION, CONTENT_SCHEMA, RENDERER_ID, RUNTIME_VERSION,
)
```

envelope 装配与校验（Task 2 起可用）：

```python
from fix_jlk_runtime.api import build_envelope, validate_envelope
```

## 同步

```bash
python3 packages/fix-jlk-runtime/tools/sync_contracts.py --check
```

退出码：

- `0` 同步
- `2` 漂移

## 测试

```bash
.venv/bin/python -m pytest packages/fix-jlk-runtime/tests -q
```
