# Report Contract System Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 建立独立的 `report-contracts` 项目，用版本化 Profile 和 JSON Schema 定义、验证并治理 Fix-JLK 与 GKTJ-Pt 两种报告内容契约。

**Architecture:** 使用“最小公共内容信封 + 报告类型专属 Schema + 模板能力声明”的结构。Python 库和 CLI 负责 Schema、跨字段语义、模板兼容及破坏性变更检查，不调用 LLM、不解析问卷、不渲染 Word。

**Tech Stack:** Python 3.12、Pydantic 2、jsonschema Draft 2020-12、Typer、pytest、pytest-cov、SemVer。

---

## 0. 执行约束

- 执行前必须完整阅读设计文档：`/Users/lee/Developer/PersonalProjects/个人研发项目/报告大师/docs/superpowers/specs/2026-06-29-report-contract-system-design.md`。
- 新项目目录名固定为 `report-contracts`。
- 本计划中的路径均相对于新项目根目录。
- 参考源目录只读，禁止修改或格式化。
- 每个任务完成后运行指定测试并单独提交。
- Profile 在负责人审核前只能标记为 `review`，禁止标记为 `published`。
- 遇到参考资料冲突时记录到 `docs/source-conflicts.md`，禁止静默猜测。

## 1. 目标文件结构

```text
report-contracts/
├── pyproject.toml
├── README.md
├── src/report_contracts/
│   ├── __init__.py
│   ├── cli.py
│   ├── errors.py
│   ├── loader.py
│   ├── models.py
│   ├── validator.py
│   ├── semantic.py
│   ├── compatibility.py
│   └── schema_diff.py
├── schemas/core/
│   ├── report-content-envelope.v1.schema.json
│   ├── report-profile.v1.schema.json
│   ├── field-catalog.v1.schema.json
│   └── template-capability.v1.schema.json
├── registry/profiles.json
├── profiles/fix-jlk-patient-questionnaire/v1/
│   ├── profile.json
│   ├── content.schema.json
│   ├── field-catalog.json
│   ├── template-capability.example.json
│   ├── source-map.md
│   ├── examples/minimal.json
│   ├── examples/full.json
│   └── fixtures/invalid/
├── profiles/gktj-patient-questionnaire/v1/
│   ├── profile.json
│   ├── content.schema.json
│   ├── field-catalog.json
│   ├── template-capability.example.json
│   ├── source-map.md
│   ├── examples/minimal.json
│   ├── examples/full.json
│   └── fixtures/invalid/
├── tests/
│   ├── test_core_schemas.py
│   ├── test_profile_loader.py
│   ├── test_content_validation.py
│   ├── test_gktj_semantics.py
│   ├── test_template_compatibility.py
│   ├── test_schema_diff.py
│   └── test_cli.py
└── docs/
    ├── architecture.md
    ├── versioning.md
    ├── source-conflicts.md
    ├── report-master-integration.md
    └── audit/
        ├── acceptance-matrix.md
        ├── test-report.md
        ├── decisions.md
        └── open-issues.md
```

## Task 1: 初始化独立项目和测试基线

**Files:**
- Create: `pyproject.toml`
- Create: `src/report_contracts/__init__.py`
- Create: `src/report_contracts/cli.py`
- Create: `tests/test_cli.py`
- Create: `README.md`

- [ ] **Step 1: 创建失败的 CLI 测试**

```python
from typer.testing import CliRunner

from report_contracts.cli import app


runner = CliRunner()


def test_version_command() -> None:
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert result.stdout.strip() == "report-contracts 0.1.0"
```

- [ ] **Step 2: 创建项目配置并运行失败测试**

`pyproject.toml` 必须声明：

```toml
[project]
name = "report-contracts"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = [
  "jsonschema>=4.23,<5",
  "pydantic>=2.9,<3",
  "typer>=0.12,<1",
  "packaging>=24,<26"
]

[project.optional-dependencies]
dev = ["pytest>=8,<9", "pytest-cov>=5,<7"]

[project.scripts]
report-contracts = "report_contracts.cli:app"

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-q"
```

Run: `python3 -m pytest tests/test_cli.py -q`  
Expected: FAIL，因为 `report_contracts.cli` 尚未定义 `app`。

