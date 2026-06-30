# jskc-runtime

江苏康彩共享运行时（Jiangsu Kangcai shared runtime）。

报告大师项目内**唯一**康彩业务逻辑源（SSOT）：

- 主题严格匹配
- 问卷解析（百分比解析、题号绑定）
- 内容预检（字数、禁用词、人数/百分比真实性、单选合计）
- payload 构建（含分类标签严格守门）
- 模板完整性预检（SHA-256 + 原型锚点）
- OOXML 原型克隆渲染
- 最终 DOCX 结构与逐题数据验证

公共 API：

- `jskc_runtime.build_envelope(questionnaire, report_content, theme_name, overrides=None)`
- `jskc_runtime.render_validated(envelope, output_path, template_path=None)`

独立 Skill (`江苏康彩-skill`) 由 `tools/export_standalone_skill.py` 从本包导出，
**不再手工维护**。

## 本地开发

不允许污染系统 Python：

```bash
# worktree 根目录
python3 -m venv .venv --system-site-packages
.venv/bin/pip install -e packages/jskc-runtime
.venv/bin/python -m unittest discover -s packages/jskc-runtime/tests -v
```

或通过 `PYTHONPATH`：

```bash
PYTHONPATH=packages/jskc-runtime/src python3 -m unittest discover -s packages/jskc-runtime/tests -v
```
