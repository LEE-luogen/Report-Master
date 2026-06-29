import { writeFile, mkdir } from "fs/promises";
import { join } from "path";
import { ZodError } from "zod";

import { fail, newRequestId, ok } from "@/server/http";
import { requireEnv } from "@/server/env";
import { createDataSource, listDataSources } from "@/server/data-sources/repository";
import {
  CreateDataSourceSchema,
  type CreateDataSourceInput,
} from "@/server/data-sources/schema";
import { validateQuestionnaireXlsx } from "@/server/data-sources/validate-questionnaire";

const DEV_CREATED_BY_ID = "dev-system-user";

function zodDetails(
  error: ZodError,
): Array<{ path: string; message: string }> {
  return error.issues.map((issue) => ({
    path: issue.path.join("."),
    message: issue.message,
  }));
}

async function saveBufferToFile(filename: string, buffer: Buffer): Promise<string> {
  const root = requireEnv("STORAGE_ROOT");
  const dir = join(root, "data-sources");
  const path = join(dir, filename);
  await mkdir(dir, { recursive: true });
  await writeFile(path, buffer);
  return path;
}

export async function GET() {
  const requestId = newRequestId();
  const items = await listDataSources(DEV_CREATED_BY_ID);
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

  let parsed: CreateDataSourceInput;
  try {
    parsed = CreateDataSourceSchema.parse(raw);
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

  // 文件名后缀校验
  const lowerName = parsed.original_filename.toLowerCase();
  if (!lowerName.endsWith(".xlsx") && !lowerName.endsWith(".xls")) {
    return fail({
      status: 415,
      code: "INVALID_FILE_TYPE",
      message: "仅支持 .xlsx / .xls 格式的问卷数据源",
      requestId,
    });
  }
  if (lowerName.endsWith(".xls")) {
    return fail({
      status: 415,
      code: "INVALID_FILE_TYPE",
      message: "暂仅支持 .xlsx 格式，请将旧版 .xls 文件另存为 .xlsx 后再上传",
      requestId,
    });
  }

  const buffer = Buffer.from(parsed.file_base64, "base64");

  // 问卷选项统计格式校验
  const validation = await validateQuestionnaireXlsx(buffer);
  if (!validation.ok) {
    return fail({
      status: 422,
      code: "INVALID_QUESTIONNAIRE_FORMAT",
      message:
        "文件不符合「问卷选项统计」格式：" +
        validation.errors.join("；"),
      requestId,
      details: validation.errors.map((message) => ({ path: "file", message })),
    });
  }

  const filename = `${Date.now()}_${parsed.original_filename}`;
  const filePath = await saveBufferToFile(filename, buffer);

  const dataSource = await createDataSource({
    originalFilename: parsed.original_filename,
    fileUrl: `file://${filePath}`,
    createdById: DEV_CREATED_BY_ID,
  });

  return ok(dataSource, requestId);
}
