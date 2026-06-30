"""Verify kangcai-report-template.docx integrity before rendering.

Migrated from the standalone Skill's ``scripts/template_preflight.py``.
Behaviour is preserved verbatim; only imports and path resolution have
been adapted to the package layout.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn

from . import INTEGRITY_MANIFEST_PATH, TEMPLATE_PATH


def _all_text(elem) -> str:
    return "".join(t.text or "" for t in elem.findall('.//' + qn('w:t')))


def run(template_path: Path | None = None, manifest_path: Path | None = None) -> dict:
    tpath = Path(template_path) if template_path is not None else TEMPLATE_PATH
    mpath = Path(manifest_path) if manifest_path is not None else INTEGRITY_MANIFEST_PATH

    errs: list[str] = []

    with open(tpath, "rb") as f:
        actual_sha = hashlib.sha256(f.read()).hexdigest()

    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    if manifest.get("template_sha256") != actual_sha:
        errs.append(
            f"template_sha256：{actual_sha}；expected {manifest.get('template_sha256')}；"
            "重新运行 build_template_from_master.py 同步 manifest"
        )

    doc = Document(str(tpath))
    if len(doc.sections) != 2:
        errs.append(f"sections：{len(doc.sections)}；expected 2；恢复主模板 sectPr 结构")

    body_text = _all_text(doc.element.body)

    # Cover placeholders
    for ph in ("{{cover.theme_short}}", "{{cover.region}}", "{{cover.period}}",
               "{{cover.service_provider}}", "{{cover.product}}"):
        if ph not in body_text:
            errs.append(f"cover placeholder {ph}：missing；expected present；重新构建模板")

    # Anchors
    anchors = manifest.get("anchors", {})
    if not anchors:
        errs.append("anchors：empty；expected manifest.anchors not empty；重建 manifest")
    for name, literal in anchors.items():
        if literal not in body_text:
            errs.append(f"anchor.{name}：missing literal {literal}；expected present；重新构建模板")

    # Prototype markers
    for proto_name, marker in (manifest.get("prototype_markers") or {}).items():
        if marker not in body_text:
            errs.append(f"prototype.{proto_name}：missing marker {marker}；expected present；重新构建模板")
        end_marker = f"<!--/PROTO:{proto_name}-->"
        if end_marker not in body_text:
            errs.append(f"prototype.{proto_name}：missing end marker {end_marker}；expected present；重新构建模板")

    if "<!--PROTOTYPES:BEGIN-->" not in body_text:
        errs.append("prototype envelope：missing BEGIN；expected present；重新构建模板")
    if "<!--PROTOTYPES:END-->" not in body_text:
        errs.append("prototype envelope：missing END；expected present；重新构建模板")

    return {
        "passed": not errs,
        "error_count": len(errs),
        "errors": errs,
        "template_sha256": actual_sha,
    }
