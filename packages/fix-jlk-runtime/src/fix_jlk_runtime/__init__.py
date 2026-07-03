"""fix-jlk-runtime v2 public package.

Exposes the stable v2 contract constants:

* ``PROFILE_ID``      — ``fix-jlk-patient-questionnaire``
* ``PROFILE_VERSION`` — ``2.0.0``
* ``CONTENT_SCHEMA``  — ``fix-jlk-content-v2``
* ``RENDERER_ID``     — ``fix-jlk-efficacy-docx-v2``
* ``RUNTIME_VERSION`` — ``2.0.0``

The contract layer is intentionally dependency-free (no FastAPI / Prisma /
BullMQ / httpx / external absolute paths) so it can be reused by:

* the content-service producer (HTTP adapter)
* the template-service renderer (Word adapter)
* the standalone exported Skill (CLI / batch use)
* the sync tool that copies schemas into ``apps/web/report-contracts``
"""

from __future__ import annotations

PROFILE_ID = "fix-jlk-patient-questionnaire"
PROFILE_VERSION = "2.0.0"
CONTENT_SCHEMA = "fix-jlk-content-v2"
RENDERER_ID = "fix-jlk-efficacy-docx-v2"
RUNTIME_VERSION = "2.0.0"

__all__ = [
    "PROFILE_ID",
    "PROFILE_VERSION",
    "CONTENT_SCHEMA",
    "RENDERER_ID",
    "RUNTIME_VERSION",
]
