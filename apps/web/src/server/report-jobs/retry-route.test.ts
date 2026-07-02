import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { createRetryPostHandler, type RetryRouteDependencies } from "@/app/api/report-jobs/[jobId]/retry/route";

const UUID = "550e8400-e29b-41d4-a716-446655440000";

function request(body: unknown) {
  return new Request("http://localhost/api/report-jobs/source/retry", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  });
}

function context(jobId = "source") {
  return { params: Promise.resolve({ jobId }) };
}

function source(overrides: Record<string, unknown> = {}) {
  return {
    id: "source",
    createdById: "dev-system-user",
    status: "content_failed",
    dataSource: { fileUrl: "file:///tmp/source.xlsx", parseStatus: "parsed" },
    ...overrides,
  };
}

function dependencies(overrides: Partial<RetryRouteDependencies> = {}) {
  const calls = { enqueue: 0, read: 0, failed: 0, events: 0 };
  const deps: RetryRouteDependencies = {
    queueConfigured: () => true,
    findSourceJob: async () => source(),
    readSourceArtifact: async () => { calls.read += 1; return Buffer.from("xlsx"); },
    createRetryJob: async () => ({
      ok: true,
      idempotent: false,
      job: { id: "retry-1", status: "queued" },
    }),
    enqueue: async () => { calls.enqueue += 1; },
    markFailed: async () => { calls.failed += 1; },
    addEvent: async () => { calls.events += 1; },
    ...overrides,
  };
  return { deps, calls };
}

async function body(response: Response) {
  return await response.json() as { data?: { id?: string }; error?: { code?: string } };
}

describe("retry route", () => {
  it("creates and enqueues a retry job", async () => {
    const { deps, calls } = dependencies();
    const response = await createRetryPostHandler(deps)(request({ request_id: UUID }), context());
    assert.equal(response.status, 200);
    assert.equal((await body(response)).data?.id, "retry-1");
    assert.equal(calls.read, 1);
    assert.equal(calls.enqueue, 1);
  });

  it("returns an idempotent job without enqueuing twice", async () => {
    const { deps, calls } = dependencies({
      createRetryJob: async () => ({
        ok: true,
        idempotent: true,
        job: { id: "retry-existing", status: "queued" },
      }),
    });
    const response = await createRetryPostHandler(deps)(request({ request_id: UUID }), context());
    assert.equal((await body(response)).data?.id, "retry-existing");
    assert.equal(calls.enqueue, 0);
  });

  for (const status of ["failed", "content_failed", "template_failed"]) {
    it(`accepts ${status}`, async () => {
      const { deps } = dependencies({ findSourceJob: async () => source({ status }) });
      const response = await createRetryPostHandler(deps)(request({ request_id: UUID }), context());
      assert.equal(response.status, 200);
    });
  }

  it("hides jobs owned by another user", async () => {
    const { deps } = dependencies({ findSourceJob: async () => source({ createdById: "other" }) });
    const response = await createRetryPostHandler(deps)(request({ request_id: UUID }), context());
    assert.equal(response.status, 404);
    assert.equal((await body(response)).error?.code, "REPORT_JOB_NOT_FOUND");
  });

  it("rejects a non-retryable source", async () => {
    const { deps } = dependencies({
      createRetryJob: async () => ({ ok: false, error: "NOT_RETRYABLE" }),
    });
    const response = await createRetryPostHandler(deps)(request({ request_id: UUID }), context());
    assert.equal(response.status, 409);
    assert.equal((await body(response)).error?.code, "REPORT_JOB_NOT_RETRYABLE");
  });

  it("rejects a missing source artifact", async () => {
    const { deps, calls } = dependencies({
      readSourceArtifact: async () => { throw new Error("ENOENT"); },
    });
    const response = await createRetryPostHandler(deps)(request({ request_id: UUID }), context());
    assert.equal(response.status, 409);
    assert.equal((await body(response)).error?.code, "REPORT_JOB_DATA_SOURCE_UNAVAILABLE");
    assert.equal(calls.enqueue, 0);
  });

  it("marks the new job failed when enqueue fails", async () => {
    const { deps, calls } = dependencies({
      enqueue: async () => { throw new Error("redis down"); },
    });
    const response = await createRetryPostHandler(deps)(request({ request_id: UUID }), context());
    assert.equal(response.status, 503);
    assert.equal((await body(response)).error?.code, "QUEUE_ENQUEUE_FAILED");
    assert.equal(calls.failed, 1);
    assert.equal(calls.events, 1);
  });

  it("validates request_id before touching dependencies", async () => {
    const { deps, calls } = dependencies();
    const response = await createRetryPostHandler(deps)(request({ request_id: "bad" }), context());
    assert.equal(response.status, 422);
    assert.equal(calls.read, 0);
    assert.equal(calls.enqueue, 0);
  });
});
