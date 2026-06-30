import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { buildTimeline, isRunningStatus } from "./timeline";

function ev(
  phase: string,
  level: "info" | "warning" | "error",
  message: string,
  payload?: Record<string, unknown>,
  createdAt: Date = new Date("2026-01-01T00:00:00Z"),
) {
  return {
    id: `${phase}-${level}-${Math.random()}`,
    phase,
    level,
    message,
    payload: payload ?? null,
    createdAt,
  };
}

describe("buildTimeline", () => {
  it("queued: wait is active, all others pending", () => {
    const steps = buildTimeline(
      { status: "queued", startedAt: null, completedAt: null, failedAt: null },
      [],
    );
    assert.equal(steps[0].id, "wait");
    assert.equal(steps[0].status, "active");
    for (let i = 1; i < steps.length; i++) {
      assert.equal(steps[i].status, "pending");
    }
  });

  it("legacy parsing job: parse_source active without new payload", () => {
    const steps = buildTimeline(
      {
        status: "parsing",
        startedAt: new Date(),
        completedAt: null,
        failedAt: null,
      },
      [ev("parse_source", "info", "开始解析数据源")],
    );
    const findStep = (id: string) => steps.find((s) => s.id === id)!;
    assert.equal(findStep("wait").status, "completed");
    assert.equal(findStep("parse_source").status, "active");
    assert.equal(findStep("generate_draft").status, "pending");
  });

  it("legacy generating_content puts generate_draft active (generate_markdown phase alias)", () => {
    const steps = buildTimeline(
      {
        status: "generating_content",
        startedAt: new Date(),
        completedAt: null,
        failedAt: null,
      },
      [
        ev("parse_source", "info", "解析完成"),
        ev("generate_markdown", "info", "调用 AI"),
      ],
    );
    const m = (id: string) => steps.find((s) => s.id === id)!;
    assert.equal(m("parse_source").status, "completed");
    assert.equal(m("generate_draft").status, "active");
    assert.equal(m("generate_structured").status, "pending");
  });

  it("new event payload step_status=completed marks step completed", () => {
    const steps = buildTimeline(
      {
        status: "generating_content",
        startedAt: new Date(),
        completedAt: null,
        failedAt: null,
      },
      [
        ev("generate_draft", "info", "AI 草稿生成中", {
          step_id: "generate_draft",
          step_status: "started",
          display_message: "AI 草稿生成中",
        }),
        ev("generate_draft", "info", "草稿就绪", {
          step_id: "generate_draft",
          step_status: "completed",
        }),
      ],
    );
    const m = (id: string) => steps.find((s) => s.id === id)!;
    assert.equal(m("generate_draft").status, "completed");
    assert.equal(m("generate_draft").message, "AI 草稿生成中");
  });

  it("completed status marks all steps complete", () => {
    const steps = buildTimeline(
      {
        status: "completed",
        startedAt: new Date(),
        completedAt: new Date(),
        failedAt: null,
      },
      [],
    );
    for (const s of steps) {
      assert.equal(s.status, "completed");
    }
  });

  it("review_required marks final step as warning", () => {
    const steps = buildTimeline(
      {
        status: "review_required",
        startedAt: new Date(),
        completedAt: new Date(),
        failedAt: null,
      },
      [],
    );
    const last = steps[steps.length - 1];
    assert.equal(last.status, "warning");
  });

  it("content_failed: generate_draft failed (legacy generate_markdown step_id), downstream pending", () => {
    const steps = buildTimeline(
      {
        status: "content_failed",
        startedAt: new Date(),
        completedAt: null,
        failedAt: new Date(),
      },
      [
        ev("parse_source", "info", "解析完成"),
        ev("generate_content", "error", "AI 调用失败", {
          step_id: "generate_markdown",
          step_status: "failed",
        }),
      ],
    );
    const m = (id: string) => steps.find((s) => s.id === id)!;
    assert.equal(m("parse_source").status, "completed");
    assert.equal(m("generate_draft").status, "failed");
    assert.equal(m("generate_structured").status, "pending");
    assert.equal(m("render_template").status, "pending");
  });

  it("template_failed: render_template failed, generate_structured kept", () => {
    const steps = buildTimeline(
      {
        status: "template_failed",
        startedAt: new Date(),
        completedAt: null,
        failedAt: new Date(),
      },
      [
        ev("parse_source", "info", "解析完成"),
        ev("generate_content", "info", "内容生成完成"),
        ev("render_template", "error", "模板渲染失败"),
      ],
    );
    const m = (id: string) => steps.find((s) => s.id === id)!;
    assert.equal(m("generate_structured").status, "completed");
    assert.equal(m("render_template").status, "failed");
    assert.equal(m("complete").status, "pending");
  });

  it("isRunningStatus distinguishes terminal vs running", () => {
    assert.equal(isRunningStatus("queued"), true);
    assert.equal(isRunningStatus("parsing"), true);
    assert.equal(isRunningStatus("generating_content"), true);
    assert.equal(isRunningStatus("completed"), false);
    assert.equal(isRunningStatus("review_required"), false);
    assert.equal(isRunningStatus("content_failed"), false);
  });
});
