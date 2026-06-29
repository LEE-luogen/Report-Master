"""LLM client abstraction for B5 P2 paragraph rewrite.

Three pieces:

1. ``LLMResponse``   — frozen dataclass: text + tokens + duration.
2. ``LLMClient``     — Protocol; minimum surface needed by rewrite_policy.
3. ``OpenAIChatAdapter`` — thin production adapter over openai SDK.
4. ``FakeLLMClient`` — deterministic test double; scripted responses
                       with call-log assertions.

Design notes:

- The adapter does NOT own provider configuration logic. It reads
  ``OPENAI_API_KEY`` / ``OPENAI_BASE_URL`` / ``OPENAI_MODEL`` from
  ``os.environ`` (loaded via the lightweight .env loader in
  generate_markdown). When ``OPENAI_API_KEY`` is empty, the adapter
  refuses to construct: callers must handle ``LLMUnavailableError``.
  This is the "missing key → skip P2 → fall through to P3" path
  required by user directive 2026-06-28.

- All adapter-specific exceptions inherit from ``LLMError`` so
  rewrite_policy can catch in one place. ``LLMTimeout`` is separate so
  metrics can split timeout vs other failures.

- ``FakeLLMClient`` raises on unexpected extra calls (over-script) and
  on calls after the script is exhausted; this turns silent off-by-one
  errors in tests into loud failures.
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable


# ─── Errors ──────────────────────────────────────────────────────────────────

class LLMError(Exception):
    """Base class for all LLM client errors. rewrite_policy catches this."""


class LLMUnavailableError(LLMError):
    """LLM not configured (e.g. empty OPENAI_API_KEY). Caller should
    skip P2 and route paragraphs to P3."""


class LLMTimeout(LLMError):
    """Per-call timeout exceeded."""


class LLMAPIError(LLMError):
    """Non-timeout API error: rate limit, auth, network, malformed response."""


# ─── Response payload ────────────────────────────────────────────────────────

@dataclass(frozen=True)
class LLMResponse:
    """One LLM chat completion result.

    Fields are intentionally minimal — anything else (logprobs, etc.) is
    not needed by rewrite_policy and would pollute the contract.
    """
    text: str
    input_tokens: int
    output_tokens: int
    duration_s: float


# ─── Client Protocol ─────────────────────────────────────────────────────────

@runtime_checkable
class LLMClient(Protocol):
    """Minimum LLM contract required by rewrite_policy.apply_p2.

    Implementations may add additional methods (e.g. tokenizer access),
    but rewrite_policy only calls ``chat``.
    """

    def chat(
        self,
        system: str,
        user: str,
        *,
        temperature: float,
        timeout: float,
        max_tokens: int,
    ) -> LLMResponse: ...


# ─── Production adapter ──────────────────────────────────────────────────────

class OpenAIChatAdapter:
    """Thin wrapper over the official ``openai`` SDK chat completions.

    Auto-loads ``OPENAI_API_KEY`` / ``OPENAI_BASE_URL`` / ``OPENAI_MODEL``
    from process environment.  Empty API key raises ``LLMUnavailableError``
    at construction time so callers can short-circuit P2 cleanly without
    paying for a failed attempt per paragraph.
    """

    def __init__(
        self,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
    ) -> None:
        api_key = api_key or os.environ.get("OPENAI_API_KEY", "").strip()
        if not api_key:
            raise LLMUnavailableError("OPENAI_API_KEY is empty or unset")

        self._api_key = api_key
        self._base_url = (base_url or os.environ.get("OPENAI_BASE_URL", "")).strip() or None
        self._model = (model or os.environ.get("OPENAI_MODEL", "")).strip()
        if not self._model:
            raise LLMUnavailableError("OPENAI_MODEL is empty or unset")

        try:
            from openai import OpenAI
        except ImportError as exc:  # pragma: no cover — environment issue
            raise LLMUnavailableError("openai SDK not installed") from exc

        try:
            self._client = OpenAI(api_key=self._api_key, base_url=self._base_url)
        except Exception as exc:  # pragma: no cover — SDK constructor failure
            raise LLMUnavailableError(f"openai client init failed: {exc}") from exc

    def chat(
        self,
        system: str,
        user: str,
        *,
        temperature: float,
        timeout: float,
        max_tokens: int,
    ) -> LLMResponse:
        started = time.monotonic()
        try:
            resp = self._client.chat.completions.create(
                model=self._model,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                temperature=temperature,
                max_tokens=max_tokens,
                timeout=timeout,
            )
        except Exception as exc:
            duration = time.monotonic() - started
            # The openai SDK uses APITimeoutError / APIConnectionError /
            # RateLimitError etc.  We classify by class name to avoid
            # version-locking the import.
            cls_name = type(exc).__name__.lower()
            if "timeout" in cls_name:
                raise LLMTimeout(f"openai chat timeout after {duration:.2f}s") from exc
            raise LLMAPIError(f"openai chat failed ({type(exc).__name__}): {exc}") from exc

        duration = time.monotonic() - started

        try:
            text = resp.choices[0].message.content or ""
            usage = getattr(resp, "usage", None) or type("U", (), {})()
            input_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
            output_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
        except (IndexError, AttributeError, TypeError) as exc:
            raise LLMAPIError(f"malformed openai response: {exc}") from exc

        return LLMResponse(
            text=text,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            duration_s=duration,
        )


# ─── Test double ─────────────────────────────────────────────────────────────

@dataclass
class FakeLLMCall:
    """One recorded call for assertion in tests."""
    system: str
    user: str
    temperature: float
    timeout: float
    max_tokens: int


class FakeLLMClient:
    """Scripted LLM client for tests.

    Constructed with an ordered list of ``LLMResponse`` (or exception
    instances to raise).  Each ``chat()`` consumes one entry.

    Strictness:
      - Calling beyond the script length raises ``AssertionError``
        (catches "test expected N calls but code made N+1").
      - The caller can inspect ``self.calls`` after the test.
    """

    def __init__(
        self,
        responses: list[LLMResponse | Exception],
    ) -> None:
        self._queue: list[LLMResponse | Exception] = list(responses)
        self.calls: list[FakeLLMCall] = []

    def chat(
        self,
        system: str,
        user: str,
        *,
        temperature: float,
        timeout: float,
        max_tokens: int,
    ) -> LLMResponse:
        self.calls.append(
            FakeLLMCall(
                system=system,
                user=user,
                temperature=temperature,
                timeout=timeout,
                max_tokens=max_tokens,
            )
        )
        if not self._queue:
            raise AssertionError(
                f"FakeLLMClient.chat() called {len(self.calls)} times but "
                f"only {len(self.calls) - 1} responses were scripted"
            )
        item = self._queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    @property
    def calls_remaining(self) -> int:
        return len(self._queue)


__all__ = [
    "LLMResponse",
    "LLMClient",
    "OpenAIChatAdapter",
    "FakeLLMClient",
    "FakeLLMCall",
    "LLMError",
    "LLMUnavailableError",
    "LLMTimeout",
    "LLMAPIError",
]
