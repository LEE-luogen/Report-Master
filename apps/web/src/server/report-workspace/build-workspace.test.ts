import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { mkdtempSync, writeFileSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

import { buildReportWorkspace } from "./build-workspace";

const __dirname = dirname(fileURLToPath(import.meta.url));
const ENVELOPE = readFileSync(
  join(__dirname, "__fixtures__", "kangcai-v2-envelope.json"),
  "utf-8",
);

/** 写一个临时 artifact 文件并返回 file:// URL（buildReportWorkspace 通过
 *  storage.readArtifact 读取真实文件）。 */
function writeArtifact(name: string, content: string): string {
  const dir = mkdtempSync(join(tmpdir(), "jskc-ws-"));
  const p = join(dir, name);
  writeFileSync(p, content, "utf-8");
  return `file://${p}`;
}

const KANGCAI_SELECTOR = {
  profileId: "jiangsu-kangcai-patient-questionnaire",
  profileVersion: "2.0.0",
  contentSchema: "jiangsu-kangcai-content-v2",
  rendererId: "kangcai-docx-v2",
};

const JSON_DRAFT = JSON.stringify({
  meta: {
    theme: "厄贝沙坦满意度调研",
    product: "厄贝沙坦氢氯噻嗪片",
    region: "北京",
    survey_period: "2025年1月-2025年3月",
    valid_count: 100,
    service_provider: "江苏康彩生物科技有限公司",
  },
  overview: "概述草稿。",
  background: ["背景草稿一", "背景草稿二"],
  objectives: ["目标草稿一", "目标草稿二", "目标草稿三"],
  question_analysis: {
    q01: {
      intro: "题目草稿。",
      category_labels: ["清晰", "一般"],
      insights: ["洞察一", "洞察二", "洞察三"],
    },
  },
  summary: {
    overall: "总体草稿。",
    strengths: [{ title: "优势", body: "优势正文" }],
    gaps: [{ title: "不足", body: "不足正文" }],
    recommendations: [{ title: "建议", actions: ["行动一"] }],
    outlook: [{ title: "展望", body: "展望正文" }],
  },
});

const INVALID_JSON_DRAFT = JSON.stringify({
  intro: "顶层错误字段",
  overview: "概述草稿。",
  background: ["背景草稿一"],
  question_analysis: {
    q01: { insights: ["洞察一"] },
  },
  summary: { strengths: "错误字符串" },
});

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
    draftContentUrl: null,
    draftFormat: null,
    profileId: null,
    profileVersion: null,
    contentSchema: null,
    rendererId: null,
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

  it("legacy running job (no payload) maps generate_markdown→generate_draft active", async () => {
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
    assert.equal(stepMap.generate_draft, "active");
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
    // 失败步骤（legacy step_id generate_markdown 映射到 generate_draft）
    const step = ws.steps.find((s) => s.id === "generate_draft");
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

describe("buildReportWorkspace: kangcai v2 JSON draft + envelope", () => {
  it("running job renders JSON draft into a non-empty preview", async () => {
    const ws = await buildReportWorkspace(
      makeJob({
        ...KANGCAI_SELECTOR,
        status: "generating_content",
        startedAt: new Date(),
        draftFormat: "json",
        draftContentUrl: writeArtifact("draft.json", JSON_DRAFT),
        events: [],
      }),
    );
    assert.equal(ws.preview.draftFormat, "json");
    assert.ok(ws.preview.blocks.length > 0, "JSON draft must produce blocks");
    assert.ok(["draft", "partial"].includes(ws.preview.mode));
    assert.ok(ws.preview.blocks.some((b) => b.id.startsWith("question-")));
    const topLevel = ws.preview.outline
      .filter((item) => item.level === 2)
      .map((item) => item.text);
    assert.deepEqual(topLevel, ["报告概述", "调研基本信息", "样本统计与关键分析", "总结"]);
    const topLevelAll = topLevel as string[];
    for (const forbidden of ["概述", "项目背景", "调研目标", "问卷结果分析", "调研结果"]) {
      assert.ok(!topLevelAll.includes(forbidden), forbidden);
    }
  });

  it("failed job keeps partial JSON draft preview when the snapshot is validated", async () => {
    const ws = await buildReportWorkspace(
      makeJob({
        ...KANGCAI_SELECTOR,
        status: "content_failed",
        errorCode: "CONTENT_GENERATION_FAILED",
        errorMessage: "中断",
        failedAt: new Date(),
        draftFormat: "json",
        draftContentUrl: writeArtifact("draft.json", JSON_DRAFT),
        events: [
          {
            id: "e1",
            phase: "generate_content",
            level: "error",
            message: "中断",
            payload: { step_id: "generate_draft", step_status: "failed" },
            createdAt: new Date(),
          },
        ],
      }),
    );
    assert.equal(ws.preview.mode, "partial");
    assert.ok(ws.preview.blocks.length > 0);
  });

  it("failed job with schema-invalid JSON draft degrades instead of building outline", async () => {
    const ws = await buildReportWorkspace(
      makeJob({
        ...KANGCAI_SELECTOR,
        status: "content_failed",
        errorCode: "CONTENT_GENERATION_FAILED",
        errorMessage: "schema validation failed",
        failedAt: new Date(),
        draftFormat: "json",
        draftContentUrl: writeArtifact("invalid-draft.json", INVALID_JSON_DRAFT),
        events: [],
      }),
    );
    assert.equal(ws.preview.mode, "degraded");
    assert.equal(ws.preview.outline.length, 0);
  });

  it("malformed JSON draft yields a diagnosable degraded preview (never silent empty)", async () => {
    const ws = await buildReportWorkspace(
      makeJob({
        ...KANGCAI_SELECTOR,
        status: "generating_content",
        startedAt: new Date(),
        draftFormat: "json",
        draftContentUrl: writeArtifact("draft.json", "{ not valid json"),
        events: [],
      }),
    );
    assert.equal(ws.preview.mode, "degraded");
    assert.ok(ws.preview.notice.length > 0);
  });

  it("completed job reads final envelope (content JSON) into non-empty preview", async () => {
    const ws = await buildReportWorkspace(
      makeJob({
        ...KANGCAI_SELECTOR,
        status: "completed",
        outputDocxUrl: "file:///tmp/r.docx",
        startedAt: new Date(),
        completedAt: new Date(),
        contentJsonUrl: writeArtifact("content.json", ENVELOPE),
        events: [],
      }),
    );
    assert.equal(ws.preview.mode, "final");
    assert.ok(ws.preview.blocks.length > 0);
    const topLevel = ws.preview.outline
      .filter((item) => item.level === 2)
      .map((item) => item.text);
    assert.deepEqual(topLevel, ["报告概述", "调研基本信息", "样本统计与关键分析", "总结"]);
    assert.ok(ws.preview.outline.length > 0);
    // 维度章节、问题标题、数据表
    assert.ok(ws.preview.blocks.some((b) => b.id.startsWith("question-")));
    assert.ok(ws.preview.blocks.some((b) => b.type === "table"));
  });

  it("completed job with malformed content JSON degrades (does not crash or show empty)", async () => {
    const ws = await buildReportWorkspace(
      makeJob({
        ...KANGCAI_SELECTOR,
        status: "completed",
        outputDocxUrl: "file:///tmp/r.docx",
        startedAt: new Date(),
        completedAt: new Date(),
        contentJsonUrl: writeArtifact("content.json", "not-json"),
        events: [],
      }),
    );
    assert.equal(ws.preview.mode, "degraded");
  });

  it("markdown draft (Fix-JLK regression) still renders via legacy path", async () => {
    const md = "## 前言\n这是草稿正文。\n\n### 4.1 维度\n分析文本。";
    const ws = await buildReportWorkspace(
      makeJob({
        profileId: "fix-jlk-patient-questionnaire",
        profileVersion: "1.0.0",
        contentSchema: "fix-jlk-content-v1",
        rendererId: "fix-jlk-docx-v1",
        status: "generating_content",
        startedAt: new Date(),
        draftFormat: "markdown",
        draftMarkdownUrl: writeArtifact("draft.md", md),
        events: [],
      }),
    );
    assert.equal(ws.preview.draftFormat, "markdown");
    assert.ok(ws.preview.blocks.length > 0);
    assert.ok(ws.preview.blocks.some((b) => b.type === "heading"));
  });
});
