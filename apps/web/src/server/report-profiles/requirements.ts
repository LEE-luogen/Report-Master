import type {
  ReportRequirements,
  TemplateCapability,
  ProfileData,
  OptionalStep,
} from "./types";
import { loadProfile, isVersionInRange } from "./profile-registry";

export interface RequirementsError {
  code: string;
  message: string;
}

/**
 * Build ReportRequirements from a template version's capability and profile.
 * Returns either the requirements or an error.
 */
export function buildRequirements(
  templateVersionId: string,
  capability: TemplateCapability
): { ok: true; requirements: ReportRequirements } | { ok: false; error: RequirementsError } {
  // 1. Load profile
  const profile = loadProfile(
    capability.accepts.profile_id,
    capability.accepts.profile_version_range.split(",")[0].replace(/^[><=!]+\s*/, "")
  );

  // Try to load exact version first, then scan
  let loadedProfile: ProfileData | null = null;
  const exactVersion = capability.accepts.profile_version_range
    .replace(/[><=!\s]/g, "")
    .split(",")[0];

  loadedProfile = loadProfile(capability.accepts.profile_id, exactVersion);

  if (!loadedProfile) {
    return {
      ok: false,
      error: {
        code: "PROFILE_NOT_FOUND",
        message: `Profile ${capability.accepts.profile_id} not found in registry`,
      },
    };
  }

  // 2. Validate version range
  if (!isVersionInRange(loadedProfile.profile_version, capability.accepts.profile_version_range)) {
    return {
      ok: false,
      error: {
        code: "PROFILE_VERSION_UNSUPPORTED",
        message: `Profile version ${loadedProfile.profile_version} outside range ${capability.accepts.profile_version_range}`,
      },
    };
  }

  // 3. Validate content schema match
  if (loadedProfile.content_schema !== capability.accepts.content_schema) {
    return {
      ok: false,
      error: {
        code: "TEMPLATE_PROFILE_MISMATCH",
        message: `Content schema mismatch: profile=${loadedProfile.content_schema}, template=${capability.accepts.content_schema}`,
      },
    };
  }

  // 4. Build optional steps from input_requirements.
  //
  // 设计文档使用 `required:false + max_items:0` 表示「该输入在当前模板下不适用」。
  // 这类声明仍需保留在 capability.input_requirements 中，作为服务端"禁止提交该字段"
  // 的校验依据；但 UI 不能据此渲染一个空步骤，因此这里只把"真正可用"的输入投影为
  // optional_steps。判断条件严格使用 `required === false && max_items === 0`，
  // 避免误隐藏 `required:false` 但未设置 `max_items` 的正常可选输入。
  const optionalSteps: OptionalStep[] = [];
  for (const req of capability.input_requirements ?? []) {
    const isDisabledDeclaration =
      req.required === false && req.max_items === 0;
    if (isDisabledDeclaration) continue;
    optionalSteps.push({
      key: req.key,
      component: mapInputTypeToComponent(req.type),
      label: mapInputKeyToLabel(req.key),
      required: req.required,
      min_items: req.min_items,
      max_items: req.max_items,
    });
  }

  // 5. Build required inputs from profile
  const requiredInputs = (loadedProfile.required_inputs ?? []).map((input) => ({
    key: input.name,
    type: input.data_type ?? "string",
    required: input.required !== false,
    ...(input.minimum !== undefined ? { minimum: input.minimum } : {}),
  }));

  const requirements: ReportRequirements = {
    template_version_id: templateVersionId,
    profile: {
      id: loadedProfile.profile_id,
      version: loadedProfile.profile_version,
      display_name: loadedProfile.display_name,
    },
    renderer_id: capability.renderer_id,
    required_inputs: requiredInputs,
    optional_steps: optionalSteps,
    constraints: {
      accepted_data_source_types: ["xlsx"],
    },
  };

  return { ok: true, requirements };
}

/**
 * Map an input type to a frontend component name.
 * Uses a whitelist - unknown types cause an error.
 */
function mapInputTypeToComponent(type: string): string {
  const mapping: Record<string, string> = {
    question_refs: "question-selector",
  };
  const component = mapping[type];
  if (!component) {
    throw new Error(`Unknown input type: ${type}. Cannot map to frontend component.`);
  }
  return component;
}

/**
 * Map an input key to a human-readable label.
 */
function mapInputKeyToLabel(key: string): string {
  const mapping: Record<string, string> = {
    key_issue_question_refs: "选择重点问题",
  };
  return mapping[key] ?? key;
}