- [ ] **Step 3: 实现最小 CLI**

```python
import typer

app = typer.Typer(no_args_is_help=True)


@app.command()
def version() -> None:
    typer.echo("report-contracts 0.1.0")
```

- [ ] **Step 4: 运行测试**

Run: `python3 -m pytest tests/test_cli.py -q`  
Expected: `1 passed`。

- [ ] **Step 5: 提交**

```bash
git add pyproject.toml README.md src tests/test_cli.py
git commit -m "chore: initialize report contracts project"
```

## Task 2: 定义四类核心 Schema

**Files:**
- Create: `schemas/core/report-content-envelope.v1.schema.json`
- Create: `schemas/core/report-profile.v1.schema.json`
- Create: `schemas/core/field-catalog.v1.schema.json`
- Create: `schemas/core/template-capability.v1.schema.json`
- Create: `tests/test_core_schemas.py`

- [ ] **Step 1: 编写 Schema 自校验测试**

```python
import json
from pathlib import Path

from jsonschema import Draft202012Validator


CORE = Path("schemas/core")


def test_all_core_schemas_are_valid_draft_2020_12() -> None:
    paths = sorted(CORE.glob("*.schema.json"))
    assert len(paths) == 4
    for path in paths:
        Draft202012Validator.check_schema(json.loads(path.read_text()))
```

- [ ] **Step 2: 运行失败测试**

Run: `python3 -m pytest tests/test_core_schemas.py -q`  
Expected: FAIL，实际 Schema 数量为 0。

- [ ] **Step 3: 实现公共信封 Schema**

公共信封必须：

- 固定 `contract_version=report-content-envelope-v1`；
- 要求 `profile_id/profile_version/content_schema/meta/content/quality`；
- `quality.status` 只允许 `passed/failed`；
- `additionalProperties=false`；
- 公共 `meta` 只包含设计方案第 5.1 节字段。

- [ ] **Step 4: 实现 Profile、字段目录和模板能力 Schema**

精确落实设计方案第 5.2–5.4 节，并满足：

- 所有对象默认 `additionalProperties=false`；
- Profile 状态枚举固定为 `draft/review/published/deprecated`；
- JSON Pointer 必须以 `/` 开头；
- 模板版本范围使用非空字符串，具体 SemVer 解析由 Python 处理；
- 每个核心 Schema 都有唯一 `$id`。

- [ ] **Step 5: 运行测试**

Run: `python3 -m pytest tests/test_core_schemas.py -q`  
Expected: PASS。

- [ ] **Step 6: 提交**

```bash
git add schemas/core tests/test_core_schemas.py
git commit -m "feat: define core report contract schemas"
```

## Task 3: 实现稳定错误模型和 Profile Loader

**Files:**
- Create: `src/report_contracts/errors.py`
- Create: `src/report_contracts/models.py`
- Create: `src/report_contracts/loader.py`
- Create: `registry/profiles.json`
- Create: `tests/test_profile_loader.py`

- [ ] **Step 1: 编写失败测试**

```python
from pathlib import Path

import pytest

from report_contracts.errors import ContractError
from report_contracts.loader import ProfileRegistry


def test_unknown_profile_has_stable_error_code(tmp_path: Path) -> None:
    registry = ProfileRegistry(tmp_path)
    with pytest.raises(ContractError) as exc:
        registry.load("missing-profile", "1.0.0")
    assert exc.value.code == "PROFILE_NOT_FOUND"
```

- [ ] **Step 2: 运行失败测试**

Run: `python3 -m pytest tests/test_profile_loader.py -q`  
Expected: FAIL，因为模块尚不存在。

- [ ] **Step 3: 实现错误对象**

```python
from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class ContractError(Exception):
    code: str
    message: str
    path: str | None = None
    expected: Any = None
    actual: Any = None
    details: list[dict[str, Any]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "path": self.path,
            "expected": self.expected,
            "actual": self.actual,
            "details": self.details,
        }
```

- [ ] **Step 4: 实现注册表加载规则**

`ProfileRegistry.load(profile_id, profile_version)` 必须：

- 从 `registry/profiles.json` 查找目录；
- 拒绝未知 Profile；
- 拒绝未登记版本；
- 加载 `profile.json/content.schema.json/field-catalog.json`；
- 返回不可变的 Pydantic 模型；
- 路径逃逸时返回 `PROFILE_INVALID`。

