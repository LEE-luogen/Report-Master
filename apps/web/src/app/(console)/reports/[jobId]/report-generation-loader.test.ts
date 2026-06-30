import assert from "node:assert/strict";
import { describe, it } from "node:test";

import type { WorkbenchTimelineStep, WorkbenchStepId, WorkbenchStepStatus } from "@/server/report-workspace/types";

import { __loaderInternals } from "./report-generation-loader";

const { getVisibleCount, getFilledCount, getActiveStepId } = __loaderInternals;

function step(
  id: WorkbenchStepId,
  status: WorkbenchStepStatus,
  order = 0,
): WorkbenchTimelineStep {
  return {
    id,
    order,
    name: id,
    description: "",
    status,
    startedAt: null,
    completedAt: null,
    message: null,
  };
}

describe("ReportGenerationLoader: getActiveStepId", () => {
  it("returns the first active step", () => {
    const steps = [
      step("wait", "completed", 1),
      step("parse_source", "active", 2),
      step("generate_markdown", "pending", 3),
    ];
    assert.equal(getActiveStepId(steps), "parse_source");
  });

  it("queued (only wait active) maps to wait", () => {
    const steps = [
      step("wait", "active", 1),
      step("parse_source", "pending", 2),
      step("generate_markdown", "pending", 3),
    ];
    assert.equal(getActiveStepId(steps), "wait");
  });

  it("keeps generate_markdown active when md is completed but structured pending", () => {
    const steps = [
      step("wait", "completed", 1),
      step("parse_source", "completed", 2),
      step("generate_markdown", "completed", 3),
      step("generate_structured", "pending", 4),
    ];
    assert.equal(getActiveStepId(steps), "generate_markdown");
  });

  it("returns null when nothing is active and md is not finished", () => {
    const steps = [
      step("wait", "pending", 1),
      step("parse_source", "pending", 2),
      step("generate_markdown", "pending", 3),
    ];
    assert.equal(getActiveStepId(steps), null);
  });

  it("returns null when generate_structured already completed (loader hides)", () => {
    const steps = [
      step("wait", "completed", 1),
      step("parse_source", "completed", 2),
      step("generate_markdown", "completed", 3),
      step("generate_structured", "completed", 4),
    ];
    assert.equal(getActiveStepId(steps), null);
  });
});

describe("ReportGenerationLoader: getVisibleCount / getFilledCount", () => {
  it("queued (wait) shows 1 section, none filled", () => {
    assert.equal(getVisibleCount("wait"), 1);
    assert.equal(getFilledCount("wait"), 0);
  });

  it("parsing shows 2 sections with first filled", () => {
    assert.equal(getVisibleCount("parse_source"), 2);
    assert.equal(getFilledCount("parse_source"), 1);
  });

  it("generating shows 4 sections with first three filled", () => {
    assert.equal(getVisibleCount("generate_markdown"), 4);
    assert.equal(getFilledCount("generate_markdown"), 3);
  });

  it("null active step shows nothing", () => {
    assert.equal(getVisibleCount(null), 0);
    assert.equal(getFilledCount(null), 0);
  });

  it("unrelated steps (e.g. render_template, complete) show nothing", () => {
    assert.equal(getVisibleCount("render_template"), 0);
    assert.equal(getFilledCount("render_template"), 0);
    assert.equal(getVisibleCount("complete"), 0);
    assert.equal(getFilledCount("complete"), 0);
  });
});

describe("ReportGenerationLoader: scenario coverage", () => {
  it("queued state advances 0 → 1 visible as wait becomes active", () => {
    const before: WorkbenchTimelineStep[] = [
      step("wait", "pending", 1),
    ];
    const after: WorkbenchTimelineStep[] = [
      step("wait", "active", 1),
    ];
    assert.equal(getVisibleCount(getActiveStepId(before)), 0);
    assert.equal(getVisibleCount(getActiveStepId(after)), 1);
  });

  it("parsing increments filled count to 1", () => {
    const steps = [
      step("wait", "completed", 1),
      step("parse_source", "active", 2),
    ];
    const active = getActiveStepId(steps);
    assert.equal(active, "parse_source");
    assert.equal(getVisibleCount(active), 2);
    assert.equal(getFilledCount(active), 1);
  });

  it("generating_content fills three of four visible sections", () => {
    const steps = [
      step("wait", "completed", 1),
      step("parse_source", "completed", 2),
      step("generate_markdown", "active", 3),
    ];
    const active = getActiveStepId(steps);
    assert.equal(active, "generate_markdown");
    assert.equal(getVisibleCount(active), 4);
    assert.equal(getFilledCount(active), 3);
  });
});
