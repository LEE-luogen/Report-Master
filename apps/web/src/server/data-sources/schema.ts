import { z } from "zod";

export const CreateDataSourceSchema = z.object({
  original_filename: z.string().min(1),
  file_base64: z.string().min(1),
});

export type CreateDataSourceInput = z.infer<typeof CreateDataSourceSchema>;
