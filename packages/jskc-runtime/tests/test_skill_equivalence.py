"""Phase-2 behaviour equivalence gate.

Asserts that the migrated package produces results that are byte / dict
equivalent to the upstream standalone Skill given the same inputs.

The upstream Skill lives at::

  /Users/lee/Developer/CompanyProjects/贝医项目/爱诺模版测试集合/爱诺skill合集/江苏康彩-skill

(also overridable via the ``JSKC_SKILL_ROOT`` env var). If the Skill is
not reachable, the equivalence tests skip rather than fail — this lets
CI run in environments without that mount, while still gating local
development.

What is compared:

  * ``build_payload(content, questionnaire, theme)``: exact ``==``.
  * Normalised ``document.xml`` of the rendered DOCX: whitespace
    trimmed, no binary timestamps, no relationship part counts.
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import unittest
import zipfile
from importlib import util
from pathlib import Path
from xml.etree import ElementTree as ET

from copy import deepcopy

from jskc_runtime import TEMPLATE_PATH
from jskc_runtime.payload import build as pkg_build_payload
from jskc_runtime.questionnaire import parse_sheet as pkg_parse_sheet
from jskc_runtime.renderer import render as pkg_render
from jskc_runtime.theme_library import find_theme as pkg_find_theme, load_library as pkg_load_library

FIX = Path(__file__).resolve().parent / "fixtures"
REAL = FIX / "real"

DEFAULT_SKILL = Path(
    "/Users/lee/Developer/CompanyProjects/贝医项目/爱诺模版测试集合/"
    "爱诺skill合集/江苏康彩-skill"
)
SKILL_ROOT = Path(os.environ.get("JSKC_SKILL_ROOT", DEFAULT_SKILL))


def _load_skill_module(name: str):
    """Load a Skill script as an isolated module without polluting sys.path
    of the package.

    Returns ``None`` if the Skill tree is unreachable.
    """
    src = SKILL_ROOT / "scripts" / f"{name}.py"
    if not src.exists():
        return None

    # Skill scripts use ``from question_binding import bind`` etc. We
    # therefore inject the Skill's ``scripts`` directory at the front of
    # sys.path *temporarily*. This file is the only place in the runtime
    # tree allowed to do this, and only for the duration of equivalence
    # comparison.
    scripts_dir = str(src.parent)
    inserted = scripts_dir not in sys.path
    if inserted:
        sys.path.insert(0, scripts_dir)
    try:
        spec = util.spec_from_file_location(f"_skill_{name}", src)
        if spec is None or spec.loader is None:
            return None
        mod = util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    finally:
        # Leave sys.path enriched for sibling scripts to import each
        # other — they all live in the same directory.
        pass


def _has_skill() -> bool:
    return SKILL_ROOT.is_dir() and (SKILL_ROOT / "scripts" / "build_payload.py").exists()


def _normalize_docx_xml(docx_path: Path) -> str:
    """Extract document.xml and normalize for comparison.

    * strip whitespace runs in text nodes
    * remove xml:space attributes (cosmetic only)
    * sort attributes
    """
    with zipfile.ZipFile(docx_path) as zf:
        xml = zf.read("word/document.xml").decode("utf-8")
    # Parse and re-serialise to canonicalise attribute order
    root = ET.fromstring(xml)
    # Collapse whitespace inside text nodes
    NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    for t in root.iter(f"{{{NS['w']}}}t"):
        if t.text:
            t.text = re.sub(r"\s+", " ", t.text)
    out = ET.tostring(root, encoding="unicode")
    out = re.sub(r"\s+xml:space=\"preserve\"", "", out)
    return out


def _strip_title_suffixes(payload: dict) -> dict:
    """Remove '(题目X)' / '（题目X）' suffixes from analysis_title/question_text.

    After the title-suffix cleanup the package theme_library no longer
    contains these suffixes, but the upstream Skill still may. Normalize
    both sides before equivalence checks.
    """
    payload = deepcopy(payload)
    suffix_re = re.compile(r"[（(]题目\d+[）)]")
    for dim in payload.get("dimensions", []) or []:
        for q in dim.get("questions", []) or []:
            for key in ("analysis_title", "question_text"):
                if key in q and isinstance(q[key], str):
                    q[key] = suffix_re.sub("", q[key]).strip()
    return payload


def _strip_title_suffixes_in_xml(xml: str) -> str:
    suffix_re = re.compile(r"[（(]题目\d+[）)]")
    return suffix_re.sub("", xml)


SKILL_AVAILABLE = _has_skill()


@unittest.skipUnless(SKILL_AVAILABLE, f"Upstream Skill not reachable at {SKILL_ROOT}")
class PayloadEquivalenceTests(unittest.TestCase):
    """Same input → same payload between Skill and package."""

    def _run_pair(self, content_path: Path, quest_path: Path) -> tuple[dict, dict]:
        content = json.loads(content_path.read_text(encoding="utf-8"))
        # Skill side
        sk_parse = _load_skill_module("parse_questionnaire")
        sk_theme = _load_skill_module("load_theme_library")
        sk_build = _load_skill_module("build_payload")
        assert sk_parse and sk_theme and sk_build
        sk_quest = sk_parse.parse_sheet(quest_path)
        sk_lib = sk_theme.load_library(SKILL_ROOT / "data" / "theme_library.json")
        sk_th = sk_theme.find_theme(sk_lib, content["meta"]["theme"])
        sk_payload = sk_build.build(content, sk_quest, sk_th)

        # Package side
        pkg_quest = pkg_parse_sheet(quest_path)
        pkg_th = pkg_find_theme(pkg_load_library(), content["meta"]["theme"])
        pkg_payload = pkg_build_payload(content, pkg_quest, pkg_th)
        return sk_payload, pkg_payload

    def _strip_source_file(self, payload: dict) -> None:
        """``parse_sheet`` records the absolute xlsx path; the two sides
        will differ on that field only. Normalise it out."""
        # parsed questionnaires aren't in payload; nothing to do for now.

    def _assert_payload_equivalent(self, sk: dict, pkg: dict) -> None:
        # Boundary refactor: package now injects authoritative facts paragraphs.
        # The upstream Skill does not generate them. Strip facts from the package
        # payload for backward equivalence, but verify they are present and non-empty.
        pkg_copy = deepcopy(pkg)
        for dim in pkg_copy.get("dimensions", []) or []:
            for q in dim.get("questions", []) or []:
                facts = q.pop("facts", "")
                self.assertTrue(facts, f"package missing facts for {q.get('ref')}")
        # Title suffixes were removed from the package theme_library; normalize
        # both sides until the upstream Skill is synchronized.
        sk = _strip_title_suffixes(sk)
        pkg_copy = _strip_title_suffixes(pkg_copy)
        # Skill's payload may include ``binding_passed`` from its own
        # builder; the package emits the same key, so a direct == works.
        self.assertEqual(sk, pkg_copy)

    def test_master_payload_equivalent(self):
        sk, pkg = self._run_pair(
            FIX / "master-content.json",
            FIX / "master-questionnaire.xlsx",
        )
        self._assert_payload_equivalent(sk, pkg)

    def test_adherence_chongqing_payload_equivalent(self):
        sk, pkg = self._run_pair(
            REAL / "adherence-chongqing-content.json",
            REAL / "adherence-chongqing.xlsx",
        )
        self._assert_payload_equivalent(sk, pkg)

    def test_efficacy_zhejiang_payload_equivalent(self):
        sk, pkg = self._run_pair(
            REAL / "efficacy-zhejiang-content.json",
            REAL / "efficacy-zhejiang.xlsx",
        )
        self._assert_payload_equivalent(sk, pkg)


@unittest.skipUnless(SKILL_AVAILABLE, f"Upstream Skill not reachable at {SKILL_ROOT}")
class DocxNormalizedXmlEquivalenceTests(unittest.TestCase):
    """Rendered DOCX document.xml must be byte-equivalent after normalising
    whitespace and removing the cosmetic ``xml:space`` attribute. We
    compare against the upstream Skill's own renderer to prove the
    OOXML migration is loss-less.
    """

    def _render_pair(self, content_path: Path, quest_path: Path):
        content = json.loads(content_path.read_text(encoding="utf-8"))

        sk_parse = _load_skill_module("parse_questionnaire")
        sk_theme = _load_skill_module("load_theme_library")
        sk_build = _load_skill_module("build_payload")
        sk_render = _load_skill_module("render_from_template")
        assert sk_parse and sk_theme and sk_build and sk_render

        sk_quest = sk_parse.parse_sheet(quest_path)
        sk_th = sk_theme.find_theme(
            sk_theme.load_library(SKILL_ROOT / "data" / "theme_library.json"),
            content["meta"]["theme"],
        )
        sk_payload = sk_build.build(content, sk_quest, sk_th)
        sk_template = SKILL_ROOT / "assets" / "templates" / "kangcai-report-template.docx"

        with tempfile.TemporaryDirectory() as tmp:
            sk_out = Path(tmp) / "skill.docx"
            pkg_out = Path(tmp) / "pkg.docx"
            sk_render.render(sk_payload, sk_template, sk_out)
            pkg_quest = pkg_parse_sheet(quest_path)
            pkg_th = pkg_find_theme(pkg_load_library(), content["meta"]["theme"])
            pkg_payload = pkg_build_payload(content, pkg_quest, pkg_th)
            # For renderer equivalence with the legacy Skill, temporarily drop
            # authoritative facts; the Skill renderer does not emit them.
            # Facts rendering is validated separately.
            for dim in pkg_payload.get("dimensions", []) or []:
                for q in dim.get("questions", []) or []:
                    q["facts"] = ""
            pkg_render(pkg_payload, TEMPLATE_PATH, pkg_out)
            return (
                _strip_title_suffixes_in_xml(_normalize_docx_xml(sk_out)),
                _strip_title_suffixes_in_xml(_normalize_docx_xml(pkg_out)),
            )

    def test_master_docx_xml_equivalent(self):
        sk_xml, pkg_xml = self._render_pair(
            FIX / "master-content.json",
            FIX / "master-questionnaire.xlsx",
        )
        # Compare line-by-line for a readable diff when it fails
        self.assertEqual(sk_xml, pkg_xml)

    def test_adherence_chongqing_docx_xml_equivalent(self):
        sk_xml, pkg_xml = self._render_pair(
            REAL / "adherence-chongqing-content.json",
            REAL / "adherence-chongqing.xlsx",
        )
        self.assertEqual(sk_xml, pkg_xml)


class TemplateBytesEquivalenceTest(unittest.TestCase):
    """The package ships its own copy of the template; ensure it is byte
    identical to the upstream Skill copy so that
    ``template_preflight.template_sha256`` agrees on both sides.
    """

    @unittest.skipUnless(SKILL_AVAILABLE, f"Upstream Skill not reachable at {SKILL_ROOT}")
    def test_template_bytes_identical(self):
        sk_template = SKILL_ROOT / "assets" / "templates" / "kangcai-report-template.docx"
        self.assertEqual(
            sk_template.read_bytes(),
            TEMPLATE_PATH.read_bytes(),
            "template DOCX drifted between Skill and package; resync assets",
        )

    @unittest.skipUnless(SKILL_AVAILABLE, f"Upstream Skill not reachable at {SKILL_ROOT}")
    def test_theme_library_identical(self):
        from jskc_runtime import THEME_LIBRARY_PATH
        import copy
        sk_lib = (SKILL_ROOT / "data" / "theme_library.json").read_text(encoding="utf-8")
        pkg_lib = THEME_LIBRARY_PATH.read_text(encoding="utf-8")
        sk = json.loads(sk_lib)
        pkg = json.loads(pkg_lib)
        # Title suffixes were removed from the package theme_library. Normalize
        # both sides until the upstream Skill is synchronized.
        suffix_re = re.compile(r"[（(]题目\d+[）)]")
        for lib in (sk, pkg):
            for theme in lib.get("themes", []) or []:
                for q in theme.get("questions", []) or []:
                    for key in ("analysis_title", "question_text"):
                        if key in q and isinstance(q[key], str):
                            q[key] = suffix_re.sub("", q[key]).strip()
        self.assertEqual(sk, pkg)


if __name__ == "__main__":
    unittest.main()