- [ ] **Step 5: 补充成功、未知版本、路径逃逸测试并运行**

Run: `python3 -m pytest tests/test_profile_loader.py -q`  
Expected: 全部 PASS。

- [ ] **Step 6: 提交**

```bash
git add src/report_contracts/errors.py src/report_contracts/models.py src/report_contracts/loader.py registry tests/test_profile_loader.py
git commit -m "feat: add profile registry loader"
```

## Task 4: 建立 Fix-JLK Profile

**Files:**
- Create: `profiles/fix-jlk-patient-questionnaire/v1/profile.json`
- Create: `profiles/fix-jlk-patient-questionnaire/v1/content.schema.json`
- Create: `profiles/fix-jlk-patient-questionnaire/v1/field-catalog.json`
- Create: `profiles/fix-jlk-patient-questionnaire/v1/template-capability.example.json`
- Create: `profiles/fix-jlk-patient-questionnaire/v1/source-map.md`
- Create: `profiles/fix-jlk-patient-questionnaire/v1/examples/minimal.json`
- Create: `profiles/fix-jlk-patient-questionnaire/v1/examples/full.json`
- Create: `profiles/fix-jlk-patient-questionnaire/v1/fixtures/invalid/*.json`
- Modify: `registry/profiles.json`
- Create: `tests/test_content_validation.py`

- [ ] **Step 1: 固化源材料清单**

读取设计方案第 9.1 节全部材料。在 `source-map.md` 中逐项记录：

```text
源字段/规则 → 目标 JSON Pointer → 结构校验或语义校验 → 来源文件
```

禁止从记忆重建当前 `content-v1`。

- [ ] **Step 2: 编写无损接受测试**

测试必须加载报告大师现有 `structured_content.v1.schema.json` 的代表性合法样例，包装为公共信封后，验证目标 `fix-jlk-content-v1` 接受全部原字段且不改变字段值。

- [ ] **Step 3: 运行失败测试**

Run: `python3 -m pytest tests/test_content_validation.py -q`  
Expected: FAIL，因为 Fix-JLK Profile 尚不存在。

- [ ] **Step 4: 建立 Profile 和专属 Schema**

- `profile_id=fix-jlk-patient-questionnaire`；
- `profile_version=1.0.0`；
- `content_schema=fix-jlk-content-v1`；
- `status=review`；
- 专属 `content` 结构必须无损覆盖当前 `content-v1` 的 `sections` 和 `attachments`；
- 不在本任务重新设计章节。

- [ ] **Step 5: 建立字段目录和模板能力样例**

字段目录至少覆盖报告大师 `docs/schemas/README.md` 中列出的全部稳定路径，并转换为公共信封下的 JSON Pointer。

- [ ] **Step 6: 建立正反例**

至少创建：

- `minimal.json`
- `full.json`
- `missing-preface.json`
- `invalid-chart-type.json`
- `duplicate-question-ref.json`
- `missing-recommendations.json`
- `quality-failed.json`

每个反例只违反一个主要规则。

- [ ] **Step 7: 运行测试**

Run: `python3 -m pytest tests/test_content_validation.py -q`  
Expected: 正例 PASS；反例均以预期错误码 FAIL。

- [ ] **Step 8: 提交**

```bash
git add profiles/fix-jlk-patient-questionnaire registry tests/test_content_validation.py
git commit -m "feat: add fix-jlk report profile"
```

## Task 5: 建立 GKTJ-Pt Profile

**Files:**
- Create: `profiles/gktj-patient-questionnaire/v1/profile.json`
- Create: `profiles/gktj-patient-questionnaire/v1/content.schema.json`
- Create: `profiles/gktj-patient-questionnaire/v1/field-catalog.json`
- Create: `profiles/gktj-patient-questionnaire/v1/template-capability.example.json`
- Create: `profiles/gktj-patient-questionnaire/v1/source-map.md`
- Create: `profiles/gktj-patient-questionnaire/v1/examples/minimal.json`
- Create: `profiles/gktj-patient-questionnaire/v1/examples/full.json`
- Create: `profiles/gktj-patient-questionnaire/v1/fixtures/invalid/*.json`
- Modify: `registry/profiles.json`
- Create: `tests/test_gktj_semantics.py`

