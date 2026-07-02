import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { isRetryableStatus, buildRetryCreateInput } from "./retry";
import type { RetrySourceJob } from "./retry";

function makeSource(overrides?: Partial<RetrySourceJob>): RetrySourceJob {
  return {
    id: "job-source-1",
    title: "测试报告",
    themeId: "theme-1",
    productId: "product-1",
    templateVersionId: "tv-1",
    dataSourceId: "ds-1",
    region: "重庆市",
    surveyPeriod: "2025Q1",
    keyIssueQuestionRefs: ["q01", "q02"],
    serviceUnit: "某医院",
    validCount: 300,
    outputFormat: "docx",
    remark: "备注",
    createdById: "user-1",
    profileId: "kangcai-v2",
    profileVersion: "2.0",
    contentSchema: "kangcai-v2-content",
    rendererId: "kangcai-renderer",
    jobInputs: { key_issue_question_refs: ["q01", "q02"], region: "重庆市" },
    requirementsSnapshot: { profile: { id: "kangcai-v2" } },
    ...overrides,
  };
}

describe("isRetryableStatus", () => {
  it("allows failed", () => {
    assert.equal(isRetryableStatus("failed"), true);
  });

  it("allows content_failed", () => {
    assert.equal(isRetryableStatus("content_failed"), true);
  });

  it("allows template_failed", () => {
    assert.equal(isRetryableStatus("template_failed"), true);
  });

  it("rejects completed", () => {
    assert.equal(isRetryableStatus("completed"), false);
  });

  it("rejects queued", () => {
    assert.equal(isRetryableStatus("queued"), false);
  });

  it("rejects review_required", () => {
    assert.equal(isRetryableStatus("review_required"), false);
  });

  it("rejects draft", () => {
    assert.equal(isRetryableStatus("draft"), false);
  });
});

describe("buildRetryCreateInput", () => {
  it("copies business fields from source", () => {
    const source = makeSource();
    const clone = buildRetryCreateInput(source, "req-uuid-1");

    assert.equal(clone.title, "测试报告");
    assert.equal(clone.themeId, "theme-1");
    assert.equal(clone.productId, "product-1");
    assert.equal(clone.templateVersionId, "tv-1");
    assert.equal(clone.dataSourceId, "ds-1");
    assert.equal(clone.region, "重庆市");
    assert.equal(clone.surveyPeriod, "2025Q1");
    assert.deepEqual(clone.keyIssueQuestionRefs, ["q01", "q02"]);
    assert.equal(clone.serviceUnit, "某医院");
    assert.equal(clone.validCount, 300);
    assert.equal(clone.outputFormat, "docx");
    assert.equal(clone.remark, "备注");
    assert.equal(clone.createdById, "user-1");
  });

  it("copies routing fields from source", () => {
    const source = makeSource();
    const clone = buildRetryCreateInput(source, "req-uuid-1");

    assert.equal(clone.profileId, "kangcai-v2");
    assert.equal(clone.profileVersion, "2.0");
    assert.equal(clone.contentSchema, "kangcai-v2-content");
    assert.equal(clone.rendererId, "kangcai-renderer");
  });

  it("copies snapshot and inputs", () => {
    const source = makeSource();
    const clone = buildRetryCreateInput(source, "req-uuid-1");

    assert.deepEqual(clone.jobInputs, source.jobInputs);
    assert.deepEqual(clone.requirementsSnapshot, source.requirementsSnapshot);
  });

  it("sets retryOfJobId and retryRequestId", () => {
    const source = makeSource();
    const clone = buildRetryCreateInput(source, "req-uuid-1");

    assert.equal(clone.retryOfJobId, "job-source-1");
    assert.equal(clone.retryRequestId, "req-uuid-1");
  });

  it("sets status to queued", () => {
    const source = makeSource();
    const clone = buildRetryCreateInput(source, "req-uuid-1");
    assert.equal(clone.status, "queued");
  });

  it("does NOT copy error or output fields", () => {
    const source = makeSource();
    const clone = buildRetryCreateInput(source, "req-uuid-1");

    assert.equal("errorCode" in clone, false);
    assert.equal("errorMessage" in clone, false);
    assert.equal("outputDocxUrl" in clone, false);
    assert.equal("contentJsonUrl" in clone, false);
    assert.equal("diagnosticsUrl" in clone, false);
    assert.equal("startedAt" in clone, false);
    assert.equal("completedAt" in clone, false);
    assert.equal("failedAt" in clone, false);
    assert.equal("timings" in clone, false);
  });
});
