import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

import { selectPreviewBuilder } from "./preview-builders";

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
    assert.ok(ids.includes("section-background"));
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
    meta: { theme: "厄贝沙坦满意度调研" },
    overview: "本次调研概述草稿。",
    background: ["背景草稿一", "背景草稿二"],
    objectives: ["目标草稿"],
    question_analysis: {
      q01: {
        intro: "本题草稿引言。",
        insights: ["洞察草稿一", "洞察草稿二"],
      },
      q02: { intro: "第二题草稿。", insights: ["洞察"] },
    },
    summary: { overall: "总体草稿评价。" },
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
});
