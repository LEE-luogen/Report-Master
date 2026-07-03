"""Tests for the Fix-JLK v2 renderer and template wiring.

Five layers are exercised:

1. **Manifest** — the v2 manifest at
   ``apps/template-service/templates/efficacy-v2/manifest.json`` must
   exist and declare the v2 contract (profile_id /
   profile_version_range / content_schema / renderer_id / runtime
   package / template SHA-256 / synced_from).

2. **Template asset** — the v2 template DOCX must exist alongside
   the manifest. v2 may reuse the v1 docx as a starting point
   (the disclaimer is payload-driven, not docx-driven), but the
   v2 directory must own its own copy so v1 / v2 evolution is
   independent.

3. **Renderer registration** — the v2 renderer must be registered
   under ``fix-jlk-efficacy-docx-v2``. v1 (``fix-jlk-efficacy-docx-v1``)
   must remain registered for history.

4. **Adapter contract** — the v2 adapter must:
   * accept a v2 envelope (Runtime identity)
   * reject a v1 envelope (additionalProperties:false mismatch)
   * reject an unknown schema
   * reject an unknown renderer_id
   * strip v1 ``disclaimer.items`` from the legacy payload so the
     v1 template renderer never sees the deleted field

5. **Final DOCX validation** — after rendering, every visible text
   node in the output must be free of internal-ref leaks. The
   Runtime's ``scan_visible_docx_nodes`` enforces this and removes
   the output on failure.
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


# Reuse the v2 envelope helper from the content-service test fixtures.
# We import the helper indirectly through the runtime to keep this test
# file dependency-free at the contract layer.
def _build_v2_envelope_via_runtime() -> dict:
    from fix_jlk_runtime import (
        CONTENT_SCHEMA,
        PROFILE_ID,
        PROFILE_VERSION,
        RENDERER_ID,
        RUNTIME_VERSION,
    )
    from fix_jlk_runtime.api import build_envelope

    return build_envelope(
        meta={
            "report_title": "测试报告",
            "product": "测试产品",
            "region": "测试地区",
            "survey_period": "2026-01-01",
            "survey_period_display": "2026年01月",
            "sample_size": 100,
        },
        sections={
            "preface": {"content": [
                "本段前言介绍调研背景与目的。",
                "本段前言进一步阐述产品在目标区域的应用价值。",
            ]},
            "project_background": {"content": [
                "本段背景描述宏观市场与区域特征。",
                "本段背景说明现有数据缺口。",
            ]},
            "result_analysis": {
                "intro": "本次结果分析针对全部有效样本展开。",
                "overview_charts": [
                    {
                        "chart_ref": "chart_overview_pie",
                        "title": "维度占比饼状图",
                        "chart_type": "pie",
                        "categories": ["维度1", "维度2"],
                        "values": [50.0, 50.0],
                    },
                    {
                        "chart_ref": "chart_overview_bar",
                        "title": "维度横向柱形图",
                        "chart_type": "bar",
                        "categories": ["维度1", "维度2"],
                        "values": [5, 5],
                    },
                ],
                "dimensions": [
                    {
                        "section_number": "4.1",
                        "title": "维度1",
                        "intro": "维度引言。",
                        "items": [
                            {
                                "question_ref": "q01",
                                "subtitle": "小标题",
                                "question": "题目",
                                "table": {
                                    "columns": ["选项", "人数", "占比"],
                                    "rows": [
                                        ["A", 10, "10.00%"],
                                        ["B", 20, "20.00%"],
                                        ["C", 30, "30.00%"],
                                    ],
                                },
                                "analysis": (
                                    "本次统计显示，30.00%的患者在服用后症状改善，"
                                    "65.00%的患者在两周内症状改善程度达到预期值，"
                                    "仅有5.00%的患者表示症状改善不明显。"
                                    "这表明产品在适应证定位上需强化，"
                                    "需进一步明确核心适应证并在复诊沟通中前置预期管理。"
                                    "整体看，应在复诊沟通中前置预期管理，"
                                    "通过医患沟通群与药店药师口头交代引导患者理解产品价值。"
                                    "后续建议在产品沟通话术与复诊问询中主动提及该维度，"
                                    "在临床端应同步推进适应证沟通并形成标准传递路径，"
                                    "通过复诊清单与随访表将核心指标纳入标准化必查项，"
                                    "并将复查提醒结构化推送至基层医院电子提醒系统。"
                                ),
                            }
                        ],
                    }
                ],
            },
            "summary": {
                "key_issue_analysis": ["x" * 260, "y" * 260],
                "overall_analysis": ["段1", "段2", "段3"],
                "recommendations": ["建议1", "建议2", "建议3"],
            },
        },
        quality={"status": "passed", "errors": [], "warnings": []},
    )


# ---------------------------------------------------------------------------
# Manifest
# ---------------------------------------------------------------------------


class V2ManifestTests(unittest.TestCase):
    def test_manifest_file_exists(self):
        path = ROOT / "templates" / "efficacy-v2" / "manifest.json"
        self.assertTrue(path.exists(), f"missing v2 manifest: {path}")

    def test_manifest_declares_v2_contract(self):
        path = ROOT / "templates" / "efficacy-v2" / "manifest.json"
        manifest = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(manifest["profile_id"], "fix-jlk-patient-questionnaire")
        self.assertEqual(manifest["content_schema"], "fix-jlk-content-v2")
        self.assertEqual(manifest["renderer_id"], "fix-jlk-efficacy-docx-v2")
        self.assertIn("2.0.0", manifest.get("profile_version_range", ""))
        self.assertEqual(manifest["runtime"]["package"], "fix-jlk-runtime")
        self.assertEqual(manifest["runtime"]["min_version"], "2.0.0")

    def test_manifest_forbids_disclaimer_in_required_paths(self):
        """The v2 manifest must NOT list ``disclaimer.items`` as a
        required payload path (v1 listed it; v2 deletes the field)."""
        path = ROOT / "templates" / "efficacy-v2" / "manifest.json"
        manifest = json.loads(path.read_text(encoding="utf-8"))
        for required in manifest.get("required_payload_paths", []):
            self.assertFalse(
                required.startswith("disclaimer"),
                f"v2 manifest must not require {required!r}",
            )

    def test_manifest_template_file_present(self):
        path = ROOT / "templates" / "efficacy-v2" / "manifest.json"
        manifest = json.loads(path.read_text(encoding="utf-8"))
        # The template_file path is interpreted relative to the manifest.
        manifest_dir = path.parent
        template_rel = manifest["template_file"]
        template_abs = (manifest_dir / template_rel).resolve()
        self.assertTrue(
            template_abs.exists(),
            f"missing v2 template file: {template_abs}",
        )


# ---------------------------------------------------------------------------
# Renderer registration
# ---------------------------------------------------------------------------


class V2RendererRegistrationTests(unittest.TestCase):
    def setUp(self) -> None:
        # Force the renderer module to load.
        import scripts.fix_jlk_v2_renderer  # noqa: F401

    def test_v2_renderer_registered(self):
        from scripts.renderer_registry import get_renderer

        entry = get_renderer("fix-jlk-efficacy-docx-v2")
        self.assertEqual(entry.template_id, "efficacy-v2")
        self.assertTrue(entry.template_docx_path.exists())
        self.assertTrue(entry.manifest_path.exists())

    def test_v1_renderer_still_registered(self):
        from scripts.renderer_registry import get_renderer

        entry = get_renderer("fix-jlk-efficacy-docx-v1")
        self.assertEqual(entry.template_id, "efficacy-v1")

    def test_v1_and_v2_listed(self):
        from scripts.renderer_registry import list_renderers

        ids = {r["renderer_id"] for r in list_renderers()}
        self.assertIn("fix-jlk-efficacy-docx-v1", ids)
        self.assertIn("fix-jlk-efficacy-docx-v2", ids)

    def test_unknown_renderer_raises_keyerror(self):
        from scripts.renderer_registry import get_renderer

        with self.assertRaises(KeyError):
            get_renderer("fix-jlk-efficacy-docx-v9")


# ---------------------------------------------------------------------------
# Adapter contract
# ---------------------------------------------------------------------------


class V2AdapterContractTests(unittest.TestCase):
    def setUp(self) -> None:
        import scripts.fix_jlk_v2_renderer  # noqa: F401
        from scripts.fix_jlk_v2_renderer import fix_jlk_v2_adapter

        self.adapter = fix_jlk_v2_adapter
        self.envelope = _build_v2_envelope_via_runtime()

    def test_v2_adapter_accepts_v2_envelope(self):
        payload = self.adapter(content_v1=self.envelope)
        # Adapter now projects to legacy payload — no contract_version.
        self.assertNotIn("contract_version", payload)
        self.assertIn("preface", payload)
        self.assertIn("meta", payload)
        self.assertEqual(payload["meta"]["product"], "测试产品")

    def test_v2_adapter_rejects_v1_envelope(self):
        v1_envelope = dict(self.envelope)
        v1_envelope["contract_version"] = "fix-jlk-content-v1"
        v1_envelope["profile_version"] = "1.0.0"
        with self.assertRaises(ValueError):
            self.adapter(content_v1=v1_envelope)

    def test_v2_adapter_rejects_unknown_schema(self):
        bad = dict(self.envelope)
        bad["contract_version"] = "fix-jlk-content-v9"
        with self.assertRaises(ValueError):
            self.adapter(content_v1=bad)

    def test_v2_adapter_rejects_unknown_renderer_id(self):
        bad = dict(self.envelope)
        bad["renderer_id"] = "fix-jlk-efficacy-docx-v9"
        with self.assertRaises(ValueError):
            self.adapter(content_v1=bad)

    def test_v2_adapter_strips_v1_disclaimer_from_legacy_payload(self):
        """Even if a caller manually injects ``disclaimer`` into the v2
        envelope, the projection drops it. The legacy adapter must never
        carry disclaimer into the renderer."""
        mixed = dict(self.envelope)
        mixed["disclaimer"] = {"items": ["v1 disclaimer 段落"]}
        payload = self.adapter(content_v1=mixed)
        self.assertNotIn("disclaimer", payload)
        # Also not present under any nested key.
        self.assertNotIn("disclaimer", str(payload).lower())


# ---------------------------------------------------------------------------
# Final DOCX validation
# ---------------------------------------------------------------------------


class V2FinalValidatorTests(unittest.TestCase):
    def test_scan_visible_nodes_detects_q_refs(self):
        from fix_jlk_runtime.validation import scan_visible_nodes

        with self.assertRaises(ValueError) as ctx:
            scan_visible_nodes(["正常段落", "与q07反馈形成相互印证"])
        self.assertIn("q07", str(ctx.exception))

    def test_scan_visible_nodes_detects_section_orchestration(self):
        from fix_jlk_runtime.validation import scan_visible_nodes

        with self.assertRaises(ValueError) as ctx:
            scan_visible_nodes(["第1段对应q02治疗范围认知"])
        # Either pattern flag is acceptable.
        msg = str(ctx.exception)
        self.assertTrue("q02" in msg or "第" in msg)

    def test_scan_visible_nodes_passes_clean_text(self):
        from fix_jlk_runtime.validation import scan_visible_nodes

        # No raise.
        scan_visible_nodes([
            "本次统计显示，30.00%的患者在服用后症状改善。",
            "整体看，应在复诊沟通中前置预期管理。",
        ])


# ---------------------------------------------------------------------------
# Envelope → Legacy projection (v2 adapter bridge)
# ---------------------------------------------------------------------------


class V2AdapterLegacyProjectionTests(unittest.TestCase):
    """The v2 adapter must project a v2 envelope into the legacy payload
    format that TemplateRenderer expects. The projection is the single
    bridge between the two contract shapes; any mismatch must fail
    explicitly, not silently render a broken docx."""

    def setUp(self) -> None:
        import scripts.fix_jlk_v2_renderer  # noqa: F401

        self.envelope = _build_v2_envelope_via_runtime()

    def test_projected_payload_has_top_level_preface_list(self):
        """v2 envelope: sections.preface.content → legacy: preface (list)."""
        from scripts.fix_jlk_v2_renderer import _project_to_legacy

        legacy = _project_to_legacy(self.envelope, template_type="用药体验与疗效反馈")
        self.assertIsInstance(legacy.get("preface"), list)
        self.assertGreater(len(legacy["preface"]), 0)

    def test_projected_payload_has_top_level_project_background(self):
        from scripts.fix_jlk_v2_renderer import _project_to_legacy

        legacy = _project_to_legacy(self.envelope, template_type="用药体验与疗效反馈")
        self.assertIsInstance(legacy.get("project_background"), list)
        self.assertGreater(len(legacy["project_background"]), 0)

    def test_projected_payload_has_no_contract_version(self):
        """Legacy payload is a different shape; v2 metadata stays in
        the envelope, not in the renderer payload."""
        from scripts.fix_jlk_v2_renderer import _project_to_legacy

        legacy = _project_to_legacy(self.envelope, template_type="用药体验与疗效反馈")
        self.assertNotIn("contract_version", legacy)
        self.assertNotIn("profile_id", legacy)
        self.assertNotIn("renderer_id", legacy)

    def test_projected_payload_has_no_disclaimer(self):
        from scripts.fix_jlk_v2_renderer import _project_to_legacy

        legacy = _project_to_legacy(self.envelope, template_type="用药体验与疗效反馈")
        self.assertNotIn("disclaimer", legacy)

    def test_projected_payload_meta_has_required_fields(self):
        from scripts.fix_jlk_v2_renderer import _project_to_legacy

        legacy = _project_to_legacy(self.envelope, template_type="用药体验与疗效反馈")
        meta = legacy.get("meta", {})
        self.assertIn("product", meta)
        self.assertIn("region", meta)
        self.assertIn("survey_period_display", meta)
        self.assertIn("sample_size", meta)
        self.assertIn("template_type", meta)

    def test_projected_payload_has_result_analysis_sections(self):
        from scripts.fix_jlk_v2_renderer import _project_to_legacy

        legacy = _project_to_legacy(self.envelope, template_type="用药体验与疗效反馈")
        ra = legacy.get("result_analysis", {})
        self.assertIn("intro", ra)
        self.assertIn("overview_charts", ra)
        self.assertIn("sections", ra)
        self.assertIsInstance(ra["sections"], list)
        self.assertGreater(len(ra["sections"]), 0)

    def test_projected_payload_renders_via_template_renderer(self):
        """Minimal rendering sanity check: the projected payload must
        be accepted by TemplateRenderer (no crash on missing fields)."""
        from pathlib import Path

        from scripts.fix_jlk_v2_renderer import _project_to_legacy
        from scripts.render_from_template import TemplateRenderer

        template_path = (
            Path(__file__).resolve().parent.parent
            / "templates"
            / "efficacy-v2"
            / "template.docx"
        )
        self.assertTrue(
            template_path.exists(),
            f"v2 template missing: {template_path}",
        )
        legacy = _project_to_legacy(self.envelope, template_type="用药体验与疗效反馈")
        # Inject template_doc into meta (the adapter would normally
        # get this from the registry, not from the envelope).
        legacy.setdefault("meta", {})["template_doc"] = template_path
        renderer = TemplateRenderer(template_path, legacy)
        import tempfile

        out = Path(tempfile.mktemp(suffix=".docx"))
        try:
            renderer.render(out)
            self.assertTrue(out.exists())
            self.assertGreater(out.stat().st_size, 0)
        finally:
            out.unlink(missing_ok=True)

    def test_adapter_returns_legacy_not_envelope(self):
        """The registry-facing adapter (fix_jlk_v2_adapter) must
        return a legacy payload, not the raw v2 envelope."""
        from scripts.fix_jlk_v2_renderer import fix_jlk_v2_adapter

        payload = fix_jlk_v2_adapter(
            content_v1=self.envelope,
            template_type="用药体验与疗效反馈",
        )
        self.assertNotIn("contract_version", payload)
        self.assertNotIn("profile_version", payload)
        self.assertIn("preface", payload)
        self.assertIn("project_background", payload)


if __name__ == "__main__":
    unittest.main()
