"""Phase 9: comprehensive E2E verification suite.

Covers:
  1. Seven themes — binding + preflight + payload + render + final validate.
  2. Two real samples — chongqing adherence (n=941), zhejiang efficacy (n=1445).
  3. Fix-JLK regression — profile still registered, draft_format=markdown.
  4. Content contract layered tests — P0/P1/P2/P3.
  5. Error cases — wrong theme, swapped stem, wrong category count.
  6. Sync tool regression — contracts and template must be in sync.
"""
from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path

from jskc_runtime import (
    INTEGRITY_MANIFEST_PATH,
    TEMPLATE_PATH,
    THEME_LIBRARY_PATH,
    build_envelope,
    render_validated,
)
from jskc_runtime.api import CONTENT_SCHEMA, PROFILE_ID, PROFILE_VERSION, RENDERER_ID
from jskc_runtime.content_preflight import run_preflight
from jskc_runtime.errors import PayloadIntegrityError, ThemeNotFoundError
from jskc_runtime.payload import build as build_payload
from jskc_runtime.question_binding import bind
from jskc_runtime.questionnaire import parse_sheet
from jskc_runtime.schema_validation import validate_report_content_input
from jskc_runtime.theme_library import find_theme, load_library

FIX = Path(__file__).resolve().parent / "fixtures"
REAL = FIX / "real"


def _find_monorepo_root() -> Path | None:
    """Locate the Report Master monorepo root (contains apps/content-service).

    Returns ``None`` for an isolated standalone Skill export, where the
    monorepo-integration test classes below are skipped. This keeps a
    single test file valid in both environments.
    """
    here = Path(__file__).resolve()
    for anc in [here.parent, *here.parents]:
        if (anc / "apps" / "content-service").is_dir():
            return anc
    return None


MONOREPO_ROOT = _find_monorepo_root()
MONOREPO_AVAILABLE = MONOREPO_ROOT is not None
_REASON = "requires the Report Master monorepo (skipped in isolated Skill export)"


ALL_SEVEN_THEMES = [
    "厄贝沙坦氢氯噻嗪片产品满意度调研 （患者版）",
    "厄贝沙坦氢氯噻嗪片-品牌知名度调研-患者",
    "厄贝沙坦氢氯噻嗪片-价格敏感度调研-患者",
    "厄贝沙坦氢氯噻嗪片依从性与用药习惯的调研问卷-患者",
    "厄贝沙坦氢氯噻嗪片用药体验与疗效反馈-患者调查问卷",
    "补中益气口服液产品满意度调研-患者",
    "补中益气口服液的用药体验与疗效反馈调研问卷-患者",
]


class SevenThemeSmokeTests(unittest.TestCase):
    def setUp(self):
        self.lib = load_library()

    def test_all_seven_present(self):
        names = [t["theme"] for t in self.lib["themes"]]
        for name in ALL_SEVEN_THEMES:
            self.assertIn(name, names)

    def test_satisfaction_erbisartan_shape(self):
        t = find_theme(self.lib, ALL_SEVEN_THEMES[0])
        self.assertEqual(len(t["questions"]), 12)
        self.assertEqual(len(t["dimensions"]), 6)

    def test_brand_awareness_shape(self):
        t = find_theme(self.lib, ALL_SEVEN_THEMES[1])
        self.assertEqual(len(t["questions"]), 11)
        self.assertEqual(len(t["dimensions"]), 5)

    def test_price_sensitivity_shape(self):
        t = find_theme(self.lib, ALL_SEVEN_THEMES[2])
        self.assertEqual(len(t["questions"]), 10)
        self.assertEqual(len(t["dimensions"]), 5)

    def test_adherence_shape(self):
        t = find_theme(self.lib, ALL_SEVEN_THEMES[3])
        self.assertEqual(len(t["questions"]), 10)
        self.assertEqual(len(t["dimensions"]), 4)
        self.assertEqual(
            [q["source_question_number"] for q in t["questions"]],
            [1, 3, 5, 9, 2, 4, 6, 7, 8, 10],
        )

    def test_efficacy_erbisartan_shape(self):
        t = find_theme(self.lib, ALL_SEVEN_THEMES[4])
        self.assertEqual(len(t["questions"]), 14)
        self.assertEqual(len(t["dimensions"]), 6)

    def test_satisfaction_buzhong_shape(self):
        t = find_theme(self.lib, ALL_SEVEN_THEMES[5])
        self.assertEqual(len(t["questions"]), 13)
        self.assertEqual(len(t["dimensions"]), 6)

    def test_efficacy_buzhong_shape(self):
        t = find_theme(self.lib, ALL_SEVEN_THEMES[6])
        self.assertEqual(len(t["questions"]), 12)
        self.assertEqual(len(t["dimensions"]), 5)

    def test_satisfaction_preflight_passes(self):
        content = json.loads((FIX / "master-content.json").read_text(encoding="utf-8"))
        quest = parse_sheet(FIX / "master-questionnaire.xlsx")
        theme = find_theme(self.lib, content["meta"]["theme"])
        r = run_preflight(content, quest, theme)
        self.assertTrue(r["passed"], r["errors"])


