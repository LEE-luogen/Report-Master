"""B6 fixture gate — pipeline behaviour verification on synthetic + real inputs.

This is **B6 fixture gate**, NOT B7. Passing this gate proves the B6 control
flow behaves predictably on:
  - Track A: a real failure-task report markdown (via direct function call
             because /generate requires a questionnaire).
  - Track B: a synthetic 4-option questionnaire (心达康胶囊, adherence_questionnaire)
            paired with markdown injected with violation patterns observed
            in the real failure sample.

CRITICAL — by user directive 2026-06-28:
  We do NOT reverse-engineer a questionnaire from the report's printed
  percentages.  Doing so would freeze any factual errors already in the report
  into the test oracle.  Instead we use:
    Track A: real markdown + no questionnaire → tests degradation behaviour
    Track B: synthetic questionnaire (clearly marked) + injected violations
             → tests control-flow routing only

  Passing this gate does **not** mean the real failure task is fixed.  By the
  agreed roadmap, the real task is only required to truly pass at B7, which
  requires B5 (P2 LLM rewrite) + B6.6 (5.x upstream regeneration path) first.

Six gate criteria (user-locked 2026-06-28):
  1. Pipeline result is deterministic and reproducible.
  2. P1 repairs the paragraphs it claims to handle.
  3. P3 returns precise FALLBACK_* codes for data-insufficient paragraphs.
  4. P3 failures never produce partial publish.
  5. Non-target 5.x content stays unchanged and retains its original errors.
  6. Overall failure return matches expectation.
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app import app
from scripts.build_payload import (
    parse_markdown_content,
    preflight_report_content,
    PreflightError,
)
from tests.test_jlk_pipeline import (
    adherence_questionnaire,
    minimal_markdown,
)
from tests.test_service_api import (
    _replace_first_subtopic_paragraph,
)


FIXTURE_DIR = Path(__file__).parent / "fixtures" / "b6_gate"
REAL_FAILURE_MD = FIXTURE_DIR / "real_failure_report_content.md"


def _cc(text: str) -> int:
    """Count cleaned chars (mirror count_cleaned_chars)."""
    return len(re.sub(r"\s+", "", text))


# ─── Test fixtures: pre-computed paragraph variants ──────────────────────────

# 240-char paragraph (deficit=10, well within P1 ≤30 range).
PARA_DEFICIT_5_BASE = (
    "本题反馈显示，受访者关于药品认知的反馈分布整体趋于稳定，多数患者具备一定的基础掌握，"
    "少数群体仍需要进一步的认知支持。反馈结果与日常用药信息触达密度高度相关，"
    "区域内不同年龄段人群在认知层级上呈现可观察的差异化分布，反馈结构清晰，"
    "可继续作为下一阶段教育策略设计的量化支撑。整体上看，本题数据已经形成可追溯的反馈结构，"
    "后续可在此基础上持续细化分析维度，并通过分群体差异化沟通提升整体认知水平。"
    "区域内整体反馈呈现出一定层级化的特征，整体反馈结构稳定。"
    "区域内整体反馈呈现出一定层级化的特征。"
)

# Paragraph >=250 chars containing '建议' to trigger FORBIDDEN_SUGGESTION_LANGUAGE
# (P3 path: must rewrite, not pad).
PARA_FS_BASE = (
    "本题数据反馈情况较为均衡，受访者认知层级分布存在差异，多数患者掌握基本知识，"
    "少部分需要更详细的科普支撑。整体看反馈结构清晰，建议后续加强宣教覆盖以巩固"
    "认知基础。整体反馈表明区域内的科普资源仍有继续投放空间，可在保持当前触达节奏"
    "的同时进一步扩展面向特定群体的精准化内容供给，使整体认知水平更上一层。"
    "本题反馈进一步显示，区域内不同人群的反馈分布存在显著差异化特征，反馈结构"
    "已经形成可观察的差异化分布。整体上看，已经形成可追溯的反馈结构，可继续作为"
    "下一阶段教育策略设计的量化支撑参考。区域内整体反馈呈现出一定层级化的特征。"
)


class B6GateTrackARealMdNoQuestionnaireTest(unittest.TestCase):
    """Track A — Real MD + no questionnaire (direct function call).

    Without a questionnaire, /generate would 422 at request validation.  We call
    `preflight_report_content` directly to verify graceful degradation: 4.x
    paragraph checks (which need questionnaire-to-subtopic binding) are skipped,
    but 5.x and metadata errors still surface deterministically.
    """

    @classmethod
    def setUpClass(cls) -> None:
        cls.meta, cls.content = parse_markdown_content(REAL_FAILURE_MD)

    def _run_preflight(self) -> tuple[bool, list[dict]]:
        """Returns (passed, errors_structured)."""
        try:
            preflight_report_content(self.meta, self.content, questionnaire=None)
            return True, []
        except PreflightError as exc:
            return False, exc.result.get("errors_structured", [])

    def test_a1_real_md_preflight_fails_without_questionnaire(self) -> None:
        """Gate criterion 6: overall failure expected even without questionnaire."""
        passed, errs = self._run_preflight()
        self.assertFalse(passed, msg="real failure MD must NOT pass preflight even without questionnaire")
        self.assertGreater(len(errs), 0, msg="must report at least one structured error")

    def test_a2_real_md_preflight_is_deterministic(self) -> None:
        """Gate criterion 1: two identical calls produce identical error code sets."""
        _, errs1 = self._run_preflight()
        _, errs2 = self._run_preflight()
        codes1 = sorted(str(it.get("code") or "") for it in errs1)
        codes2 = sorted(str(it.get("code") or "") for it in errs2)
        self.assertEqual(codes1, codes2, msg="preflight output must be deterministic")

    def test_a3_real_md_preserves_5x_errors_without_questionnaire(self) -> None:
        """Gate criterion 5: 5.x and meta errors surface regardless of questionnaire.

        Expected codes (from real failure sample):
          KEY_ISSUE_QUALITY (5.1 too long)
          RECOMMENDATION_NO_CARRIER (5.3 too long)
          KEY_ISSUE_REF_NOT_ASSIGNED (q08/q09 unmatched)
        """
        _, errs = self._run_preflight()
        codes = {it.get("code") for it in errs}
        expected_5x_codes = {
            "KEY_ISSUE_QUALITY",
            "RECOMMENDATION_NO_CARRIER",
            "KEY_ISSUE_REF_NOT_ASSIGNED",
        }
        intersection = codes & expected_5x_codes
        self.assertTrue(
            intersection,
            msg=f"expected at least one of {expected_5x_codes}, got codes={codes}",
        )


class B6GateTrackBSyntheticControlFlowTest(unittest.TestCase):
    """Track B — synthetic 4-option questionnaire + injected violation patterns.

    The questionnaire (adherence_questionnaire) is **SYNTHETIC** (心达康胶囊).
    These tests verify B6 control-flow routing only; they do NOT claim to have
    fixed the real failure task.
    """

    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

        # Sanity-check our test paragraph lengths once at setup.
        n_deficit_5 = _cc(PARA_DEFICIT_5_BASE)
        if not (240 <= n_deficit_5 <= 248):
            raise AssertionError(
                f"PARA_DEFICIT_5_BASE must be 240-248 chars (deficit 2-10), got {n_deficit_5}"
            )
        n_fs = _cc(PARA_FS_BASE)
        if not (250 <= n_fs <= 400):
            raise AssertionError(
                f"PARA_FS_BASE must be 250-400 chars (in hard band) so the only error is "
                f"FORBIDDEN_SUGGESTION_LANGUAGE; got {n_fs}"
            )
        if "建议" not in PARA_FS_BASE:
            raise AssertionError("PARA_FS_BASE must contain '建议' to trigger FORBIDDEN_SUGGESTION_LANGUAGE")

    def _post(self, md: str) -> tuple[int, dict]:
        resp = self.client.post(
            "/generate",
            json={
                "questionnaire": adherence_questionnaire(),
                "report_content_md": md,
            },
        )
        return resp.status_code, resp.json()

    # ── B1: P1 修复已移除，content quality 返回 200 + warnings ────────────────

    def test_b1_p1_pads_paragraph_with_small_deficit(self) -> None:
        """Gate criterion 2 (updated): P1 已从主流程移除；小缺口段落现在返回
        200 + quality.warnings 中含 TOO_SHORT，不再执行 pad_data_driven。
        """
        md = _replace_first_subtopic_paragraph(minimal_markdown(), PARA_DEFICIT_5_BASE)
        status, body = self._post(md)

        # 新方案：content quality 问题返回 200 + warnings
        self.assertEqual(status, 200, msg=f"expected 200 with warnings, got {status}")

        # quality.warnings 中应包含 TOO_SHORT（小缺口段落不满足 250-400 要求）
        quality = body.get("quality", {})
        warnings = quality.get("warnings", [])
        short_warnings = [w for w in warnings if isinstance(w, dict) and w.get("code") == "TOO_SHORT"]
        self.assertTrue(
            short_warnings,
            msg=f"小缺口段落应触发 TOO_SHORT 警告; actual warnings codes="
                f"{[w.get('code') for w in warnings]}",
        )

    # ── B2: P3 已移除，FORBIDDEN_SUGGESTION_LANGUAGE 现在作为 warning 返回 ────

    def test_b2_p3_emits_insufficient_data_on_4opt_rewrite(self) -> None:
        """Gate criterion 3 (updated): P3 已从主流程移除；含 FORBIDDEN_SUGGESTION_LANGUAGE
        的段落现在返回 200 + quality.warnings，不再返回 400 + FALLBACK_INSUFFICIENT_DATA。
        """
        md = _replace_first_subtopic_paragraph(minimal_markdown(), PARA_FS_BASE)
        status, body = self._post(md)

        # 新方案：content quality 问题返回 200
        self.assertEqual(status, 200, msg=f"expected 200 with warnings, got {status}")

        # quality.warnings 中应包含 FORBIDDEN_SUGGESTION_LANGUAGE
        quality = body.get("quality", {})
        warnings = quality.get("warnings", [])
        warning_codes = {w.get("code") for w in warnings if isinstance(w, dict)}
        self.assertIn(
            "FORBIDDEN_SUGGESTION_LANGUAGE",
            warning_codes,
            msg=f"含「建议」段落应触发 FORBIDDEN_SUGGESTION_LANGUAGE 警告; "
                f"warning codes={warning_codes}",
        )

    # ── B3: P3 已移除，content quality 不再产生 hard-fail ─────────────────────

    def test_b3_p3_failure_no_partial_publish(self) -> None:
        """Gate criterion 4 (updated): P3 已移除；含问题的段落现在返回 200 + content-v1
        body + quality.warnings，不再返回 400。
        """
        md = _replace_first_subtopic_paragraph(minimal_markdown(), PARA_FS_BASE)
        status, body = self._post(md)

        # 新方案：content quality 问题返回 200，data 包含 content-v1
        self.assertEqual(status, 200, msg=f"expected 200, got {status}")
        data = body.get("data") or {}
        self.assertEqual(
            data.get("contract_version"),
            "content-v1",
            msg="新方案下 data 应包含 content-v1 structured payload",
        )

    # ── B4: Determinism across two identical Track B requests ────────────────

    def test_b4_track_b_response_is_deterministic(self) -> None:
        """Gate criterion 1: Track B response (status + deferred codes) reproducible."""
        md = _replace_first_subtopic_paragraph(minimal_markdown(), PARA_FS_BASE)
        status1, body1 = self._post(md)
        status2, body2 = self._post(md)

        self.assertEqual(status1, status2)
        codes1 = sorted(str(it.get("code") or "") for it in body1.get("repair", {}).get("deferred", []))
        codes2 = sorted(str(it.get("code") or "") for it in body2.get("repair", {}).get("deferred", []))
        self.assertEqual(codes1, codes2, msg="Track B must be deterministic")

    # ── B5: B6 pipeline never touches 5.x content ────────────────────────────

    def test_b5_b6_pipeline_never_touches_5x(self) -> None:
        """Gate criterion 5: P0/P1/P3 fix operators must never include 5.x-related ops.

        This is a structural invariant: B6 is scoped to 4.x by design.  Any
        operator name suggesting 5.x manipulation is a regression.
        """
        md = _replace_first_subtopic_paragraph(minimal_markdown(), PARA_DEFICIT_5_BASE)
        _, body = self._post(md)

        repair = body.get("repair", {})
        all_operators = {
            op
            for fix in repair.get("fixes_applied", [])
            for op in fix.get("operators", [])
        }
        forbidden_ops = {
            op for op in all_operators
            if "5_" in op or "5x" in op or "key_issue" in op or "recommend" in op
        }
        self.assertFalse(
            forbidden_ops,
            msg=f"B6 must never touch 5.x; saw operators={forbidden_ops}",
        )


class B6GateRoadmapDocumentationTest(unittest.TestCase):
    """Static guarantees: the gate's own assumptions are documented in README."""

    def test_fixture_readme_marks_synthetic_clearly(self) -> None:
        """README must clearly mark Track B questionnaire as SYNTHETIC."""
        readme = (FIXTURE_DIR / "README.md").read_text(encoding="utf-8")
        self.assertIn("SYNTHETIC", readme, msg="README must mark synthetic data")
        self.assertIn("门禁通过 ≠ 任务修复", readme, msg="README must document gate ≠ task fix")

    def test_real_failure_md_exists_and_is_original(self) -> None:
        """Real fixture must exist and contain the original failure-task signature."""
        self.assertTrue(REAL_FAILURE_MD.exists(), msg=f"missing fixture: {REAL_FAILURE_MD}")
        text = REAL_FAILURE_MD.read_text(encoding="utf-8")
        self.assertIn("壮骨止痛胶囊", text, msg="real failure MD must reference 壮骨止痛胶囊")
        self.assertIn("key_issue_question_refs", text, msg="real failure MD must carry frontmatter")
        self.assertIn("valid_count: 969", text, msg="real failure MD must carry valid_count: 969")


if __name__ == "__main__":
    unittest.main()
