"""Profile registry for content-service.

Maps profile_id to content generation strategy.
Each profile has a dedicated producer that knows how to generate
the structured content for that report type.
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
    ):
        self.profile_id = profile_id
        self.display_name = display_name
        self.producer = producer
        self.content_schema = content_schema
        self.preflight = preflight
        self.markdown_generator = markdown_generator
        self.markdown_stream_generator = markdown_stream_generator


# Profile registry
_PROFILES: dict[str, ProfileEntry] = {}


def register_profile(entry: ProfileEntry) -> None:
    """Register a profile's content generation strategy."""
    _PROFILES[entry.profile_id] = entry


def get_profile(profile_id: str) -> ProfileEntry:
    """Get a profile entry by ID. Raises KeyError if not found."""
    if profile_id not in _PROFILES:
        available = list(_PROFILES.keys())
        raise KeyError(
            f"Unknown profile_id: {profile_id!r}. "
            f"Available profiles: {available}"
        )
    return _PROFILES[profile_id]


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
        }
        for entry in _PROFILES.values()
    ]
