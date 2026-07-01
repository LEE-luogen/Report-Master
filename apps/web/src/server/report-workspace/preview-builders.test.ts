import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

import {
  kangcaiPresentationContract,
  selectPreviewBuilder,
} from "./preview-builders";

const __dirname = dirname(fileURLToPath(import.meta.url));
const envelope = JSON.parse(
  readFileSync(join(__dirname, "__fixtures__", "kangcai-v2-envelope.json"), "utf-8"),
);

describe("selectPreviewBuilder", () => {
  it("selects kangcai v2 by profile_id + version", () => {
    const b = selectPreviewBuilder({
      profileId: "jiangsu-kangcai-patient-questionnaire",
      profileVersion: "2.0.0",
    });
    assert.ok(b);
  });

  it("selects kangcai v2 by content_schema fallback", () => {
    const b = selectPreviewBuilder({
      contentSchema: "jiangsu-kangcai-content-v2",
    });
    assert.ok(b);
  });

  it("selects kangcai v2 by profile_id fallback (no version)", () => {
    const b = selectPreviewBuilder({
      profileId: "jiangsu-kangcai-patient-questionnaire",
    });
    assert.ok(b);
  });

  it("returns null for unknown profile", () => {
    const b = selectPreviewBuilder({ profileId: "unknown-profile" });
    assert.equal(b, null);
  });
});

describe("kangcai v2 PreviewBuilder.finalFromContent", () => {
  const builder = selectPreviewBuilder({
    profileId: "jiangsu-kangcai-patient-questionnaire",
    profileVersion: "2.0.0",
  })!;

  it("produces a non-empty outline and blocks from a real envelope", () => {
    const preview = builder.finalFromContent(envelope);
    assert.ok(preview);
    assert.equal(preview!.mode, "final");
    assert.ok(preview!.blocks.length > 0, "blocks must be non-empty");
    assert.ok(preview!.outline.length > 0, "outline must be non-empty");
  });

  it("uses the runtime four-section presentation contract for final preview", () => {
    const preview = builder.finalFromContent(envelope)!;
    const topLevel = preview.outline
      .filter((item) => item.level === 2)
      .map((item) => item.text);
    assert.deepEqual(topLevel, kangcaiPresentationContract.topLevelSections);
    const topLevelAll = topLevel as string[];
    for (const forbidden of ["概述", "项目背景", "调研目标", "问卷结果分析", "调研结果"]) {
      assert.ok(!topLevelAll.includes(forbidden), forbidden);
    }
  });

  it("renders title, overview/background, dimensions, question titles, tables, analysis and summary", () => {
    const preview = builder.finalFromContent(envelope)!;
    const ids = preview.blocks.map((b) => b.id);
    const texts = preview.blocks
      .filter((b) => b.type === "heading" || b.type === "paragraph")
      .map((b) => ("text" in b ? b.text : ""));

    // 报告标题
    assert.ok(ids.includes("section-title"));
    // 概述 / 背景
    assert.ok(ids.includes("section-overview"));
    assert.ok(ids.includes("section-basic-info"));
    // 维度章节（4.1）
    assert.ok(ids.some((id) => id.startsWith("section-4.")));
    // 问题标题（question-<ref>）
    assert.ok(ids.some((id) => id.startsWith("question-")));
    // 数据表
    assert.ok(preview.blocks.some((b) => b.type === "table"));
    // 总结与建议
    assert.ok(ids.includes("section-summary"));
    assert.ok(texts.some((t) => t.length > 0));
  });

  it("table blocks carry the kangcai 4-column header", () => {
    const preview = builder.finalFromContent(envelope)!;
    const table = preview.blocks.find((b) => b.type === "table");
    assert.ok(table);
    if (table && table.type === "table") {
      assert.deepEqual(table.columns, ["分类", "评价标准", "患者人数", "占比"]);
      assert.ok(table.rows.length > 0);
    }
  });

  it("returns null for a non-envelope object (no content key)", () => {
    const preview = builder.finalFromContent({ foo: "bar" });
    assert.equal(preview, null);
  });
});

describe("kangcai v2 PreviewBuilder.draftFromJson", () => {
  const builder = selectPreviewBuilder({
    contentSchema: "jiangsu-kangcai-content-v2",
  })!;

  const draft = {
    meta: {
      theme: "厄贝沙坦满意度调研",
      product: "厄贝沙坦氢氯噻嗪片",
      region: "江苏省",
      survey_period: "2026.04.01-04.30",
      valid_count: 100,
      service_provider: "江苏康彩生物科技有限公司",
    },
    overview: "本次调研概述草稿。",
    background: ["背景草稿一", "背景草稿二"],
    objectives: ["目标草稿一", "目标草稿二", "目标草稿三"],
    question_analysis: {
      q01: {
        intro: "本题草稿引言。",
        category_labels: ["清晰", "一般"],
        insights: ["洞察草稿一", "洞察草稿二", "洞察草稿三"],
      },
      q02: {
        intro: "第二题草稿。",
        category_labels: ["满意", "一般"],
        insights: ["洞察一", "洞察二", "洞察三"],
      },
    },
    summary: {
      overall: "总体草稿评价。",
      strengths: [{ title: "优势", body: "优势正文" }],
      gaps: [{ title: "不足", body: "不足正文" }],
      recommendations: [{ title: "建议", actions: ["行动一"] }],
      outlook: [{ title: "展望", body: "展望正文" }],
    },
  };

  it("renders a running JSON draft into non-empty blocks", () => {
    const preview = builder.draftFromJson(draft, "draft");
    assert.ok(preview);
    assert.equal(preview!.mode, "draft");
    assert.equal(preview!.draftFormat, "json");
    const ids = preview!.blocks.map((b) => b.id);
    assert.ok(ids.includes("section-title"));
    assert.ok(ids.includes("section-overview"));
    assert.ok(ids.some((id) => id.startsWith("question-")));
    const topLevel = preview!.outline
      .filter((item) => item.level === 2)
      .map((item) => item.text);
    assert.deepEqual(topLevel, kangcaiPresentationContract.topLevelSections);
    assert.ok(ids.includes("paragraph-background-0"));
    assert.ok(ids.includes("paragraph-objectives-0"));
    assert.ok(ids.includes("section-5.2"));
    assert.ok(ids.includes("section-5.3"));
    assert.ok(ids.includes("section-5.4"));
    assert.ok(ids.includes("section-5.5"));
  });

  it("partial mode keeps a partial notice", () => {
    const preview = builder.draftFromJson(draft, "partial");
    assert.ok(preview);
    assert.equal(preview!.mode, "partial");
  });

  it("returns null for an unrelated object", () => {
    const preview = builder.draftFromJson({ unrelated: true }, "draft");
    assert.equal(preview, null);
  });

  it("returns null for schema-invalid JSON with top-level intro", () => {
    const preview = builder.draftFromJson({ ...draft, intro: "错误字段" }, "partial");
    assert.equal(preview, null);
  });
});
