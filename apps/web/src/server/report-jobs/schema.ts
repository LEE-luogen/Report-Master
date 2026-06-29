import { z } from "zod";

export const ReportJobInputSchema = z.object({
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

export type ReportJobInputV1 = z.infer<typeof ReportJobInputSchema>;