class RealSampleE2ETests(unittest.TestCase):
    def _run_real(self, basename, theme_name, expected_tables):
        content = json.loads((REAL / f"{basename}-content.json").read_text(encoding="utf-8"))
        quest = parse_sheet(REAL / f"{basename}.xlsx")
        theme = find_theme(load_library(), theme_name)
        pre = run_preflight(content, quest, theme)
        self.assertTrue(pre["passed"], pre["errors"])
        payload = build_payload(content, quest, theme)
        env = build_envelope(questionnaire=quest, report_content=content, theme_name=theme_name)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out.docx"
            report = render_validated(envelope=env, output_path=out)
            self.assertTrue(report["passed"], report.get("errors"))
            self.assertTrue(out.exists())
            from docx import Document
            doc = Document(str(out))
            self.assertEqual(len(doc.tables), expected_tables)

    def test_adherence_chongqing_941(self):
        self._run_real(
            "adherence-chongqing",
            "厄贝沙坦氢氯噻嗪片依从性与用药习惯的调研问卷-患者",
            expected_tables=10,
        )

    def test_efficacy_zhejiang_1445(self):
        self._run_real(
            "efficacy-zhejiang",
            "厄贝沙坦氢氯噻嗪片用药体验与疗效反馈-患者调查问卷",
            expected_tables=14,
        )


class ContentContractP0Tests(unittest.TestCase):
    def setUp(self):
        self.content = json.loads((FIX / "master-content.json").read_text(encoding="utf-8"))
        self.quest = parse_sheet(FIX / "master-questionnaire.xlsx")
        self.theme = find_theme(load_library(), self.content["meta"]["theme"])

    def test_pct_out_of_range_rejected(self):
        q = copy.deepcopy(self.quest)
        q["questions"][0]["options"][0]["pct"] = "150.00%"
        r = run_preflight(self.content, q, self.theme)
        self.assertFalse(r["passed"])

    def test_single_choice_sum_not_100_rejected(self):
        q = copy.deepcopy(self.quest)
        q["questions"][0]["options"][0]["pct"] = "20.00%"
        q["questions"][0]["options"][0]["count"] = 372
        r = run_preflight(self.content, q, self.theme)
        self.assertFalse(r["passed"])

    def test_banned_medical_phrase_rejected(self):
        c = copy.deepcopy(self.content)
        c["overview"] += "本品安全性极高。"
        r = run_preflight(c, self.quest, self.theme)
        # Banned phrases are now warnings, not blocking errors
        self.assertTrue(r["passed"])
        self.assertGreater(len(r["warnings"]), 0)
        self.assertTrue(any("安全性极高" in str(w.get("actual", ""))
                            for w in r["warnings"]))


class ContentContractP1Tests(unittest.TestCase):
    def setUp(self):
        self.content = json.loads((FIX / "master-content.json").read_text(encoding="utf-8"))
        self.quest = parse_sheet(FIX / "master-questionnaire.xlsx")
        self.theme = find_theme(load_library(), self.content["meta"]["theme"])

    def test_wrong_theme_rejected(self):
        c = copy.deepcopy(self.content)
        c["meta"]["theme"] = "不存在的主题"
        r = run_preflight(c, self.quest, self.theme)
        self.assertFalse(r["passed"])

    def test_tampered_stem_rejected(self):
        q = copy.deepcopy(self.quest)
        q["questions"][0]["text"] = "完全不相关的题干文本"
        r = run_preflight(self.content, q, self.theme)
        self.assertFalse(r["passed"])

    def test_wrong_category_count_rejected(self):
        c = copy.deepcopy(self.content)
        ref = self.theme["questions"][0]["question_ref"]
        c["question_analysis"][ref]["category_labels"] = ["仅一个标签"]
        r = run_preflight(c, self.quest, self.theme)
        self.assertFalse(r["passed"])


