import { mkdtemp, readFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  DraftSnapshotter,
  saveDraftContent,
  streamReportContentMarkdown,
  streamDraft,
} from "./stream";

describe("saveDraftContent", () => {
  it("saves invalid JSON snapshots as diagnostic artifacts", async () => {
    const root = await mkdtemp(join(tmpdir(), "kangcai-draft-"));
    process.env.STORAGE_ROOT = root;
    const url = await saveDraftContent("job1", '{"intro":"bad"}', "json", false);
    assert.ok(url.includes("/diagnostics/report_content.unvalidated.json.txt"));
    const content = await readFile(url.slice("file://".length), "utf-8");
    assert.equal(content, '{"intro":"bad"}');
  });

  it("saves validated JSON snapshots as content draft artifacts", async () => {
    const root = await mkdtemp(join(tmpdir(), "kangcai-draft-"));
    process.env.STORAGE_ROOT = root;
    const url = await saveDraftContent("job1", '{"meta":{}}', "json", true);
    assert.ok(url.includes("/content/report_content.draft.json"));
  });
});

describe("DraftSnapshotter", () => {
  it("flushes after exceeding the byte threshold", async () => {
    const saved: Array<{ length: number; ts: number }> = [];
    const snap = new DraftSnapshotter({
      jobId: "j1",
      flushIntervalMs: 1_000_000,
      flushThresholdBytes: 16,
      persist: async (_jobId, content) => {
        saved.push({ length: content.length, ts: Date.now() });
        return `file:///tmp/${_jobId}.md`;
      },
    });
    await snap.append("hello world ");
    assert.equal(saved.length, 0);
    await snap.append("once more text");
    assert.equal(saved.length, 1);
    assert.equal(saved[0].length, "hello world once more text".length);
    assert.equal(snap.length, "hello world once more text".length);
    assert.equal(snap.url, "file:///tmp/j1.md");
  });

  it("flushes after the time interval expires", async () => {
    const saved: number[] = [];
    const snap = new DraftSnapshotter({
      jobId: "j2",
      flushIntervalMs: 1,
      flushThresholdBytes: 1_000_000,
      persist: async (_jobId, content) => {
        saved.push(content.length);
        return `file:///tmp/${_jobId}.md`;
      },
    });
    await new Promise((r) => setTimeout(r, 5));
    await snap.append("a");
    assert.equal(saved.length, 1);
  });

  it("replaceFinal overwrites and flushes", async () => {
    const saved: string[] = [];
    const snap = new DraftSnapshotter({
      jobId: "j3",
      flushIntervalMs: 1_000_000,
      flushThresholdBytes: 1_000_000,
      persist: async (_jobId, content) => {
        saved.push(content);
        return "file:///tmp/x.md";
      },
    });
    await snap.append("partial");
    await snap.replaceFinal("final markdown");
    assert.equal(snap.content, "final markdown");
    assert.equal(saved.length, 1);
    assert.equal(saved[saved.length - 1], "final markdown");
  });
});

describe("streamReportContentMarkdown NDJSON parser", () => {
  function buildResponse(lines: string[]): Response {
    const body = lines.join("");
    const stream = new ReadableStream({
      start(controller) {
        const enc = new TextEncoder();
        controller.enqueue(enc.encode(body));
        controller.close();
      },
    });
    return new Response(stream, {
      status: 200,
      headers: { "content-type": "application/x-ndjson" },
    });
  }

  it("parses delta and completed events in order", async () => {
    const lines = [
      JSON.stringify({ type: "content.delta", offset: 0, text: "## 前言\n" }) + "\n",
      JSON.stringify({ type: "content.delta", offset: 6, text: "本次调研\n" }) + "\n",
      JSON.stringify({ type: "content.completed", content: "FINAL", length: 5 }) + "\n",
    ];
    const realFetch = globalThis.fetch;
    globalThis.fetch = async () => buildResponse(lines);
    try {
      const events = [];
      for await (const ev of streamReportContentMarkdown("http://x", {
        questionnaire: {},
        product: "x",
        region: "x",
        survey_period: "x",
      })) {
        events.push(ev);
      }
      assert.equal(events.length, 3);
      assert.equal(events[0].type, "delta");
      assert.equal(events[2].type, "completed");
      if (events[2].type === "completed") {
        assert.equal(events[2].content, "FINAL");
      }
    } finally {
      globalThis.fetch = realFetch;
    }
  });

  it("throws ContentStreamError on error event", async () => {
    const lines = [
      JSON.stringify({ type: "content.delta", offset: 0, text: "x" }) + "\n",
      JSON.stringify({
        type: "error",
        code: "MARKDOWN_GENERATION_FAILED",
        message: "boom",
      }) + "\n",
    ];
    const realFetch = globalThis.fetch;
    globalThis.fetch = async () => buildResponse(lines);
    try {
      await assert.rejects(async () => {
        for await (const {} of streamReportContentMarkdown("http://x", {
          questionnaire: {},
          product: "x",
          region: "x",
          survey_period: "x",
        })) {
          // consume
        }
      }, /boom/);
    } finally {
      globalThis.fetch = realFetch;
    }
  });
});

