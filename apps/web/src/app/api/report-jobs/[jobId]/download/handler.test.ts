import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  buildContentDisposition,
  handleDownload,
  isDownloadable,
  type DownloadDeps,
  type DownloadJob,
} from "./handler";

const DOCX_MIME =
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document";

function makeDeps(overrides: Partial<DownloadDeps> & { job?: DownloadJob | null; fileBuffer?: Buffer; readError?: Error }): DownloadDeps {
  return {
    findJob: overrides.findJob ?? (async () => overrides.job ?? null),
    readFile:
      overrides.readFile ??
      (async () => {
        if (overrides.readError) throw overrides.readError;
        return overrides.fileBuffer ?? Buffer.from("DOCXDATA");
      }),
  };
}

async function readJsonError(res: Response): Promise<{ code: string; message: string }> {
  const body = (await res.json()) as { error?: { code: string; message: string } };
  assert.ok(body.error, "expected error envelope");
  return body.error!;
}

describe("isDownloadable", () => {
  it("permits completed and review_required", () => {
    assert.equal(isDownloadable("completed"), true);
    assert.equal(isDownloadable("review_required"), true);
  });

  it("rejects in-flight and failure statuses", () => {
    for (const s of [
      "draft",
      "queued",
      "parsing",
      "generating_content",
      "content_failed",
      "rendering_template",
      "template_failed",
      "validating",
      "failed",
      "cancelled",
    ]) {
      assert.equal(isDownloadable(s), false, `status ${s} should not be downloadable`);
    }
  });
});

describe("buildContentDisposition", () => {
  it("emits both ASCII fallback and RFC 5987 filename* for Chinese titles", () => {
    const cd = buildContentDisposition("某品种2024年Q4疗效报告");
    assert.match(cd, /^attachment;/);
    // ASCII fallback must contain only printable ASCII (no control chars, no high-bit bytes)
    const asciiMatch = cd.match(/filename="([^"]+)"/);
    assert.ok(asciiMatch, "expected filename=\"…\" segment");
    const asciiPart = asciiMatch![1];
    assert.ok(/^[\x20-\x7E]+$/.test(asciiPart), `ASCII fallback contains non-ASCII: ${asciiPart}`);
    assert.ok(asciiPart.endsWith(".docx"));
    // filename* must percent-encode non-ASCII
    const starMatch = cd.match(/filename\*=UTF-8''([^;]+)/);
    assert.ok(starMatch, "expected RFC 5987 filename* segment");
    assert.equal(decodeURIComponent(starMatch![1]), "某品种2024年Q4疗效报告.docx");
  });

  it("falls back to report.docx when title is blank", () => {
    const cd = buildContentDisposition("   ");
    assert.match(cd, /filename="report\.docx"/);
    assert.match(cd, /filename\*=UTF-8''report\.docx/);
  });

  it("strips quotes and backslashes from ASCII fallback", () => {
    const cd = buildContentDisposition('a"b\\c');
    const asciiMatch = cd.match(/filename="([^"]+)"/);
    assert.ok(asciiMatch);
    assert.equal(asciiMatch![1], "abc.docx");
  });

  it("keeps ASCII titles intact", () => {
    const cd = buildContentDisposition("report-2024");
    assert.match(cd, /filename="report-2024\.docx"/);
    assert.match(cd, /filename\*=UTF-8''report-2024\.docx/);
  });
});

describe("handleDownload", () => {
  const REQ = "req_test_0001";

  it("returns 200 with DOCX headers when status is completed", async () => {
    const buf = Buffer.from("HELLO_DOCX");
    const res = await handleDownload(
      "job-1",
      REQ,
      makeDeps({
        job: { status: "completed", outputDocxUrl: "file:///tmp/r.docx", title: "Q4报告" },
        fileBuffer: buf,
      }),
    );
    assert.equal(res.status, 200);
    assert.equal(res.headers.get("content-type"), DOCX_MIME);
    const cd = res.headers.get("content-disposition") ?? "";
    assert.match(cd, /^attachment;/);
    assert.match(cd, /filename="/);
    assert.match(cd, /filename\*=UTF-8''/);
    assert.equal(res.headers.get("x-request-id"), REQ);
    const body = Buffer.from(await res.arrayBuffer());
    assert.equal(body.toString(), "HELLO_DOCX");
  });

  it("returns 200 with DOCX headers when status is review_required", async () => {
    const buf = Buffer.from("REVIEW_DOCX");
    const res = await handleDownload(
      "job-2",
      REQ,
      makeDeps({
        job: { status: "review_required", outputDocxUrl: "file:///tmp/r.docx", title: "复核报告" },
        fileBuffer: buf,
      }),
    );
    assert.equal(res.status, 200);
    assert.equal(res.headers.get("content-type"), DOCX_MIME);
    assert.match(res.headers.get("content-disposition") ?? "", /^attachment;/);
    const body = Buffer.from(await res.arrayBuffer());
    assert.equal(body.toString(), "REVIEW_DOCX");
  });

  it("returns 404 REPORT_JOB_NOT_FOUND when job is missing", async () => {
    const res = await handleDownload("missing", REQ, makeDeps({ job: null }));
    assert.equal(res.status, 404);
    const err = await readJsonError(res);
    assert.equal(err.code, "REPORT_JOB_NOT_FOUND");
  });

  it("returns 409 REPORT_JOB_NOT_COMPLETED for queued status", async () => {
    const res = await handleDownload(
      "job-3",
      REQ,
      makeDeps({
        job: { status: "queued", outputDocxUrl: null, title: "x" },
      }),
    );
    assert.equal(res.status, 409);
    const err = await readJsonError(res);
    assert.equal(err.code, "REPORT_JOB_NOT_COMPLETED");
  });

  it("returns 409 REPORT_JOB_NOT_COMPLETED for failed status", async () => {
    const res = await handleDownload(
      "job-failed",
      REQ,
      makeDeps({
        job: { status: "failed", outputDocxUrl: "file:///tmp/r.docx", title: "x" },
      }),
    );
    assert.equal(res.status, 409);
    const err = await readJsonError(res);
    assert.equal(err.code, "REPORT_JOB_NOT_COMPLETED");
  });

  it("returns 500 ARTIFACT_MISSING when outputDocxUrl is empty even after completion", async () => {
    const res = await handleDownload(
      "job-4",
      REQ,
      makeDeps({
        job: { status: "completed", outputDocxUrl: null, title: "x" },
      }),
    );
    assert.equal(res.status, 500);
    const err = await readJsonError(res);
    assert.equal(err.code, "ARTIFACT_MISSING");
  });

  it("returns 500 ARTIFACT_MISSING for review_required without artifact", async () => {
    const res = await handleDownload(
      "job-5",
      REQ,
      makeDeps({
        job: { status: "review_required", outputDocxUrl: null, title: "x" },
      }),
    );
    assert.equal(res.status, 500);
    const err = await readJsonError(res);
    assert.equal(err.code, "ARTIFACT_MISSING");
  });

  it("returns 500 DOWNLOAD_FAILED when reading the file throws", async () => {
    const res = await handleDownload(
      "job-6",
      REQ,
      makeDeps({
        job: { status: "completed", outputDocxUrl: "file:///tmp/missing.docx", title: "x" },
        readError: new Error("ENOENT"),
      }),
    );
    assert.equal(res.status, 500);
    const err = await readJsonError(res);
    assert.equal(err.code, "DOWNLOAD_FAILED");
    assert.match(err.message, /ENOENT/);
  });
});
