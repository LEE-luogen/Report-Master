import { readFile, mkdir, writeFile } from "fs/promises";
import { dirname } from "path";
import { fail, newRequestId, ok } from "@/server/http";
import { findDataSourceById, updateDataSourceParseStatus } from "@/server/data-sources/repository";
import { parseQuestionnaire, ContentServiceError } from "@/services/content";
import { prisma } from "@/server/db";

function localPathFromFileUrl(url: string): string {
  return url.startsWith("file://") ? url.slice("file://".length) : url;
}

export async function GET(
  _request: Request,
  { params }: { params: Promise<{ dataSourceId: string }> },
) {
  const requestId = newRequestId();
  const { dataSourceId } = await params;

  const dataSource = await findDataSourceById(dataSourceId);
  if (!dataSource) {
    return fail({
      status: 404,
      code: "DATA_SOURCE_NOT_FOUND",
      message: "数据源不存在",
      requestId,
    });
  }

  // 已解析过，直接读 parsed JSON
  if (dataSource.parsedJsonUrl) {
    try {
      const buf = await readFile(localPathFromFileUrl(dataSource.parsedJsonUrl));
      const parsed = JSON.parse(buf.toString("utf-8"));
      return ok({ questionnaire: parsed }, requestId);
    } catch {
      // 失败时继续走重新解析逻辑
    }
  }

  let xlsxBuffer: Buffer;
  try {
    xlsxBuffer = await readFile(localPathFromFileUrl(dataSource.fileUrl));
  } catch {
    return fail({
      status: 404,
      code: "SOURCE_PARSE_FAILED",
      message: "问卷文件无法读取，请重新上传问卷。",
      requestId,
    });
  }

  await updateDataSourceParseStatus(dataSourceId, "parsing");
  try {
    const parsed = await parseQuestionnaire(xlsxBuffer.toString("base64"));
    // 持久化解析结果（与 worker 一致：写到原文件相邻目录）
    const parsedJsonPath = `${localPathFromFileUrl(dataSource.fileUrl)}.parsed.json`;
    await mkdir(dirname(parsedJsonPath), { recursive: true });
    await writeFile(
      parsedJsonPath,
      Buffer.from(JSON.stringify(parsed, null, 2), "utf-8"),
    );
    await prisma.dataSource.update({
      where: { id: dataSourceId },
      data: {
        parseStatus: "parsed",
        parsedJsonUrl: `file://${parsedJsonPath}`,
        questionCount: parsed.question_count ?? null,
      },
    });
    return ok(
      {
        questionnaire: parsed,
        sample_size_detection: parsed.sample_size_detection,
      },
      requestId,
    );
  } catch (error) {
    await updateDataSourceParseStatus(dataSourceId, "failed");
    if (error instanceof ContentServiceError) {
      return fail({
        status: 400,
        code: error.code,
        message: error.message,
        requestId,
        details: error.details as Array<{ path: string; message: string }>,
      });
    }
    return fail({
      status: 500,
      code: "SOURCE_PARSE_FAILED",
      message: error instanceof Error ? error.message : "问卷解析失败",
      requestId,
    });
  }
}