class ContentContractP2Tests(unittest.TestCase):
    def setUp(self):
        self.content = json.loads((FIX / "master-content.json").read_text(encoding="utf-8"))
        self.quest = parse_sheet(FIX / "master-questionnaire.xlsx")
        self.theme = find_theme(load_library(), self.content["meta"]["theme"])

    def test_repeated_filler_detected(self):
        c = copy.deepcopy(self.content)
        c["overview"] = c["overview"][:120] + "本品疗效确切安全性良好。" * 4
        r = run_preflight(c, self.quest, self.theme)
        self.assertTrue(any("repeat_filler" in w.get("location", "") for w in r["warnings"]))


class ContentContractP3Tests(unittest.TestCase):
    def setUp(self):
        self.content = json.loads((FIX / "master-content.json").read_text(encoding="utf-8"))
        self.quest = parse_sheet(FIX / "master-questionnaire.xlsx")
        self.theme = find_theme(load_library(), self.content["meta"]["theme"])

    def test_overview_without_region_requires_review(self):
        c = copy.deepcopy(self.content)
        c["overview"] = "A" * 120
        r = run_preflight(c, self.quest, self.theme)
        self.assertTrue(r["passed"])
        self.assertTrue(any(w["location"] == "overview.region" for w in r["warnings"]))


class ErrorCaseGuardTests(unittest.TestCase):
    def test_wrong_theme_name_rejected(self):
        with self.assertRaises(ThemeNotFoundError):
            find_theme(load_library(), "完全不存在的主题名称")

    def test_tampered_stem_binding_rejected(self):
        quest = parse_sheet(REAL / "adherence-chongqing.xlsx")
        for q in quest["questions"]:
            if q["number"] == 5:
                q["text"] = "完全无关的题干"
                break
        theme = find_theme(load_library(), "厄贝沙坦氢氯噻嗪片依从性与用药习惯的调研问卷-患者")
        r = bind(theme, quest)
        self.assertFalse(r["passed"])

    def test_wrong_category_count_build_raises(self):
        content = json.loads((FIX / "master-content.json").read_text(encoding="utf-8"))
        quest = parse_sheet(FIX / "master-questionnaire.xlsx")
        theme = find_theme(load_library(), content["meta"]["theme"])
        first_ref = theme["questions"][0]["question_ref"]
        content["question_analysis"][first_ref]["category_labels"] = ["只有两个", "标签"]
        with self.assertRaises(PayloadIntegrityError):
            build_payload(content, quest, theme)

    def test_kangcai_markdown_draft_schema_rejected(self):
        # Schema now only guards structure; quality thresholds are advisory.
        # Structural violations still block.
        bad_input = {
            "meta": {"theme": "x", "product": "x", "brand": "x", "region": "x",
                      "survey_period": "x", "valid_count": 100, "service_provider": "x"},
            "overview": "",  # empty string → minLength: 1 fails
            "background": [],
            "objectives": [],
            "question_analysis": {},
            "summary": {
                "overall": "x",
                "strengths": [],
                "gaps": [],
                "recommendations": [],
                "outlook": [],
            },
        }
        errs = validate_report_content_input(bad_input)
        self.assertTrue(len(errs) > 0)


class KangcaiPreviewStructureTests(unittest.TestCase):
    def setUp(self):
        self.content = json.loads((FIX / "master-content.json").read_text(encoding="utf-8"))
        self.quest = parse_sheet(FIX / "master-questionnaire.xlsx")

    def test_envelope_has_four_chapter_content(self):
        env = build_envelope(
            questionnaire=self.quest,
            report_content=self.content,
            theme_name=self.content["meta"]["theme"],
        )
        c = env["content"]
        self.assertIn("overview", c)
        self.assertIn("survey_info", c)
        self.assertIn("background", c)
        self.assertIn("objectives", c)
        self.assertIn("dimensions", c)
        self.assertIn("summary", c)
        s = c["summary"]
        for key in ("overall", "strengths", "gaps", "recommendations", "outlook"):
            self.assertIn(key, s)

    def test_rendered_docx_has_no_forbidden_sections(self):
        env = build_envelope(
            questionnaire=self.quest,
            report_content=self.content,
            theme_name=self.content["meta"]["theme"],
        )
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out.docx"
            render_validated(envelope=env, output_path=out)
            from docx import Document
            doc = Document(str(out))
            all_text = " ".join(p.text for p in doc.paragraphs)
            for forbidden in ("目录", "重点问题分析", "附件", "结算表", "免责申明"):
                self.assertNotIn(forbidden, all_text)


