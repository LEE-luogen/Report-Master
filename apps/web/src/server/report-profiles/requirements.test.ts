import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { buildRequirements } from "./requirements";
import { validateDynamicInputs } from "./input-validation";
import type { TemplateCapability } from "./types";

/**
 * Capability shape mirrors what seed.ts writes into TemplateVersion.capability
 * for the two real profiles. Tests must keep the same `required:false +
 * max_items:0` declaration for kangcai so the server-side validation that
 * rejects key_issue_question_refs submissions stays intact.
 */
const fixJlkCapability: TemplateCapability = {
  template_id: "tpl-fix-jlk",
  template_version: "1.0.0",
  accepts: {
    profile_id: "fix-jlk-patient-questionnaire",
    profile_version_range: ">=1.0.0,<2.0.0",
    content_schema: "fix-jlk-content-v1",
  },
  renderer_id: "fix-jlk-renderer-v1",
  input_requirements: [
    {
      key: "key_issue_question_refs",
      type: "question_refs",
      required: true,
      min_items: 2,
      max_items: 2,
    },
  ],
};

const kangcaiCapability: TemplateCapability = {
  template_id: "tpl-kangcai",
  template_version: "1.0.0",
  accepts: {
    profile_id: "jiangsu-kangcai-patient-questionnaire",
    profile_version_range: ">=1.0.0,<2.0.0",
    content_schema: "jiangsu-kangcai-content-v1",
  },
  renderer_id: "jiangsu-kangcai-renderer-v1",
  input_requirements: [
    {
      key: "key_issue_question_refs",
      type: "question_refs",
      required: false,
      min_items: 0,
      max_items: 0,
    },
  ],
};

describe("buildRequirements", () => {
  it("Fix-JLK 暴露重点问题步骤且限制为恰好 2 道", () => {
    const result = buildRequirements("tv-fix-jlk", fixJlkCapability);
    assert.equal(result.ok, true);
    if (!result.ok) return;
    assert.equal(result.requirements.optional_steps.length, 1);
    const step = result.requirements.optional_steps[0];
    assert.equal(step.key, "key_issue_question_refs");
    assert.equal(step.component, "question-selector");
    assert.equal(step.required, true);
    assert.equal(step.min_items, 2);
    assert.equal(step.max_items, 2);
  });

  it("江苏康彩 optional_steps 必须为空（required:false && max_items:0 视为禁用声明）", () => {
    const result = buildRequirements("tv-kangcai", kangcaiCapability);
    assert.equal(result.ok, true);
    if (!result.ok) return;
    assert.deepEqual(result.requirements.optional_steps, []);
  });

  it("required:false 且未设置 max_items 的常规可选输入不会被隐藏", () => {
    const capability: TemplateCapability = {
      ...kangcaiCapability,
      input_requirements: [
        {
          key: "key_issue_question_refs",
          type: "question_refs",
          required: false,
          // 故意不设置 max_items / min_items：这是「正常可选输入」，
          // 不属于禁用声明，必须出现在 optional_steps 中。
        },
      ],
    };
    const result = buildRequirements("tv-kangcai-opt", capability);
    assert.equal(result.ok, true);
    if (!result.ok) return;
    assert.equal(result.requirements.optional_steps.length, 1);
    assert.equal(result.requirements.optional_steps[0].required, false);
  });
});

describe("validateDynamicInputs (康彩禁用声明仍然生效)", () => {
  it("康彩 capability 仍可拒绝重点问题字段提交", () => {
    const errors = validateDynamicInputs(
      { key_issue_question_refs: ["Q1", "Q2"] },
      kangcaiCapability.input_requirements!
    );
    assert.ok(errors.length > 0, "expect server-side rejection");
    assert.ok(
      errors.some((e) => e.path === "inputs.key_issue_question_refs"),
      "expected rejection on inputs.key_issue_question_refs"
    );
  });
});
