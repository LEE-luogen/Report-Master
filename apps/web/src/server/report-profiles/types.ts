/**
 * Report profile and requirements types for the multi-profile routing system.
 */

/** A dynamic input requirement declared by a template capability. */
export interface InputRequirement {
  key: string;
  type: string;
  required: boolean;
  min_items?: number;
  max_items?: number;
  minimum?: number;
}

/** A dynamic step returned to the frontend. */
export interface OptionalStep {
  key: string;
  component: string;
  label: string;
  required: boolean;
  min_items?: number;
  max_items?: number;
}

/** Profile identity returned to the frontend. */
export interface ProfileSummary {
  id: string;
  version: string;
  display_name: string;
}

/** The complete requirements response returned by the backend. */
export interface ReportRequirements {
  template_version_id: string;
  profile: ProfileSummary;
  renderer_id: string;
  required_inputs: Array<{
    key: string;
    type: string;
    required: boolean;
    minimum?: number;
  }>;
  optional_steps: OptionalStep[];
  constraints: {
    accepted_data_source_types?: string[];
  };
}

/** Template capability declaration stored in the database. */
export interface TemplateCapability {
  template_id: string;
  template_version: string;
  accepts: {
    profile_id: string;
    profile_version_range: string;
    content_schema: string;
  };
  renderer_id: string;
  required_fields?: string[];
  input_requirements?: InputRequirement[];
  required_content_paths?: string[];
  supported_chart_types?: string[];
  required_template_parts?: string[];
  description?: string;
}

/** Loaded profile data. */
export interface ProfileData {
  profile_id: string;
  profile_version: string;
  display_name: string;
  content_schema: string;
  status: string;
  required_inputs: Array<{
    name: string;
    label?: string;
    description: string;
    required?: boolean;
    data_type?: string;
    minimum?: number;
  }>;
}

/** Dynamic input validation error. */
export interface InputValidationError {
  path: string;
  message: string;
}
