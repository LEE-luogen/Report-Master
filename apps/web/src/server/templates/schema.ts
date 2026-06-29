import { z } from "zod";

export const CreateTemplateSchema = z.object({
  name: z.string().min(1),
  description: z.string().optional(),
});

export type CreateTemplateInput = z.infer<typeof CreateTemplateSchema>;

export const UpdateTemplateSchema = z.object({
  name: z.string().min(1, "模板名称不能为空").max(50, "模板名称不能超过 50 个字符"),
  description: z.string().max(500, "描述不能超过 500 个字符").optional(),
});

export type UpdateTemplateInput = z.infer<typeof UpdateTemplateSchema>;

export const CreateTemplateVersionSchema = z.object({
  template_id: z.string().min(1),
  file_base64: z.string().min(1),
  template_type: z.string().min(1),
  version: z.number().int().positive().optional(),
});

export type CreateTemplateVersionInput = z.infer<
  typeof CreateTemplateVersionSchema
>;
