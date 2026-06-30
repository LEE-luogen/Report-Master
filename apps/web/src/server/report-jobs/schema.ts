import { z } from "zod";

/** v1 schema — preserved for backward compatibility during migration. */
export const ReportJobInputV1Schema = z.object({
  contract_version: z.literal("report-job-input-v1"),
  title: z.string().min(1).optional(),
  theme_id: z.string().min(1),
  product_id: z.string().min(1),
  template_version_id: z.string().min(1),
  data_source_id: z.string().min(1),
  region: z.string().min(1),
  survey_period: z.string().min(1),
  key_issue_question_refs: z
    .array(z.string().regex(/^q\d{2,}$/))
    .length(2),
  service_unit: z.string().optional(),
  valid_count: z.number().int().nonnegative().optional(),
  output_format: z.literal("docx").default("docx"),
  remark: z.string().optional(),
});

export type ReportJobInputV1 = z.infer<typeof ReportJobInputV1Schema>;

/** v2 schema — dynamic inputs, no global key_issue_question_refs requirement. */
export const ReportJobInputV2Schema = z.object({
  contract_version: z.literal("report-job-input-v2"),
  title: z.string().min(1).optional(),
  template_version_id: z.string().min(1),
  data_source_id: z.string().min(1),
  inputs: z.record(z.string(), z.unknown()),
  output_format: z.literal("docx").default("docx"),
});

export type ReportJobInputV2 = z.infer<typeof ReportJobInputV2Schema>;

/** Union type accepting either v1 or v2 input. */
export const ReportJobInputSchema = z.discriminatedUnion("contract_version", [
  ReportJobInputV1Schema,
  ReportJobInputV2Schema,
]);

export type ReportJobInput = ReportJobInputV1 | ReportJobInputV2;
