#!/usr/bin/env python3
"""Offline E2E verification: content-service /generate -> template-service /render.

Uses the master fixture (no AI call) to verify that a v2 JSON draft produces a
valid envelope and that the envelope renders into a DOCX whose top-level
sections match the four-chapter presentation contract.
"""
from __future__ import annotations

import base64
import json
import sys
import tempfile
import zipfile
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "packages" / "jskc-runtime" / "src"))
sys.path.insert(0, str(ROOT / "apps" / "content-service"))

from jskc_runtime.questionnaire import parse_sheet  # noqa: E402

CONTENT_URL = "http://127.0.0.1:18760"
TEMPLATE_URL = "http://127.0.0.1:18761"
FIXTURES = ROOT / "packages" / "jskc-runtime" / "tests" / "fixtures"


def load_master_input() -> dict:
    full = json.loads((FIXTURES / "master-content.json").read_text(encoding="utf-8"))
    return {
        "meta": full["meta"],
        "overview": full["overview"],
        "background": full["background"],
        "objectives": full["objectives"],
        "question_analysis": full["question_analysis"],
        "summary": full["summary"],
    }


def load_master_questionnaire() -> dict:
    parsed = parse_sheet(FIXTURES / "master-questionnaire.xlsx")
    out = {"question_count": parsed["question_count"], "questions": []}
    for q in parsed["questions"]:
        out["questions"].append({
            "number": q["number"],
            "question": q["text"],
            "total": q["total"],
            "options": [
                {"label": o["label"], "text": o["text"], "count": o["count"], "pct": o["pct"]}
                for o in q["options"]
            ],
        })
    return out


def main() -> int:
    draft = load_master_input()
    meta = draft["meta"]
    questionnaire = load_master_questionnaire()

    # 1. /generate
    generate_payload = {
        "questionnaire": questionnaire,
        "profile_id": "jiangsu-kangcai-patient-questionnaire",
        "profile_version": "2.0.0",
        "draft": {"format": "json", "content": draft},
        "theme": meta["theme"],
        "product": meta["product"],
        "region": meta["region"],
        "survey_period": meta["survey_period"],
        "sample_size": meta["valid_count"],
        "service_unit": meta["service_provider"],
    }
    gen_resp = requests.post(f"{CONTENT_URL}/generate", json=generate_payload, timeout=30)
    assert gen_resp.status_code == 200, f"/generate failed: {gen_resp.text}"
    envelope = gen_resp.json()["data"]
    assert envelope["contract_version"] == "report-content-envelope-v1"
    assert envelope["content_schema"] == "jiangsu-kangcai-content-v2"
    assert envelope.get("presentation_contract", {}).get("top_level_sections") == [
        "报告概述", "调研基本信息", "样本统计与关键分析", "总结"
    ]
    print("[OK] /generate produced v2 envelope")

    # 2. /render
    render_payload = {
        "content_v1": envelope,
        "template_type": "用药体验与疗效反馈",
        "renderer_id": "kangcai-docx-v2",
    }
    render_resp = requests.post(f"{TEMPLATE_URL}/render", json=render_payload, timeout=60)
    assert render_resp.status_code == 200, f"/render failed: {render_resp.text}"
    render_data = render_resp.json()["data"]
    docx_b64 = render_data["docx_base64"]
    assert docx_b64, "missing docx_base64"
    print("[OK] /render produced DOCX")

    # 3. Validate DOCX top-level sections
    with tempfile.TemporaryDirectory() as td:
        docx_path = Path(td) / "report.docx"
        docx_path.write_bytes(base64.b64decode(docx_b64))
        with zipfile.ZipFile(docx_path) as zf:
            xml = zf.read("word/document.xml").decode("utf-8")

    expected = ["报告概述", "调研基本信息", "样本统计与关键分析", "总结"]
    actual = [t for t in expected if t in xml]
    assert actual == expected, f"DOCX missing chapters: {set(expected) - set(actual)}"
    for forbidden in ["项目背景", "调研目标", "问卷结果分析", "调研结果"]:
        assert forbidden not in xml, f"DOCX contains forbidden chapter: {forbidden}"
    print("[OK] DOCX contains the four expected chapters and no forbidden chapters")

    print("\nOffline E2E verification passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
