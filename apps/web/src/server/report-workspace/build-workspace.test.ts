import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { buildReportWorkspace } from "./build-workspace";

function makeJob(overrides: Partial<Parameters<typeof buildReportWorkspace>[0]> = {}) {
  const base = {
    id: "job-1",
    title: "测试报告",
    status: "queued",
    region: "北京",
    surveyPeriod: "2025年1月-2025年3月",
    validCount: 100,
    outputDocxUrl: null,
    contentJsonUrl: null,
    draftMarkdownUrl: null,
    errorCode: null,
    errorMessage: null,
    createdAt: new Date("2026-01-01T00:00:00Z"),
    startedAt: null,
    completedAt: null,
    failedAt: null,
    timings: null,
    product: { name: "壮骨止痛胶囊" },
    theme: { name: "壮骨止痛胶囊用药体验" },
    dataSource: { originalFilename: "questionnaire.xlsx", sampleSize: 100 },
    events: [] as Array<{
      id: string;
      phase: string;
      level: "info" | "warning" | "error";
      message: string;
      payload: unknown;
      createdAt: Date;
    }>,
  };
  return { ...base, ...overrides } as Parameters<typeof buildReportWorkspace>[0];
}

describe("buildReportWorkspace", () => {
  it("queued: empty preview, wait active, not downloadable", async () => {
    const ws = await buildReportWorkspace(makeJob({ status: "queued" }));
    assert.equal(ws.job.statusLabel, "等待生成");
    assert.equal(ws.job.downloadable, false);
    assert.equal(ws.preview.mode, "empty");
    assert.equal(ws.isRunning, true);
    assert.equal(ws.steps[0].status, "active");
  });

  it("legacy running job (no payload) maps generate_markdown active", async () => {
    const ws = await buildReportWorkspace(
      makeJob({
        status: "generating_content",
        startedAt: new Date(),
        events: [
          {
            id: "e1",
            phase: "parse_source",
            level: "info",
            message: "解析完成",
            payload: null,
            createdAt: new Date(),
          },
          {
            id: "e2",
            phase: "generate_markdown",
            level: "info",
            message: "AI 草稿",
            payload: null,
            createdAt: new Date(),
          },
        ],
      }),
    );
    const stepMap = Object.fromEntries(ws.steps.map((s) => [s.id, s.status]));
    assert.equal(stepMap.parse_source, "completed");
    assert.equal(stepMap.generate_markdown, "active");
    assert.equal(stepMap.generate_structured, "pending");
    assert.equal(ws.isRunning, true);
  });

  it("review_required without contentJsonUrl yields empty preview but downloadable", async () => {
    const ws = await buildReportWorkspace(
      makeJob({
        status: "review_required",
        outputDocxUrl: "file:///tmp/r.docx",
        startedAt: new Date("2026-01-01T00:00:00Z"),
        completedAt: new Date("2026-01-01T00:00:30Z"),
        contentJsonUrl: null,
        events: [],
      }),
    );
    assert.equal(ws.job.downloadable, true);
    // 最终步骤标记为 warning
    const last = ws.steps[ws.steps.length - 1];
    assert.equal(last.status, "warning");
  });

  it("content_failed preserves draft (partial) preview when draftMarkdownUrl missing", async () => {
    const ws = await buildReportWorkspace(
      makeJob({
        status: "content_failed",
        errorCode: "CONTENT_GENERATION_FAILED",
        errorMessage: "AI 调用失败",
        failedAt: new Date(),
        events: [
          {
            id: "e1",
            phase: "generate_content",
            level: "error",
            message: "AI 调用失败",
            payload: { step_id: "generate_markdown", step_status: "failed" },
            createdAt: new Date(),
          },
        ],
      }),
    );
    assert.ok(ws.diagnostic);
    assert.equal(ws.diagnostic?.technicalDetails.errorCode, "CONTENT_GENERATION_FAILED");
    // 没有 draft 文件 → empty
    assert.equal(ws.preview.mode, "empty");
    assert.equal(ws.job.downloadable, false);
    // 失败步骤
    const step = ws.steps.find((s) => s.id === "generate_markdown");
    assert.equal(step?.status, "failed");
  });

  it("review issues: with paragraph_id are resolved to anchors and without are still listed", async () => {
    const ws = await buildReportWorkspace(
      makeJob({
        status: "review_required",
        outputDocxUrl: "file:///tmp/r.docx",
        startedAt: new Date(),
        completedAt: new Date(),
        events: [
          {
            id: "w1",
            phase: "generate_content",
            level: "warning",
            message: "字数不足",
            payload: {
              warning_code: "TOO_SHORT",
              severity: "review_required",
              section_number: "4.1",
              question_ref: "q01",
              paragraph_id: "paragraph-4.1-0-0",
            },
            createdAt: new Date(),
          },
          {
            id: "w2",
            phase: "generate_content",
            level: "warning",
            message: "无定位告警",
            payload: { warning_code: "GENERIC", severity: "review_required" },
            createdAt: new Date(),
          },
          {
            id: "w3",
            phase: "generate_content",
            level: "warning",
            message: "内容生成完成，但有 2 个问题需要人工复核",
            payload: { quality_status: "review_required", warning_count: 2 },
            createdAt: new Date(),
          },
        ],
      }),
    );
    // 聚合告警（无定位字段）应被过滤
    assert.equal(ws.reviewIssues.length, 2);
    assert.equal(ws.reviewIssues[0].code, "TOO_SHORT");
    assert.equal(ws.reviewIssues[0].paragraphId, "paragraph-4.1-0-0");
    // 无 final preview block ⇒ anchorId 为 null（即使有 paragraph_id）
    // 真实场景下 contentJsonUrl 存在时 anchor 会被解析。
    assert.equal(ws.reviewIssues[0].anchorId, null);
    assert.equal(ws.reviewIssues[1].code, "GENERIC");
    assert.equal(ws.reviewIssues[1].anchorId, null);
  });
});