@unittest.skipUnless(MONOREPO_AVAILABLE, _REASON)
class FixJlkRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import sys
        cs_src = str(MONOREPO_ROOT / "apps" / "content-service")
        if cs_src not in sys.path:
            sys.path.insert(0, cs_src)
        # Import producer modules to trigger register_profile() side-effects
        import profiles.fix_jlk.producer  # noqa: F401
        import profiles.kangcai.producer_v2  # noqa: F401

    def test_fix_jlk_profile_still_registered_as_markdown(self):
        from scripts.profile_registry import get_profile
        entry = get_profile("fix-jlk-patient-questionnaire")
        self.assertEqual(entry.draft_format, "markdown")

    def test_kangcai_v2_is_default(self):
        from scripts.profile_registry import get_profile
        entry = get_profile("jiangsu-kangcai-patient-questionnaire")
        self.assertEqual(entry.content_schema, "jiangsu-kangcai-content-v2")


@unittest.skipUnless(MONOREPO_AVAILABLE, _REASON)
class CrossLayerIdentifierConsistencyTests(unittest.TestCase):
    """Phase-11 remediation: prove the four registration layers (package
    API, content-service registry, web report-contracts, template-service
    manifest) all agree on the kangcai v2 contract identifiers and that the
    web registry default version points at v2."""

    @classmethod
    def setUpClass(cls):
        import sys
        cs_src = str(MONOREPO_ROOT / "apps" / "content-service")
        if cs_src not in sys.path:
            sys.path.insert(0, cs_src)
        import profiles.kangcai.producer_v2  # noqa: F401

    def _worktree(self) -> Path:
        return MONOREPO_ROOT

    def test_content_service_registry_matches_api(self):
        from scripts.profile_registry import get_profile_versioned
        entry = get_profile_versioned(PROFILE_ID, PROFILE_VERSION)
        self.assertEqual(entry.profile_id, PROFILE_ID)
        self.assertEqual(entry.profile_version, PROFILE_VERSION)
        self.assertEqual(entry.content_schema, CONTENT_SCHEMA)
        self.assertEqual(entry.draft_format, "json")

    def test_web_registry_default_and_profile_match_api(self):
        root = self._worktree()
        registry = json.loads(
            (root / "apps" / "web" / "report-contracts" / "registry" / "profiles.json").read_text(encoding="utf-8")
        )
        kc = registry["profiles"][PROFILE_ID]
        self.assertEqual(kc["default_version"], PROFILE_VERSION)
        profile_v2 = json.loads(
            (root / "apps" / "web" / "report-contracts" / "profiles"
             / PROFILE_ID / "v2" / "profile.json").read_text(encoding="utf-8")
        )
        self.assertEqual(profile_v2["profile_id"], PROFILE_ID)
        self.assertEqual(profile_v2["profile_version"], PROFILE_VERSION)
        self.assertEqual(profile_v2["content_schema"], CONTENT_SCHEMA)
        self.assertEqual(profile_v2["renderer_id"], RENDERER_ID)

    def test_template_service_manifest_matches_api(self):
        root = self._worktree()
        manifest = json.loads(
            (root / "apps" / "template-service" / "templates" / "kangcai-v2"
             / "manifest.json").read_text(encoding="utf-8")
        )
        self.assertEqual(manifest["profile_id"], PROFILE_ID)
        self.assertEqual(manifest["renderer_id"], RENDERER_ID)
        self.assertEqual(manifest["content_schema"], CONTENT_SCHEMA)


@unittest.skipUnless(MONOREPO_AVAILABLE, _REASON)
class SyncToolRegressionTests(unittest.TestCase):
    def test_contract_sync_passes(self):
        import subprocess, sys as _sys
        from jskc_runtime import PACKAGE_ROOT
        tool = PACKAGE_ROOT.parents[1] / "tools" / "sync_jskc_contracts.py"
        r = subprocess.run(
            [_sys.executable, str(tool), "--check"],
            cwd=str(MONOREPO_ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_template_sync_passes(self):
        import subprocess, sys as _sys
        from jskc_runtime import PACKAGE_ROOT
        tool = PACKAGE_ROOT.parents[1] / "tools" / "sync_jskc_template.py"
        r = subprocess.run(
            [_sys.executable, str(tool), "--check"],
            cwd=str(MONOREPO_ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
