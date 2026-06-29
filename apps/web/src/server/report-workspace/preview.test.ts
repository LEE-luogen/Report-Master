import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  buildDraftPreview,
  buildFinalPreview,
  resolveReviewAnchor,
} from "./preview";
import type { PreviewBlock } from "./types";

const sample = {
  contract_version: "content-v1",
  meta: {
    report_title: "测试报告",
    product: "X",
    region: "北京",
    survey_period: "2025",
    survey_period_display: "2025",
    sample_size: 100,
  },
  sections: {
    preface: { content: ["前言段一", "前言段二"] },
    project_background: { content: ["背景一", "背景二"] },
    result_analysis: {
      intro: "本次调查",
      overview_charts: [],
      dimensions: [
        {
          section_number: "4.1",
          title: "认知获取渠道",
          intro: "",
          items: [
            {
              question_ref: "q01",
              subtitle: "初次知晓药品的途径",
              question: "1.您…？",
              table: {
                columns: ["选项", "人数", "占比"],
                rows: [
                  ["医生推荐", 329, "33.95%"],
                  ["病友分享", 281, "29.00%"],
                ],
              },
              analysis: "分析文本。",
            },
          ],
        },
      ],
    },
    summary: {
      key_issue_analysis: ["5.1 段一", "5.1 段二"],
      overall_analysis: ["总结一", "总结二", "总结三"],
      recommendations: ["建议一", "建议二", "建议三"],
    },
  },
  quality: { status: "passed", errors: [], warnings: [] },
};

describe("buildFinalPreview", () => {
  it("emits stable anchors for sections, dimensions and questions", () => {
    const preview = buildFinalPreview(sample);
    const ids = preview.blocks.map((b) => b.id);
    assert.ok(ids.includes("section-preface"));
    assert.ok(ids.includes("section-project-background"));
    assert.ok(ids.includes("section-4.1"));
    assert.ok(ids.includes("question-q01"));
    assert.ok(ids.includes("paragraph-4.1-0-0"));
    assert.ok(ids.includes("section-5.1"));
    assert.ok(ids.includes("section-5.2"));
    assert.ok(ids.includes("section-5.3"));
    assert.equal(preview.mode, "final");
    assert.ok(preview.outline.length > 0);
  });

  it("emits paragraphs for preface/background/intro content", () => {
    const preview = buildFinalPreview(sample);
    const paragraphIds = preview.blocks
      .filter((b: PreviewBlock) => b.type === "paragraph")
      .map((b: PreviewBlock) => b.id);
    assert.ok(paragraphIds.includes("paragraph-preface-0"));
    assert.ok(paragraphIds.includes("paragraph-project-background-1"));
    assert.ok(paragraphIds.includes("paragraph-result-analysis-intro"));
    assert.ok(paragraphIds.includes("paragraph-5.1-0"));
  });

  it("emits table block for question table", () => {
    const preview = buildFinalPreview(sample);
    const table = preview.blocks.find((b: PreviewBlock) => b.type === "table");
    assert.ok(table);
    if (table.type !== "table") throw new Error("unreachable");
    assert.deepEqual(table.columns, ["选项", "人数", "占比"]);
    assert.equal(table.rows.length, 2);
  });

  it("returns empty when content is malformed", () => {
    const preview = buildFinalPreview({});
    assert.equal(preview.mode, "empty");
    assert.equal(preview.blocks.length, 0);
  });
});

describe("buildDraftPreview", () => {
  it("ignores YAML front matter and emits headings + paragraphs", () => {
    const md = `---
product: X
---

## 前言
这是第一段。

### 4.1 认知获取渠道
这是分析文本。`;
    const preview = buildDraftPreview(md, "draft");
    assert.equal(preview.mode, "draft");
    const headings = preview.blocks.filter((b) => b.type === "heading");
    assert.equal(headings.length, 2);
    assert.equal(headings[0].text, "前言");
    assert.equal(headings[1].text, "4.1 认知获取渠道");
    const paragraphs = preview.blocks.filter((b) => b.type === "paragraph");
    assert.equal(paragraphs.length, 2);
  });

  it("handles empty markdown without crashing", () => {
    const preview = buildDraftPreview("", "draft");
    assert.equal(preview.blocks.length, 0);
  });

  it("partial mode keeps draftMarkdown payload", () => {
    const preview = buildDraftPreview("## 部分草稿", "partial");
    assert.equal(preview.mode, "partial");
    assert.equal(preview.draftMarkdown, "## 部分草稿");
  });
});

describe("resolveReviewAnchor", () => {
  const ids = new Set([
    "section-4.1",
    "question-q01",
    "paragraph-4.1-0-0",
    "section-5.3",
  ]);
  it("prefers paragraph_id over question_ref and section_number", () => {
    const anchor = resolveReviewAnchor(
      {
        paragraphId: "paragraph-4.1-0-0",
        questionRef: "q01",
        sectionNumber: "4.1",
      },
      ids,
    );
    assert.equal(anchor, "paragraph-4.1-0-0");
  });
  it("falls back to question_ref when paragraph not found", () => {
    const anchor = resolveReviewAnchor(
      {
        paragraphId: "paragraph-nonexistent",
        questionRef: "q01",
        sectionNumber: "4.1",
      },
      ids,
    );
    assert.equal(anchor, "question-q01");
  });
  it("falls back to section_number when nothing else matches", () => {
    const anchor = resolveReviewAnchor(
      {
        paragraphId: null,
        questionRef: null,
        sectionNumber: "4.1",
      },
      ids,
    );
    assert.equal(anchor, "section-4.1");
  });
  it("returns null when no anchor matches", () => {
    const anchor = resolveReviewAnchor(
      { paragraphId: null, questionRef: null, sectionNumber: "9.9" },
      ids,
    );
    assert.equal(anchor, null);
  });
});
