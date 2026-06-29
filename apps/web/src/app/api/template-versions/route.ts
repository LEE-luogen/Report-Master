import { writeFile } from "fs/promises";
import { mkdir } from "fs/promises";
import { join } from "path";
import { ZodError } from "zod";

import { fail, newRequestId, ok } from "@/server/http";
import { requireEnv } from "@/server/env";
import {
  createTemplateVersion,
  findTemplateById,
} from "@/server/templates/repository";
import {
  CreateTemplateVersionSchema,
  type CreateTemplateVersionInput,
} from "@/server/templates/schema";
import { scanTemplate } from "@/services/template";
import { toPrismaJson } from "@/server/prisma-json";

const DEV_CREATED_BY_ID = "dev-system-user";

function zodDetails(
  error: ZodError,
): Array<{ path: string; message: string }> {
  return error.issues.map((issue) => ({
    path: issue.path.join("."),
    message: issue.message,
  }));
}

function saveBase64ToFile(filename: string, base64: string): string {
  const root = requireEnv("STORAGE_ROOT");
  const dir = join(root, "templates");
  const path = join(dir, filename);
  mkdir(dir, { recursive: true }).then(() => {
    writeFile(path, Buffer.from(base64, "base64"));
  });
  return path;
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

  let parsed: CreateTemplateVersionInput;
  try {
    parsed = CreateTemplateVersionSchema.parse(raw);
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

  const template = await findTemplateById(parsed.template_id);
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
      message: "无权限操作该模板",
      requestId,
    });
  }

  const nextVersion =
    parsed.version ??
    (template.versions.length > 0
      ? Math.max(...template.versions.map((v) => v.version)) + 1
      : 1);
  const filename = `${parsed.template_id}-v${nextVersion}.docx`;
  const filePath = saveBase64ToFile(filename, parsed.file_base64);

  let scanResult: Awaited<ReturnType<typeof scanTemplate>>;
  try {
    scanResult = await scanTemplate({
      template_docx_base64: parsed.file_base64,
      template_type: parsed.template_type,
    });
  } catch (error) {
    return fail({
      status: 502,
      code: "TEMPLATE_SCAN_FAILED",
      message: error instanceof Error ? error.message : "模板扫描服务失败",
      requestId,
    });
  }

  const placeholderSchema = {
    contract_version: "template-placeholder-v1",
    template_type: scanResult.template_type,
    placeholders: scanResult.placeholders,
  };

  const version = await createTemplateVersion({
    templateId: parsed.template_id,
    version: nextVersion,
    fileUrl: `file://${filePath}`,
    manifest: toPrismaJson(scanResult),
    placeholderSchema: toPrismaJson(placeholderSchema),
    preflightStatus: "draft",
  });

  // Create Placeholder records from scan results
  if (scanResult.placeholders && scanResult.placeholders.length > 0) {
    const { prisma } = await import("@/server/db");
    for (const p of scanResult.placeholders) {
      await prisma.placeholder.create({
        data: {
          templateVersionId: version.id,
          key: p.key,
          type: p.type,
          occurrences: p.occurrences ?? 1,
          required: p.required ?? false,
          bindingPath: p.binding_path ?? null,
        },
      });
    }
  }

  return ok(version, requestId);
}
