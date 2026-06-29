"""扫描 Word 模板的占位符并生成 placeholder-v1 manifest。

输出符合 docs/schemas/template_placeholder.v1.schema.json 的 dict：

    {
      "contract_version": "template-placeholder-v1",
      "template_id": "efficacy-v1",
      "template_version": "1",
      "content_schema_version": "content-v1",
      "placeholders": [
        {"key": "{{field.meta.product}}", "type": "field",
         "occurrences": 2, "binding_path": "meta.product",
         "required": True, "fallback_policy": "fail", "status": "bound"},
        ...
      ],
      "required_parts": [...]
    }

规则：
  * key 必须匹配 ``{{(field|block|repeat|table|media).<path>}}``
  * binding_path 通过 ``key`` 去掉 ``{{kind.}}`` 和 ``}}`` 推导
  * status: 当 key 出现在传入的 manifest 的 required_singletons / field_placeholders
    时为 ``bound``，否则 ``unbound``
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable

from scripts.template_contract import TemplateContract, load_manifest
from scripts.template_preflight import scan_template_placeholders

PLACEHOLDER_RE = re.compile(
    r"^\{\{(?P<kind>field|block|repeat|table|media)\.(?P<path>[a-zA-Z0-9_.\-]+)\}\}$"
)


def _kind_of(key: str) -> str:
    match = PLACEHOLDER_RE.match(key)
    if not match:
        raise ValueError(f"Invalid placeholder key: {key}")
    return match.group("kind")


def _binding_path_of(key: str) -> str:
    match = PLACEHOLDER_RE.match(key)
    if not match:
        raise ValueError(f"Invalid placeholder key: {key}")
    return match.group("path")


def build_placeholder_manifest(
    contract: TemplateContract,
    *,
    template_version: str = "1",
    template_path_override: Path | None = None,
) -> dict:
    """根据已加载的 contract 扫描模板 docx，构造 placeholder-v1 manifest。

    若提供 ``template_path_override``，则使用该 docx 文件做占位符扫描（用于
    扫描用户上传的模板），否则回退到 contract 内置的 ``template_path``。
    contract 仍然提供「哪些占位符必需」「字段规则」等业务约束。
    """
    template_path = template_path_override or contract.template_path
    occurrences = scan_template_placeholders(template_path)

    bound_keys: set[str] = set()
    bound_keys.update(contract.required_singletons)
    bound_keys.update(contract.optional_singletons)
    bound_keys.update(contract.field_placeholders)
    # repeat_bookmarks 的 token 也算 bound
    bound_keys.update(contract.repeat_bookmarks.keys())

    placeholders: list[dict] = []
    for key in sorted(occurrences.keys()):
        kind = _kind_of(key)
        path = _binding_path_of(key)
        ph: dict = {
            "key": key,
            "type": kind,
            "occurrences": len(occurrences[key]),
            "binding_path": path,
            "required": key in contract.required_singletons or key in contract.field_placeholders,
            "fallback_policy": "fail",
            "status": "bound" if key in bound_keys else "unbound",
        }
        placeholders.append(ph)

    return {
        "contract_version": "template-placeholder-v1",
        "template_id": contract.template_id,
        "template_version": template_version,
        "content_schema_version": "content-v1",
        "placeholders": placeholders,
        "required_parts": list(contract.required_parts),
    }


def load_and_build(
    manifest_path: Path,
    *,
    template_version: str = "1",
    template_path_override: Path | None = None,
) -> dict:
    """加载磁盘 manifest 并产出 placeholder-v1 manifest。"""
    contract = load_manifest(manifest_path)
    return build_placeholder_manifest(
        contract,
        template_version=template_version,
        template_path_override=template_path_override,
    )


def iter_unbound(manifest: dict) -> Iterable[dict]:
    for ph in manifest.get("placeholders", []):
        if ph.get("status") == "unbound":
            yield ph
