import { ZodError } from "zod";

import { fail, newRequestId, ok } from "@/server/http";
import {
  createTemplate,
  listTemplates,
} from "@/server/templates/repository";
import {
  CreateTemplateSchema,
  type CreateTemplateInput,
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

export async function GET() {
  const requestId = newRequestId();
  const items = await listTemplates(DEV_CREATED_BY_ID);
  return ok({ items }, requestId);
}

export async function POST(request: Request) {
  const requestId = newRequestId();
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

  let parsed: CreateTemplateInput;
  try {
    parsed = CreateTemplateSchema.parse(raw);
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

  const template = await createTemplate({
    name: parsed.name,
    description: parsed.description,
    createdById: DEV_CREATED_BY_ID,
  });
  return ok(template, requestId);
}
