"""Public API for fix-jlk-runtime.

Two entry points are documented:

* :func:`build_envelope` — strict preflight (no q\\d+ leaks, no 第N段,
  no v1 ``disclaimer``) → envelope assembly → JSON-Schema validation
  against ``content-envelope.v2.schema.json``.

* :func:`scan_visible_docx_nodes` — template-side hook for the final
  docx validator. The template-service must call this on every visible
  text node (body / table / header / footer / chart title) before
  delivering the file.

The module is dependency-free: no FastAPI / Prisma / BullMQ / external
absolute paths. It is reused by the content-service producer, the
template-service renderer, the standalone exported Skill CLI and
all in-package tests.
"""

from __future__ import annotations

from typing import Any

from .content import build_envelope as _build_envelope
from .content import scan_visible_docx_nodes

# Re-export the public entry points.
build_envelope = _build_envelope

__all__ = [
    "build_envelope",
    "scan_visible_docx_nodes",
]
