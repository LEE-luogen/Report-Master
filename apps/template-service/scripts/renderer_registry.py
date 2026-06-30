"""Renderer registry for template-service.

Each registered renderer is a *complete* strategy: it bundles the manifest,
template DOCX, content adapter, renderer implementation and (optional)
output validator. ``/preflight`` and ``/render`` must use the adapter and
renderer from the registry — they MUST NOT hardcode ``build_legacy_payload``
or ``TemplateRenderer``.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Protocol

ROOT = Path(__file__).resolve().parent.parent


class _RendererImpl(Protocol):
    """Renderer implementation protocol.

    A renderer must accept ``(template_path, payload)`` in its constructor and
    provide a ``render(output_path)`` method that produces the final DOCX.
    """

    def __init__(self, template_path: Path, payload: dict): ...
    def render(self, output_path: Path) -> Path: ...


# Content adapter: turns the raw content envelope into the legacy/internal
# payload shape expected by the renderer.
ContentAdapter = Callable[..., dict]

# Output validator: receives the rendered DOCX path and the payload; raises
# on failure.
OutputValidator = Callable[[Path, dict], None]

# Renderer factory: produces a renderer instance given (template_path, payload).
RendererFactory = Callable[[Path, dict], _RendererImpl]


class RendererEntry:
    """A registered renderer strategy."""

    def __init__(
        self,
        renderer_id: str,
        manifest_path: Path,
        template_docx_path: Path | None = None,
        template_id: str | None = None,
        content_adapter: ContentAdapter | None = None,
        renderer_factory: RendererFactory | None = None,
        output_validator: OutputValidator | None = None,
        description: str = "",
    ):
        self.renderer_id = renderer_id
        self.manifest_path = manifest_path
        self.template_docx_path = template_docx_path
        self.template_id = template_id or renderer_id
        self.content_adapter = content_adapter
        self.renderer_factory = renderer_factory
        self.output_validator = output_validator
        self.description = description


# ──────────────────────────── Default adapters / renderers ────────────────────────────

def _legacy_adapter(*, content_v1: dict, template_type: str, template_doc: Path) -> dict:
    """Fix-JLK content adapter: legacy bridge."""
    from scripts.content_v1_bridge import BridgeInput, build_legacy_payload

    return build_legacy_payload(
        BridgeInput(
            content_v1=content_v1,
            template_type=template_type,
            template_doc=template_doc,
        )
    )


def _legacy_renderer_factory(template_path: Path, payload: dict) -> _RendererImpl:
    from scripts.render_from_template import TemplateRenderer
    return TemplateRenderer(template_path, payload)


def _legacy_output_validator(docx_path: Path, payload: dict) -> None:
    from scripts.output_validator import validate_docx_output
    result = validate_docx_output(docx_path)
    if isinstance(result, dict) and result.get("status") != "ok":
        errors = result.get("errors", [])
        raise ValueError("; ".join(str(e) for e in errors) or "输出验收失败")


def _kangcai_adapter(*, content_v1: dict, template_type: str, template_doc: Path) -> dict:
    """Kangcai content adapter: passes the envelope through as-is.

    The renderer consumes ``jiangsu-kangcai-content-v1`` directly. We attach a
    few derived hints so the renderer never has to peek at ``content_v1.meta``.
    """
    from scripts.kangcai_renderer import build_kangcai_payload

    return build_kangcai_payload(
        content_v1=content_v1,
        template_type=template_type,
        template_doc=template_doc,
    )


def _kangcai_renderer_factory(template_path: Path, payload: dict) -> _RendererImpl:
    from scripts.kangcai_renderer import KangcaiRenderer
    return KangcaiRenderer(template_path, payload)


def _kangcai_output_validator(docx_path: Path, payload: dict) -> None:
    from scripts.kangcai_renderer import validate_kangcai_output
    validate_kangcai_output(docx_path, payload)


# ---------- Kangcai v2: thin adapter over jskc_runtime ----------

def _kangcai_v2_adapter(*, content_v1: dict, template_type: str, template_doc: Path) -> dict:
    from scripts.kangcai_v2_renderer import kangcai_v2_adapter
    # The v2 envelope already lives in content_v1 (the registry passes
    # whatever the wire delivered). The adapter validates and returns
    # the envelope unchanged.
    return kangcai_v2_adapter(content_v1=content_v1, template_type=template_type, template_doc=template_doc)


def _kangcai_v2_renderer_factory(template_path: Path, payload: dict) -> _RendererImpl:
    from scripts.kangcai_v2_renderer import kangcai_v2_renderer_factory
    return kangcai_v2_renderer_factory(template_path, payload)


def _kangcai_v2_output_validator(docx_path: Path, payload: dict) -> None:
    from scripts.kangcai_v2_renderer import kangcai_v2_output_validator
    kangcai_v2_output_validator(docx_path, payload)


# ──────────────────────────── Built-in registry ────────────────────────────

_RENDERERS: dict[str, RendererEntry] = {
    "fix-jlk-efficacy-docx-v1": RendererEntry(
        renderer_id="fix-jlk-efficacy-docx-v1",
        manifest_path=ROOT / "templates" / "efficacy" / "manifest.json",
        template_docx_path=ROOT / "templates" / "efficacy-report-template.docx",
        template_id="efficacy-v1",
        content_adapter=_legacy_adapter,
        renderer_factory=_legacy_renderer_factory,
        output_validator=_legacy_output_validator,
        description="Fix-JLK efficacy template, legacy bridge + TemplateRenderer.",
    ),
    "kangcai-docx-v1": RendererEntry(
        renderer_id="kangcai-docx-v1",
        manifest_path=ROOT / "templates" / "kangcai" / "manifest.json",
        template_docx_path=ROOT / "templates" / "kangcai" / "template.docx",
        template_id="kangcai-v1",
        content_adapter=_kangcai_adapter,
        renderer_factory=_kangcai_renderer_factory,
        output_validator=_kangcai_output_validator,
        description="Jiangsu Kangcai template, prototype-cloning renderer.",
    ),
    "kangcai-docx-v2": RendererEntry(
        renderer_id="kangcai-docx-v2",
        manifest_path=ROOT / "templates" / "kangcai-v2" / "manifest.json",
        template_docx_path=ROOT / "templates" / "kangcai-v2" / "template.docx",
        template_id="kangcai-v2",
        content_adapter=_kangcai_v2_adapter,
        renderer_factory=_kangcai_v2_renderer_factory,
        output_validator=_kangcai_v2_output_validator,
        description="Jiangsu Kangcai v2; thin adapter over jskc_runtime.render_validated.",
    ),
}


def register_renderer(entry: RendererEntry) -> None:
    """Register a new renderer at runtime."""
    _RENDERERS[entry.renderer_id] = entry


def get_renderer(renderer_id: str) -> RendererEntry:
    """Get a renderer entry by ID. Raises KeyError if not found."""
    if renderer_id not in _RENDERERS:
        available = list(_RENDERERS.keys())
        raise KeyError(
            f"Unknown renderer_id: {renderer_id!r}. "
            f"Available renderers: {available}"
        )
    return _RENDERERS[renderer_id]


def resolve_manifest_path(renderer_id: str | None) -> tuple[Path, str]:
    """Resolve manifest path from renderer_id.

    Returns (manifest_path, effective_template_id).
    Raises KeyError if renderer_id is None or unknown.
    """
    if renderer_id is None:
        available = list(_RENDERERS.keys())
        raise KeyError(
            f"renderer_id is required. Available renderers: {available}"
        )

    entry = get_renderer(renderer_id)
    return entry.manifest_path, entry.template_id


def list_renderers() -> list[dict[str, Any]]:
    """List all registered renderers."""
    return [
        {
            "renderer_id": entry.renderer_id,
            "template_id": entry.template_id,
            "manifest_path": str(entry.manifest_path),
            "description": entry.description,
        }
        for entry in _RENDERERS.values()
    ]
