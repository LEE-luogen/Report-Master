"""Streaming markdown endpoint contract tests.

Covers:
  1. Normal stream: NDJSON content.delta events with monotonic offset and a
     final content.completed event whose `content` ends with the front
     matter rules applied.
  2. Empty upstream response: yields a single error event (no fake
     completion).
  3. Upstream exception mid-stream: yields error event after partial deltas.

The OpenAI client is monkeypatched at scripts.generate_markdown.OpenAI to
avoid hitting the real network.
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import app  # noqa: E402
from tests.test_jlk_pipeline import efficacy_questionnaire  # noqa: E402


def _delta(text: str):
    """Build an OpenAI-style stream event with a single delta token."""

    class _Delta:
        content = text

    class _Choice:
        delta = _Delta()

    class _Event:
        choices = [_Choice()]

    return _Event()


def _fake_openai_factory(deltas: list[str], *, raise_on_iter: bool = False):
    """Create a fake OpenAI() constructor that yields the given deltas."""

    class _Completions:
        def create(self, **_kwargs):
            def gen():
                for d in deltas:
                    yield _delta(d)
                if raise_on_iter:
                    raise RuntimeError("connection reset")

            return gen()

    class _Chat:
        completions = _Completions()

    class _Client:
        chat = _Chat()

    def factory(*_args, **_kwargs):
        return _Client()

    return factory


class StreamMarkdownEndpointTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def _post_stream(self, payload: dict) -> list[dict]:
        with self.client.stream(
            "POST", "/generate-markdown-stream", json=payload
        ) as resp:
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(
                resp.headers["content-type"].split(";")[0], "application/x-ndjson"
            )
            collected: list[dict] = []
            for line in resp.iter_lines():
                if not line:
                    continue
                collected.append(json.loads(line))
        return collected

    def _payload(self) -> dict:
        return {
            "questionnaire": efficacy_questionnaire(),
            "product": "测试品种",
            "region": "北京市",
            "survey_period": "2025年10月",
            "sample_size": 100,
            "theme": "厄贝沙坦氢氯噻嗪片用药体验与疗效反馈-患者调查问卷",
            "key_issue_question_refs": ["q01"],
        }

    def test_normal_stream_emits_deltas_and_completed(self) -> None:
        deltas = ["## 前言\n", "本次调研覆盖北京市。\n"]
        factory = _fake_openai_factory(deltas)
        with mock.patch("scripts.generate_markdown.OpenAI", factory, create=True):
            with mock.patch.dict("sys.modules", {"openai": mock.MagicMock(OpenAI=factory)}):
                events = self._post_stream(self._payload())

        delta_events = [e for e in events if e["type"] == "content.delta"]
        completed = [e for e in events if e["type"] == "content.completed"]
        errors = [e for e in events if e["type"] == "error"]

        self.assertEqual(len(delta_events), 2)
        self.assertEqual(delta_events[0]["offset"], 0)
        self.assertEqual(delta_events[1]["offset"], len(deltas[0]))
        self.assertEqual(delta_events[0]["text"], deltas[0])
        self.assertEqual(delta_events[1]["text"], deltas[1])

        self.assertEqual(len(completed), 1)
        final = completed[0]["content"]
        # Final content must have front matter prepended (model omitted it).
        self.assertTrue(final.startswith("---"))
        self.assertIn("product: 测试品种", final)
        self.assertEqual(completed[0]["length"], len(final))
        self.assertEqual(errors, [])

    def test_empty_upstream_emits_error_event(self) -> None:
        factory = _fake_openai_factory([])
        with mock.patch("scripts.generate_markdown.OpenAI", factory, create=True):
            with mock.patch.dict("sys.modules", {"openai": mock.MagicMock(OpenAI=factory)}):
                events = self._post_stream(self._payload())

        completed = [e for e in events if e["type"] == "content.completed"]
        errors = [e for e in events if e["type"] == "error"]

        self.assertEqual(completed, [], msg="empty stream must not fake completion")
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]["code"], "MARKDOWN_GENERATION_FAILED")

    def test_upstream_interrupt_emits_error_after_deltas(self) -> None:
        deltas = ["## 前言\n", "本次调研覆盖北京市。\n"]
        factory = _fake_openai_factory(deltas, raise_on_iter=True)
        with mock.patch("scripts.generate_markdown.OpenAI", factory, create=True):
            with mock.patch.dict("sys.modules", {"openai": mock.MagicMock(OpenAI=factory)}):
                events = self._post_stream(self._payload())

        delta_events = [e for e in events if e["type"] == "content.delta"]
        completed = [e for e in events if e["type"] == "content.completed"]
        errors = [e for e in events if e["type"] == "error"]

        self.assertEqual(len(delta_events), 2)
        self.assertEqual(completed, [])
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]["code"], "MARKDOWN_GENERATION_FAILED")


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
