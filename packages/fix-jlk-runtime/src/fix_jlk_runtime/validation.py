"""Validation primitives for fix-jlk-runtime v2.

Two independent validation layers live here:

1. **Internal-ref guard** — prevents internal question identifiers
   (``q01`` / ``Q07`` / ...) and section orchestration language
   (``第1段对应q02``) from leaking into the rendered body text.
   The front matter (``key_issue_question_refs``) is exempt because
   it never reaches the Word document.

2. **Envelope-level helpers** — raise a structured ``ValueError`` for
   profile / version / schema mismatches. These are used by
   ``api.build_envelope`` to fail loudly when the caller hands in the
   wrong contract version.

The module is dependency-free: no FastAPI / Prisma / httpx / external
absolute paths. It is reused by:

* the content-service producer (``apps/content-service/profiles/fix_jlk/producer_v2.py``)
* the template-service renderer (``apps/template-service/scripts/fix_jlk_v2_renderer.py``)
* the standalone exported Skill CLI
* the public ``build_envelope`` entry point
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from . import CONTENT_SCHEMA, PROFILE_ID, PROFILE_VERSION, RENDERER_ID, RUNTIME_VERSION


# ---------------------------------------------------------------------------
# Internal-ref guard (port of external _internal_ref_guard.py)
# ---------------------------------------------------------------------------

# Internal question ref pattern: `q` followed by digits, case-insensitive.
INTERNAL_REF_PATTERN = re.compile(r"q\d+", re.IGNORECASE)

# Section-orchestration language: "第1段对应q02" / "第 2 段：" etc.
INTERNAL_SECTION_REF_PATTERN = re.compile(r"第\s*\d+\s*段")


@dataclass(frozen=True)
class InternalRefIssue:
    """A single violation surfaced by the guard."""

    rule: str  # "internal_ref" | "section_orchestration"
    snippet: str  # The offending substring (truncated)
    description: str  # Human-readable explanation for the AI author


def find_internal_ref_violations(
    text: str, *, max_snippet: int = 60
) -> list[InternalRefIssue]:
    """Return all internal-ref / section-orchestration violations in ``text``.

    Empty / whitespace-only text returns no violations. Each issue carries a
    snippet up to ``max_snippet`` characters centered on the match for
    actionable error messages.
    """
    if not text or not text.strip():
        return []
    issues: list[InternalRefIssue] = []
    for match in INTERNAL_REF_PATTERN.finditer(text):
        issues.append(
            InternalRefIssue(
                rule="internal_ref",
                snippet=_centered_snippet(text, match.start(), match.end(), max_snippet),
                description=(
                    "正文含内部题号 q\\d+，请改用题目语义。"
                    "front matter 的 key_issue_question_refs 字段不受此限制。"
                ),
            )
        )
    for match in INTERNAL_SECTION_REF_PATTERN.finditer(text):
        issues.append(
            InternalRefIssue(
                rule="section_orchestration",
                snippet=_centered_snippet(text, match.start(), match.end(), max_snippet),
                description=(
                    "正文含'第N段'内部编排痕迹（如'第1段对应q02'），"
                    "请删除前缀或直接以题目语义开头。"
                ),
            )
        )
    return issues


def _centered_snippet(text: str, start: int, end: int, max_len: int) -> str:
    """Return up to ``max_len`` chars of ``text`` centered on the [start, end) match."""
    if end - start >= max_len:
        return text[start : start + max_len]
    pad = (max_len - (end - start)) // 2
    left = max(0, start - pad)
    right = min(len(text), end + pad)
    snippet = text[left:right]
    if left > 0:
        snippet = "..." + snippet
    if right < len(text):
        snippet = snippet + "..."
    return snippet


def assert_clean_body_text(text: str, *, location: str) -> None:
    """Raise ``ValueError`` with a structured message if ``text`` is not clean.

    ``location`` is a short string used in the error message to identify where
    the bad text came from (e.g. ``"4.2 / q05 / 复查项目认知分析"`` or
    ``"5.1 / 第 2 段"``).
    """
    issues = find_internal_ref_violations(text)
    if not issues:
        return
    parts = [f"{location}：{issue.description}（匹配：{issue.snippet!r}）" for issue in issues]
    raise ValueError("；".join(parts))


def scan_visible_nodes(
    nodes: list[str], *, location_prefix: str = "node"
) -> None:
    """Scan a list of visible text nodes (body, table cells, headers,
    footers, chart titles) for internal refs.

    Raises ``ValueError`` on the first node with violations, identifying
    the offending node by 1-based index (``#1``, ``#2``, ...). The
    template-service final validator uses this to enforce the same rule
    after the docx is rendered.
    """
    for i, text in enumerate(nodes, start=1):
        issues = find_internal_ref_violations(text)
        if not issues:
            continue
        parts = [
            f"{issue.description}（匹配：{issue.snippet!r}）" for issue in issues
        ]
        raise ValueError(f"{location_prefix} #{i}：'；'.join 异常: {'；'.join(parts)}")


# ---------------------------------------------------------------------------
# Envelope-level contract guards
# ---------------------------------------------------------------------------


def assert_profile_match(envelope: dict) -> None:
    """Assert envelope.profile_id/version match the v2 contract.

    Raises ``ValueError`` when the envelope was produced by a different
    profile / version (e.g. v1 leftover) — this prevents silent v1
    leakage into v2-only consumers.
    """
    if envelope.get("profile_id") != PROFILE_ID:
        raise ValueError(
            f"profile_id mismatch: envelope has {envelope.get('profile_id')!r}, "
            f"expected {PROFILE_ID!r}"
        )
    if envelope.get("profile_version") != PROFILE_VERSION:
        raise ValueError(
            f"profile_version mismatch: envelope has "
            f"{envelope.get('profile_version')!r}, expected {PROFILE_VERSION!r}"
        )
    if envelope.get("renderer_id") != RENDERER_ID:
        raise ValueError(
            f"renderer_id mismatch: envelope has {envelope.get('renderer_id')!r}, "
            f"expected {RENDERER_ID!r}"
        )
    if envelope.get("runtime_version") != RUNTIME_VERSION:
        raise ValueError(
            f"runtime_version mismatch: envelope has "
            f"{envelope.get('runtime_version')!r}, expected {RUNTIME_VERSION!r}"
        )
    if envelope.get("contract_version") != CONTENT_SCHEMA:
        raise ValueError(
            f"contract_version mismatch: envelope has "
            f"{envelope.get('contract_version')!r}, expected {CONTENT_SCHEMA!r}"
        )


__all__ = [
    "INTERNAL_REF_PATTERN",
    "INTERNAL_SECTION_REF_PATTERN",
    "InternalRefIssue",
    "find_internal_ref_violations",
    "assert_clean_body_text",
    "scan_visible_nodes",
    "assert_profile_match",
]
