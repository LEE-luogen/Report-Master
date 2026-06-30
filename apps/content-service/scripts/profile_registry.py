"""Profile registry for content-service.

Maps profile_id to content generation strategy.
Each profile has a dedicated producer that knows how to generate
the structured content for that report type.

Phase 4 adds the generic draft contract (Markdown or JSON) alongside
the legacy Markdown-only fields:

  * ``draft_format``           : "markdown" | "json"
  * ``draft_generator``        : sync generator returning the draft body
  * ``draft_stream_generator`` : iterator yielding (kind, payload) where
                                 ``kind`` ∈ {"delta", "completed"}.

Legacy ``markdown_generator`` / ``markdown_stream_generator`` are kept
for Markdown profiles (Fix-JLK). Kangcai v2 uses ``draft_format="json"``
exclusively and rejects Markdown inputs with ``DRAFT_FORMAT_MISMATCH``.
"""
from __future__ import annotations

from typing import Any, Callable, Iterator

# Type alias for content producer functions
ContentProducer = Callable[..., dict[str, Any]]

# Type alias for preflight functions
# Should raise PreflightError on failure, or return a dict on success.
PreflightFunc = Callable[..., dict[str, Any]]

# Type alias for markdown generator functions
# Returns a markdown string (sync, non-streaming).
MarkdownGenerator = Callable[..., str]

# Type alias for streaming markdown generators.
# Must yield (kind, payload) tuples just like
# ``scripts.generate_markdown.stream_report_content_markdown``:
#   ("delta", text)      — raw chunk delivered by the model
#   ("completed", final) — final cleaned markdown string
MarkdownStreamGenerator = Callable[..., Iterator[tuple[str, str]]]

# Generic draft generators (Phase 4). Sync returns a string for
# Markdown drafts or a dict for JSON drafts. Stream yields
# ("delta", str) for raw text chunks and ("completed", str | dict).
DraftGenerator = Callable[..., Any]
DraftStreamGenerator = Callable[..., Iterator[tuple[str, Any]]]


class ProfileEntry:
    """A registered profile's content generation strategy."""

    def __init__(
        self,
        profile_id: str,
        display_name: str,
        producer: ContentProducer,
        content_schema: str | None = None,
        preflight: PreflightFunc | None = None,
        markdown_generator: MarkdownGenerator | None = None,
        markdown_stream_generator: MarkdownStreamGenerator | None = None,
        # Phase 4 additions
        draft_format: str = "markdown",
        draft_generator: DraftGenerator | None = None,
        draft_stream_generator: DraftStreamGenerator | None = None,
        profile_version: str | None = None,
    ):
        if draft_format not in ("markdown", "json"):
            raise ValueError(
                f"unsupported draft_format={draft_format!r}; expected 'markdown' or 'json'"
            )
        self.profile_id = profile_id
        self.display_name = display_name
        self.producer = producer
        self.content_schema = content_schema
        self.preflight = preflight
        self.markdown_generator = markdown_generator
        self.markdown_stream_generator = markdown_stream_generator
        self.draft_format = draft_format
        self.draft_generator = draft_generator
        self.draft_stream_generator = draft_stream_generator
        self.profile_version = profile_version


# Profile registry. Keyed by ``profile_id`` for backward compatibility;
# the same profile may be re-registered when v2 is added (last write
# wins), so we also expose a versioned index for callers that need to
# disambiguate.
_PROFILES: dict[str, ProfileEntry] = {}
_VERSIONED: dict[tuple[str, str], ProfileEntry] = {}


def register_profile(entry: ProfileEntry, *, set_default: bool | None = None) -> None:
    """Register a profile's content generation strategy.

    Parameters
    ----------
    set_default
        When ``True``, the entry also becomes the default for
        ``get_profile(profile_id)``. When ``None`` (default) the first
        registration for a given ``profile_id`` becomes the default and
        subsequent registrations only populate the versioned index. When
        ``False``, the entry is only added to the versioned index.

    Phase 4 invariant: Kangcai v2 registers with ``set_default=False`` so
    it does not break v1 callers that resolve by ``profile_id`` alone.
    The default flip happens in Phase 9/10 once full E2E passes.
    """
    if set_default is True:
        _PROFILES[entry.profile_id] = entry
    elif set_default is None:
        _PROFILES.setdefault(entry.profile_id, entry)
    if entry.profile_version:
        _VERSIONED[(entry.profile_id, entry.profile_version)] = entry


def get_profile(profile_id: str) -> ProfileEntry:
    """Get a profile entry by ID. Raises KeyError if not found."""
    if profile_id not in _PROFILES:
        available = list(_PROFILES.keys())
        raise KeyError(
            f"Unknown profile_id: {profile_id!r}. "
            f"Available profiles: {available}"
        )
    return _PROFILES[profile_id]


def get_profile_versioned(profile_id: str, version: str) -> ProfileEntry:
    """Return the profile entry registered with the exact version."""
    key = (profile_id, version)
    if key not in _VERSIONED:
        raise KeyError(f"Unknown profile_id+version: {profile_id!r}@{version!r}")
    return _VERSIONED[key]


def get_producer(profile_id: str) -> ContentProducer:
    """Get the content producer function for a profile."""
    return get_profile(profile_id).producer


def get_preflight(profile_id: str) -> PreflightFunc | None:
    """Get the preflight function for a profile (if any)."""
    return get_profile(profile_id).preflight


def get_markdown_generator(profile_id: str) -> MarkdownGenerator | None:
    """Get the markdown generator function for a profile (if any)."""
    return get_profile(profile_id).markdown_generator


def list_profiles() -> list[dict[str, str]]:
    """List all registered profiles."""
    return [
        {
            "profile_id": entry.profile_id,
            "display_name": entry.display_name,
            "content_schema": entry.content_schema or "",
            "draft_format": entry.draft_format,
            "profile_version": entry.profile_version or "",
        }
        for entry in _PROFILES.values()
    ]