- [ ] **Step 1: 读取并映射 GKTJ 源材料**

完整读取设计方案第 9.2 节资料。`source-map.md` 必须区分：

- AI 内容字段；
- 问卷确定性字段；
- 模板表现规则；
- 质量校验规则；
- 遗留渲染实现细节。

模板字体、段落间距和 OOXML 操作不得进入内容 Schema。

- [ ] **Step 2: 编写结构和语义失败测试**

测试必须覆盖：

```python
def test_question_analysis_and_attachment_refs_must_match(): ...
def test_each_question_has_exactly_one_chart(): ...
def test_analysis_clean_length_is_300_to_400(): ...
def test_attachment_options_do_not_expose_percentage(): ...
def test_positive_and_improvement_feedback_are_required(): ...
def test_question_sequence_is_stable(): ...
```

- [ ] **Step 3: 运行失败测试**

Run: `python3 -m pytest tests/test_gktj_semantics.py -q`  
Expected: FAIL，因为 Profile 和语义校验器尚不存在。

- [ ] **Step 4: 实现 GKTJ 专属 Schema**

严格落实设计方案第 6.2 节。逐题分析、图表数据和附件题目必须使用稳定 `question_ref` 关联，不使用标题关联。

- [ ] **Step 5: 建立字段目录**

字段目录必须至少覆盖：

- 报告标题、品种、地区、时间、样本量；
- 引言；
- 逐题分析重复块；
- 单题图表；
- 积极反馈；
- 待改进反馈；
- 综合建议；
- 附件题目重复块。

- [ ] **Step 6: 建立正反例**

至少创建：

- `minimal.json`
- `full.json`
- `missing-introduction.json`
- `question-chart-count-mismatch.json`
- `question-ref-order-mismatch.json`
- `analysis-too-short.json`
- `attachment-leaks-percentages.json`
- `missing-improvement-feedback.json`

- [ ] **Step 7: 运行测试**

Run: `python3 -m pytest tests/test_gktj_semantics.py -q`  
Expected: 正例 PASS；每个反例返回对应稳定错误码。

- [ ] **Step 8: 提交**

```bash
git add profiles/gktj-patient-questionnaire registry tests/test_gktj_semantics.py
git commit -m "feat: add gktj patient report profile"
```

## Task 6: 实现内容结构和语义校验器

**Files:**
- Create: `src/report_contracts/validator.py`
- Create: `src/report_contracts/semantic.py`
- Modify: `tests/test_content_validation.py`
- Modify: `tests/test_gktj_semantics.py`

- [ ] **Step 1: 编写路由测试**

```python
def test_validator_routes_by_profile_and_schema(registry, gktj_example):
    result = validate_content(gktj_example, registry)
    assert result.status == "passed"
    assert result.profile_id == "gktj-patient-questionnaire"
```

- [ ] **Step 2: 实现两阶段校验**

`validate_content()` 必须按顺序：

1. 校验公共信封；
2. 加载 Profile；
3. 检查 `content_schema` 与 Profile 一致；
4. 用专属 Schema 校验 `content`；
5. 运行 Profile 对应语义校验器；
6. 汇总全部可定位错误，不因第一个字段错误提前退出。

- [ ] **Step 3: 实现 GKTJ 语义规则**

清洗字符长度必须使用同一个纯函数：

```python
def clean_text_length(value: str) -> int:
    return len("".join(value.split()))
```

实现设计方案第 6.2 节的跨字段规则，并为每类失败设置稳定错误码和 JSON Pointer。

- [ ] **Step 4: 运行内容测试**

Run: `python3 -m pytest tests/test_content_validation.py tests/test_gktj_semantics.py -q`  
Expected: 全部 PASS。

- [ ] **Step 5: 提交**

```bash
git add src/report_contracts/validator.py src/report_contracts/semantic.py tests
git commit -m "feat: validate profile-specific report content"
```

## Task 7: 实现模板兼容性检查

**Files:**
- Create: `src/report_contracts/compatibility.py`
- Create: `tests/test_template_compatibility.py`

- [ ] **Step 1: 编写四类不兼容测试**

