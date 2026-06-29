import { ZodError } from "zod";

import { fail, newRequestId, ok } from "@/server/http";
import {
  findTemplateById,
  updateTemplate,
} from "@/server/templates/repository";
import {
  UpdateTemplateSchema,
  type UpdateTemplateInput,
} from "@/server/templates/schema";

const DEV_CREATED_BY_ID = "dev-system-user";

function zodDetails(
  error: ZodError,
): Array<{ path: string; message: string }> {
  return error.issues.map((issue) => ({
    path: issue.path.join("."),
    message: issue.message,
  }));
}

export async function PATCH(
  request: Request,
  { params }: { params: Promise<{ templateId: string }> },
) {
  const requestId = newRequestId();
  const { templateId } = await params;

  const template = await findTemplateById(templateId);
  if (!template) {
    return fail({
      status: 404,
      code: "TEMPLATE_NOT_FOUND",
      message: "模板不存在",
      requestId,
    });
  }

  if (template.createdById !== DEV_CREATED_BY_ID) {
    return fail({
      status: 403,
      code: "PERMISSION_DENIED",
      message: "无权编辑该模板",
      requestId,
    });
  }

  let raw: unknown;
  try {
    raw = await request.json();
  } catch {
    return fail({
      status: 400,
      code: "INVALID_JSON",
      message: "请求体不是合法 JSON",
      requestId,
    });
  }

  let parsed: UpdateTemplateInput;
  try {
    parsed = UpdateTemplateSchema.parse(raw);
  } catch (error) {
    if (error instanceof ZodError) {
      return fail({
        status: 422,
        code: "VALIDATION_ERROR",
        message: "请求参数校验失败",
        requestId,
        details: zodDetails(error),
      });
    }
    throw error;
  }

  const updated = await updateTemplate(templateId, {
    name: parsed.name,
    description: parsed.description,
  });

  return ok(updated, requestId);
}
