import type { InputRequirement, InputValidationError } from "./types";

/**
 * Validate dynamic inputs against template requirements.
 * Returns an array of validation errors (empty if valid).
 */
export function validateDynamicInputs(
  inputs: Record<string, unknown>,
  requirements: InputRequirement[]
): InputValidationError[] {
  const errors: InputValidationError[] = [];

  for (const req of requirements) {
    const value = inputs[req.key];

    if (req.required) {
      if (value === undefined || value === null) {
        errors.push({
          path: `inputs.${req.key}`,
          message: `缺少必填参数: ${req.key}`,
        });
        continue;
      }

      // Integer validation
      if (req.type === "integer") {
        if (typeof value !== "number" || !Number.isInteger(value)) {
          errors.push({
            path: `inputs.${req.key}`,
            message: `${req.key} 必须为整数`,
          });
          continue;
        }
        if (req.minimum !== undefined && value < req.minimum) {
          errors.push({
            path: `inputs.${req.key}`,
            message: `${req.key} 必须大于等于 ${req.minimum}`,
          });
        }
        continue;
      }

      // Array validation
      if (req.min_items !== undefined || req.max_items !== undefined) {
        if (!Array.isArray(value)) {
          errors.push({
            path: `inputs.${req.key}`,
            message: `${req.key} 必须是数组`,
          });
          continue;
        }

        if (req.min_items !== undefined && value.length < req.min_items) {
          errors.push({
            path: `inputs.${req.key}`,
            message: `${req.key} 至少需要 ${req.min_items} 项，当前 ${value.length} 项`,
          });
        }

        if (req.max_items !== undefined && value.length > req.max_items) {
          errors.push({
            path: `inputs.${req.key}`,
            message: `${req.key} 最多 ${req.max_items} 项，当前 ${value.length} 项`,
          });
        }
      }
    } else {
      // Optional field - if present, still validate structure
      if (value !== undefined && value !== null) {
        if (req.min_items !== undefined && req.min_items === 0 && req.max_items !== undefined && req.max_items === 0) {
          // This field should not be present (e.g., key_issue for kangcai)
          errors.push({
            path: `inputs.${req.key}`,
            message: `${req.key} 不适用于当前模板`,
          });
        }
      }
    }
  }

  return errors;
}