分别覆盖：

- Profile 不同；
- Profile 版本不在范围内；
- 缺少必需字段；
- 缺少需要的图表类型。

- [ ] **Step 2: 运行失败测试**

Run: `python3 -m pytest tests/test_template_compatibility.py -q`  
Expected: FAIL，因为兼容检查器尚不存在。

- [ ] **Step 3: 实现兼容算法**

`check_template_compatibility(profile, field_catalog, declaration)` 必须：

- 使用 `packaging.specifiers.SpecifierSet` 检查版本范围；
- 对必需字段做集合差；
- 对 Profile 需要的图表类型做集合差；
- 返回所有错误而不是只返回第一个；
- 对格式错误的版本范围返回 `PROFILE_VERSION_UNSUPPORTED`，不得抛出裸异常。

- [ ] **Step 4: 运行测试**

Run: `python3 -m pytest tests/test_template_compatibility.py -q`  
Expected: 全部 PASS。

- [ ] **Step 5: 提交**

```bash
git add src/report_contracts/compatibility.py tests/test_template_compatibility.py
git commit -m "feat: check template and profile compatibility"
```

## Task 8: 实现 Schema 破坏性变更检测

**Files:**
- Create: `src/report_contracts/schema_diff.py`
- Create: `tests/test_schema_diff.py`

- [ ] **Step 1: 编写破坏性变更测试**

必须识别：

- 删除属性；
- 新增必需属性；
- 字段类型改变或收窄；
- 枚举值减少；
- 数组最小数量提高；
- 字符串最小长度提高。

- [ ] **Step 2: 编写非破坏性变更测试**

必须允许：

- 新增可选属性；
- 扩大枚举；
- 放宽最大长度；
- 只修改 `title/description/examples`。

- [ ] **Step 3: 实现首期确定性比较器**

比较器只实现上述明确规则。遇到无法证明兼容的复杂 `$ref/oneOf/if-then-else` 变化时，返回 `BREAKING_CHANGE_DETECTED` 且 `reason=manual_review_required`，禁止默认判定兼容。

- [ ] **Step 4: 运行测试**

Run: `python3 -m pytest tests/test_schema_diff.py -q`  
Expected: 全部 PASS。

- [ ] **Step 5: 提交**

```bash
git add src/report_contracts/schema_diff.py tests/test_schema_diff.py
git commit -m "feat: detect breaking schema changes"
```

## Task 9: 完成 CLI

**Files:**
- Modify: `src/report_contracts/cli.py`
- Modify: `tests/test_cli.py`

- [ ] **Step 1: 编写命令级测试**

CLI 必须支持：

```text
report-contracts validate-profile <profile-dir> --json
report-contracts validate-content <content-json> --registry <registry-json> --json
report-contracts check-template <profile-id> <profile-version> <template-json> --json
report-contracts compare-schema <old-schema> <new-schema> --json
report-contracts list-profiles --json
```

测试必须断言退出码：成功为 0，契约失败为 1，命令输入错误为 2。

- [ ] **Step 2: 实现 CLI 和 JSON 输出**

所有 `--json` 输出必须包含：

```json
{"status":"passed|failed","errors":[],"warnings":[]}
```

禁止输出 traceback 或绝对源路径。非 JSON 模式提供简洁的人类可读摘要。

- [ ] **Step 3: 运行 CLI 测试**

Run: `python3 -m pytest tests/test_cli.py -q`  
Expected: 全部 PASS。

- [ ] **Step 4: 手工验收两个正例**

Run:

```bash
report-contracts validate-content profiles/fix-jlk-patient-questionnaire/v1/examples/full.json --registry registry/profiles.json --json
report-contracts validate-content profiles/gktj-patient-questionnaire/v1/examples/full.json --registry registry/profiles.json --json
```

Expected: 两条命令均退出 0 且返回 `"status":"passed"`。

- [ ] **Step 5: 提交**

```bash
git add src/report_contracts/cli.py tests/test_cli.py
git commit -m "feat: expose report contract validation cli"
```

## Task 10: 编写治理和集成文档

**Files:**
- Create: `docs/architecture.md`
- Create: `docs/versioning.md`
- Create: `docs/source-conflicts.md`
- Create: `docs/report-master-integration.md`
- Modify: `README.md`

