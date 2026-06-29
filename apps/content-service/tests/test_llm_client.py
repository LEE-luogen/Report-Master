"""Tests for scripts.llm_client.

Covers:
  - FakeLLMClient scripted-response semantics + call recording
  - FakeLLMClient strictness (over-call / under-call detection)
  - LLMResponse immutability + field types
  - LLMUnavailableError raised when OPENAI_API_KEY is missing/empty
  - Protocol structural typing (FakeLLMClient satisfies LLMClient)
"""
from __future__ import annotations

import os
import unittest
from unittest import mock

from scripts.llm_client import (
    FakeLLMClient,
    LLMAPIError,
    LLMClient,
    LLMResponse,
    LLMTimeout,
    LLMUnavailableError,
    OpenAIChatAdapter,
)


def _resp(text: str = "ok") -> LLMResponse:
    return LLMResponse(text=text, input_tokens=10, output_tokens=20, duration_s=0.1)


class FakeLLMClientScriptingTest(unittest.TestCase):

    def test_returns_scripted_response_in_order(self) -> None:
        fake = FakeLLMClient([_resp("first"), _resp("second")])
        a = fake.chat("sys", "u1", temperature=0.3, timeout=10, max_tokens=600)
        b = fake.chat("sys", "u2", temperature=0.3, timeout=10, max_tokens=600)
        self.assertEqual(a.text, "first")
        self.assertEqual(b.text, "second")

    def test_records_each_call_for_assertion(self) -> None:
        fake = FakeLLMClient([_resp("x")])
        fake.chat("SYS", "USER", temperature=0.3, timeout=10, max_tokens=600)
        self.assertEqual(len(fake.calls), 1)
        c = fake.calls[0]
        self.assertEqual(c.system, "SYS")
        self.assertEqual(c.user, "USER")
        self.assertEqual(c.temperature, 0.3)
        self.assertEqual(c.timeout, 10)
        self.assertEqual(c.max_tokens, 600)

    def test_over_call_raises_assertion_error(self) -> None:
        fake = FakeLLMClient([_resp("only")])
        fake.chat("s", "u", temperature=0.3, timeout=10, max_tokens=600)
        with self.assertRaises(AssertionError) as cm:
            fake.chat("s", "u", temperature=0.3, timeout=10, max_tokens=600)
        self.assertIn("called 2 times", str(cm.exception))

    def test_scripted_exception_is_raised(self) -> None:
        fake = FakeLLMClient([LLMTimeout("scripted timeout")])
        with self.assertRaises(LLMTimeout):
            fake.chat("s", "u", temperature=0.3, timeout=10, max_tokens=600)

    def test_calls_remaining_decreases(self) -> None:
        fake = FakeLLMClient([_resp(), _resp(), _resp()])
        self.assertEqual(fake.calls_remaining, 3)
        fake.chat("s", "u", temperature=0.3, timeout=10, max_tokens=600)
        self.assertEqual(fake.calls_remaining, 2)

    def test_satisfies_llm_client_protocol(self) -> None:
        """Structural typing check: FakeLLMClient must be an LLMClient."""
        fake = FakeLLMClient([_resp()])
        self.assertIsInstance(fake, LLMClient)


class LLMResponseImmutabilityTest(unittest.TestCase):

    def test_response_is_frozen(self) -> None:
        r = _resp()
        with self.assertRaises(Exception):  # FrozenInstanceError
            r.text = "mutated"  # type: ignore[misc]

    def test_response_fields_typed(self) -> None:
        r = LLMResponse(text="ok", input_tokens=1, output_tokens=2, duration_s=0.5)
        self.assertIsInstance(r.text, str)
        self.assertIsInstance(r.input_tokens, int)
        self.assertIsInstance(r.output_tokens, int)
        self.assertIsInstance(r.duration_s, float)


class OpenAIAdapterAvailabilityTest(unittest.TestCase):

    def test_empty_api_key_raises_unavailable(self) -> None:
        """Per B5 user directive 2026-06-28: missing key must NOT 500 the
        service.  Adapter raises LLMUnavailableError; rewrite_policy
        catches and falls through to P3.
        """
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "", "OPENAI_MODEL": "x"}, clear=False):
            with self.assertRaises(LLMUnavailableError) as cm:
                OpenAIChatAdapter()
            self.assertIn("OPENAI_API_KEY", str(cm.exception))

    def test_whitespace_only_api_key_raises_unavailable(self) -> None:
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "   ", "OPENAI_MODEL": "x"}, clear=False):
            with self.assertRaises(LLMUnavailableError):
                OpenAIChatAdapter()

    def test_empty_model_raises_unavailable(self) -> None:
        with mock.patch.dict(
            os.environ,
            {"OPENAI_API_KEY": "dummy-key-not-real", "OPENAI_MODEL": ""},
            clear=False,
        ):
            with self.assertRaises(LLMUnavailableError) as cm:
                OpenAIChatAdapter()
            self.assertIn("OPENAI_MODEL", str(cm.exception))


class OpenAIAdapterChatTest(unittest.TestCase):
    """Adapter chat-call behavior with mocked openai SDK."""

    def _build_adapter_with_mock_sdk(
        self,
        completion_response,
        side_effect=None,
    ) -> OpenAIChatAdapter:
        """Construct an OpenAIChatAdapter whose internal client is mocked."""
        with mock.patch.dict(
            os.environ,
            {"OPENAI_API_KEY": "dummy", "OPENAI_MODEL": "test-model"},
            clear=False,
        ):
            adapter = OpenAIChatAdapter()
        # Replace the internal client with a mock
        fake_client = mock.MagicMock()
        if side_effect is not None:
            fake_client.chat.completions.create.side_effect = side_effect
        else:
            fake_client.chat.completions.create.return_value = completion_response
        adapter._client = fake_client
        return adapter

    def test_chat_returns_text_and_tokens(self) -> None:
        # Build a fake openai response object
        msg = mock.MagicMock()
        msg.content = "hello world"
        choice = mock.MagicMock()
        choice.message = msg
        resp = mock.MagicMock()
        resp.choices = [choice]
        usage = mock.MagicMock()
        usage.prompt_tokens = 50
        usage.completion_tokens = 30
        resp.usage = usage

        adapter = self._build_adapter_with_mock_sdk(resp)
        result = adapter.chat("sys", "user", temperature=0.3, timeout=10, max_tokens=600)

        self.assertEqual(result.text, "hello world")
        self.assertEqual(result.input_tokens, 50)
        self.assertEqual(result.output_tokens, 30)
        self.assertGreaterEqual(result.duration_s, 0.0)

    def test_chat_classifies_timeout_error(self) -> None:
        class APITimeoutError(Exception):
            pass

        adapter = self._build_adapter_with_mock_sdk(
            completion_response=None,
            side_effect=APITimeoutError("simulated timeout"),
        )
        with self.assertRaises(LLMTimeout):
            adapter.chat("sys", "user", temperature=0.3, timeout=1, max_tokens=600)

    def test_chat_classifies_non_timeout_as_api_error(self) -> None:
        class RateLimitError(Exception):
            pass

        adapter = self._build_adapter_with_mock_sdk(
            completion_response=None,
            side_effect=RateLimitError("rate limit hit"),
        )
        with self.assertRaises(LLMAPIError) as cm:
            adapter.chat("sys", "user", temperature=0.3, timeout=10, max_tokens=600)
        self.assertIn("RateLimitError", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