describe("streamDraft generic NDJSON parser (format discriminator)", () => {
  function buildResponse(lines: string[]): Response {
    const body = lines.join("");
    const stream = new ReadableStream({
      start(controller) {
        const enc = new TextEncoder();
        controller.enqueue(enc.encode(body));
        controller.close();
      },
    });
    return new Response(stream, {
      status: 200,
      headers: { "content-type": "application/x-ndjson" },
    });
  }

  it("carries format=markdown for markdown profiles", async () => {
    const lines = [
      JSON.stringify({ type: "content.delta", format: "markdown", offset: 0, text: "## 前言\n" }) + "\n",
      JSON.stringify({ type: "content.completed", format: "markdown", content: "FINAL", length: 5 }) + "\n",
    ];
    const realFetch = globalThis.fetch;
    globalThis.fetch = async () => buildResponse(lines);
    try {
      const events = [];
      for await (const ev of streamDraft("http://x", {
        questionnaire: {},
        profile_id: "any-markdown-profile",
        product: "x",
        region: "x",
        survey_period: "x",
      })) {
        events.push(ev);
      }
      const completed = events.find((e) => e.type === "completed");
      const delta = events.find((e) => e.type === "delta");
      assert.ok(delta);
      if (delta?.type === "delta") assert.equal(delta.format, "markdown");
      assert.ok(completed);
      if (completed?.type === "completed") {
        assert.equal(completed.format, "markdown");
        assert.equal(completed.content, "FINAL");
      }
    } finally {
      globalThis.fetch = realFetch;
    }
  });

  it("carries format=json and serialises object content", async () => {
    const obj = { meta: { theme: "t" }, overview: "ok" };
    const lines = [
      JSON.stringify({ type: "content.delta", format: "json", offset: 0, text: '{"meta":' }) + "\n",
      JSON.stringify({ type: "content.completed", format: "json", content: obj, length: 0 }) + "\n",
    ];
    const realFetch = globalThis.fetch;
    globalThis.fetch = async () => buildResponse(lines);
    try {
      const events = [];
      for await (const ev of streamDraft("http://x", {
        questionnaire: {},
        profile_id: "any-json-profile",
        product: "x",
        region: "x",
        survey_period: "x",
      })) {
        events.push(ev);
      }
      const completed = events.find((e) => e.type === "completed");
      const delta = events.find((e) => e.type === "delta");
      assert.ok(delta);
      if (delta?.type === "delta") assert.equal(delta.format, "json");
      assert.ok(completed);
      if (completed?.type === "completed") {
        assert.equal(completed.format, "json");
        assert.deepEqual(JSON.parse(completed.content), obj);
      }
    } finally {
      globalThis.fetch = realFetch;
    }
  });

  it("exposes schema_validation_result diagnostics with attempt numbers", async () => {
    const lines = [
      JSON.stringify({ type: "content.unvalidated_delta", format: "json", offset: 0, text: '{"intro":"bad"}' }) + "\n",
      JSON.stringify({
        type: "content.diagnostic",
        format: "json",
        payload: { type: "schema_validation_result", attempt: 0, error_count: 5, errors: [] },
      }) + "\n",
      JSON.stringify({
        type: "content.diagnostic",
        format: "json",
        payload: { type: "schema_validation_result", attempt: 1, error_count: 0, errors: [] },
      }) + "\n",
      JSON.stringify({ type: "content.completed", format: "json", content: { meta: {}, overview: "" }, length: 0 }) + "\n",
    ];
    const realFetch = globalThis.fetch;
    globalThis.fetch = async () => buildResponse(lines);
    try {
      const events = [];
      for await (const ev of streamDraft("http://x", {
        questionnaire: {},
        profile_id: "any-json-profile",
        product: "x",
        region: "x",
        survey_period: "x",
      })) {
        events.push(ev);
      }
      const results = events.filter(
        (e) => e.type === "diagnostic" && e.payload?.type === "schema_validation_result"
      );
      assert.equal(results.length, 2);
      const attempts = results.map((e) =>
        e.type === "diagnostic" ? e.payload?.attempt : undefined
      );
      assert.deepEqual(attempts, [0, 1]);
    } finally {
      globalThis.fetch = realFetch;
    }
  });

  it("surfaces structured error codes from the server", async () => {
    const lines = [
      JSON.stringify({ type: "content.unvalidated_delta", format: "json", offset: 0, text: '{"intro":"bad"}' }) + "\n",
      JSON.stringify({
        type: "error",
        format: "json",
        code: "AUTHORITATIVE_META_INVALID",
        message: "missing valid_count",
      }) + "\n",
    ];
    const realFetch = globalThis.fetch;
    globalThis.fetch = async () => buildResponse(lines);
    try {
      let captured: unknown;
      try {
        for await (const {} of streamDraft("http://x", {
          questionnaire: {},
          profile_id: "any-json-profile",
          product: "x",
          region: "x",
          survey_period: "x",
        })) {
          // consume
        }
        assert.fail("expected streamDraft to throw");
      } catch (err) {
        captured = err;
      }
      assert.ok(captured && typeof captured === "object");
      assert.equal((captured as Record<string, unknown>).code, "AUTHORITATIVE_META_INVALID");
    } finally {
      globalThis.fetch = realFetch;
    }
  });
});
