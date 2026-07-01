import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { validateDynamicInputs } from "./input-validation";
import type { InputRequirement } from "./types";

describe("validateDynamicInputs integer valid_count", () => {
  const requirements: InputRequirement[] = [
    {
      key: "valid_count",
      type: "integer",
      required: true,
      minimum: 1,
    },
  ];

  it("rejects empty value", () => {
    const errors = validateDynamicInputs({ valid_count: undefined }, requirements);
    assert.ok(errors.length > 0);
    assert.ok(errors.some((e) => e.path === "inputs.valid_count"));
  });

  it("rejects zero", () => {
    const errors = validateDynamicInputs({ valid_count: 0 }, requirements);
    assert.ok(errors.length > 0);
    assert.ok(errors.some((e) => e.path === "inputs.valid_count"));
  });

  it("rejects negative number", () => {
    const errors = validateDynamicInputs({ valid_count: -5 }, requirements);
    assert.ok(errors.length > 0);
    assert.ok(errors.some((e) => e.path === "inputs.valid_count"));
  });

  it("rejects decimal number", () => {
    const errors = validateDynamicInputs({ valid_count: 1.5 }, requirements);
    assert.ok(errors.length > 0);
    assert.ok(errors.some((e) => e.path === "inputs.valid_count"));
  });

  it("rejects string", () => {
    const errors = validateDynamicInputs({ valid_count: "941" }, requirements);
    assert.ok(errors.length > 0);
    assert.ok(errors.some((e) => e.path === "inputs.valid_count"));
  });

  it("accepts positive integer", () => {
    const errors = validateDynamicInputs({ valid_count: 941 }, requirements);
    assert.equal(errors.length, 0);
  });
});