- [ ] **Step 1: 编写架构文档**

必须说明：

- 为什么不用万能章节 Schema；
- 公共信封、Profile、字段目录和模板声明的责任边界；
- JSON Schema 与 Python 语义校验的分工；
- 新 Skill 的标准接入顺序。

- [ ] **Step 2: 编写版本治理文档**

必须包含设计方案第 7 节规则，以及以下发布门禁：

```text
draft → review → published → deprecated
```

只有项目负责人可以把 `review` 改为 `published`。

- [ ] **Step 3: 编写报告大师集成建议**

只写建议，不修改报告大师。建议必须覆盖：

- report job 增加 `profile_id/profile_version`；
- content-service 按 Profile 输出公共信封；
- template-service 先执行模板兼容检查；
- 模板列表按 Profile 过滤；
- 旧 `content-v1` 通过 Fix-JLK Profile 兼容迁移；
- GKTJ Skill 内容化和 GKTJ Word 模板化是两个后续独立项目。

- [ ] **Step 4: 更新 README 快速使用说明**

README 必须包含安装、五条 CLI 命令、目录结构和新增 Profile 的最短流程。

- [ ] **Step 5: 扫描禁止占位词**

Run: `rg -n "TBD|TODO|待补充|以后实现|暂不处理" README.md docs profiles`  
Expected: 无输出。

- [ ] **Step 6: 提交**

```bash
git add README.md docs
git commit -m "docs: document contract governance and integration"
```

## Task 11: 生成最终审核包

**Files:**
- Create: `docs/audit/acceptance-matrix.md`
- Create: `docs/audit/test-report.md`
- Create: `docs/audit/decisions.md`
- Create: `docs/audit/open-issues.md`

- [ ] **Step 1: 建立验收矩阵**

逐项映射设计方案第 10、11 节：

```text
要求 → 实现文件 → 测试名称 → 验证结果 → 审核人结论
```

“审核人结论”初始统一为“待负责人审核”，不能由执行 AI 填写通过。

- [ ] **Step 2: 运行完整测试和覆盖率**

Run: `python3 -m pytest --cov=report_contracts --cov-report=term-missing --cov-fail-under=90`  
Expected: 全部测试通过，覆盖率不低于 90%。

- [ ] **Step 3: 运行完整契约验收**

依次校验：

- 四个核心 Schema；
- 两个 Profile；
- 四个正例；
- 每个反例均失败；
- 两个模板能力样例均兼容自己的 Profile；
- 两个模板能力样例交叉检查时均不兼容。

- [ ] **Step 4: 写入测试报告**

`test-report.md` 必须记录：

- Python 版本；
- 依赖版本；
- 测试总数和结果；
- 覆盖率；
- CLI 验收命令及退出码；
- 失败测试或跳过测试。若没有，明确写“无”。

- [ ] **Step 5: 写入决策和未决问题**

`decisions.md` 记录所有偏离源 Skill 的主动决策及理由。  
`open-issues.md` 只记录会影响后续 Skill 或模板实施的问题；没有则明确写“当前无未决问题”。

- [ ] **Step 6: 证明未修改参考项目**

记录执行前后两个参考目录的 Git 状态或文件校验摘要。若源目录不是 Git 仓库，记录关键参考文件的 SHA-256 前后值。

- [ ] **Step 7: 最终自检**

Run:

```bash
python3 -m pytest --cov=report_contracts --cov-fail-under=90
report-contracts list-profiles --json
rg -n "TBD|TODO|待补充|以后实现|暂不处理" README.md docs profiles
```

Expected:

- 测试退出 0；
- 注册表包含两个 `review` Profile；
- 占位词扫描无输出。

- [ ] **Step 8: 提交审核包**

```bash
git add docs/audit
git commit -m "docs: add report contracts audit package"
```

## 2. 执行 AI 的最终回复格式

执行完成后，只按以下结构回复：

```text
项目路径：
当前提交：
测试结果：
覆盖率：
已实现 Profile：
核心设计决策：
来源冲突：
未决问题：
参考项目是否被修改：
审核入口：docs/audit/acceptance-matrix.md
```

不得宣称“已发布”。只能说明“实现完成，等待负责人审核”。

