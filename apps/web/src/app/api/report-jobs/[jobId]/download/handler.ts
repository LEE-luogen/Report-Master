import { fail } from "@/server/http";

/**
 * 允许下载产物的任务状态。
 *
 * `review_required` 与 `completed` 一样：DOCX 文件已经渲染完成，
 * 只是质检发现可疑内容需要人工复核，不应阻断下载。
 * 其他未完成状态（queued / parsing / failed / ...）仍返回 409。
 */
export const DOWNLOADABLE_STATUSES = new Set<string>([
  "completed",
  "review_required",
]);

export function isDownloadable(status: string): boolean {
  return DOWNLOADABLE_STATUSES.has(status);
}

/**
 * 构造符合 HTTP 规范的 Content-Disposition。
 *
 * 中文文件名直接放进 `filename=` 不合法（RFC 6266 / RFC 5987 要求 token 或 quoted-string，
 * 且 quoted-string 限 ASCII）。这里给浏览器同时提供：
 *   - `filename="…"`：ASCII fallback，非 ASCII 字符替换为下划线；
 *   - `filename*=UTF-8''…`：RFC 5987 编码的真名，现代浏览器优先使用。
 *
 * 调用方负责传入不带扩展名的标题；本函数会自动追加 `.docx`。
 */
export function buildContentDisposition(rawTitle: string): string {
  const safeTitle = (rawTitle ?? "").trim() || "report";
  const filename = `${safeTitle}.docx`;
  // ASCII fallback：剔除控制字符 / 双引号 / 反斜杠，非 ASCII 替换为下划线
  const asciiFallback = filename
    .replace(/[\\"]/g, "")
    .replace(/[^\x20-\x7E]/g, "_")
    .replace(/_+/g, "_");
  const safeAscii = asciiFallback.replace(/^_+|_+$/g, "") || "report.docx";
  // RFC 5987：UTF-8'<language>'<percent-encoded>
  const encoded = encodeURIComponent(filename);
  return `attachment; filename="${safeAscii}"; filename*=UTF-8''${encoded}`;
}

export interface DownloadJob {
  status: string;
  outputDocxUrl: string | null;
  title: string | null;
}

export interface DownloadDeps {
  findJob: (jobId: string) => Promise<DownloadJob | null>;
  readFile: (pathOrUrl: string) => Promise<Buffer>;
}

const DOCX_MIME =
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document";

export async function handleDownload(
  jobId: string,
  requestId: string,
  deps: DownloadDeps,
): Promise<Response> {
  let job: DownloadJob | null;
  try {
    job = await deps.findJob(jobId);
  } catch (e) {
    return fail({
      status: 500,
      code: "DOWNLOAD_FAILED",
      message: e instanceof Error ? e.message : "下载失败",
      requestId,
    });
  }

  if (!job) {
    return fail({
      status: 404,
      code: "REPORT_JOB_NOT_FOUND",
      message: "任务不存在",
      requestId,
    });
  }

  if (!isDownloadable(job.status)) {
    return fail({
      status: 409,
      code: "REPORT_JOB_NOT_COMPLETED",
      message: "任务尚未完成，暂不能下载",
      requestId,
    });
  }

  if (!job.outputDocxUrl) {
    return fail({
      status: 500,
      code: "ARTIFACT_MISSING",
      message: "任务已完成但产物缺失",
      requestId,
    });
  }

  let buffer: Buffer;
  try {
    buffer = await deps.readFile(job.outputDocxUrl);
  } catch (e) {
    return fail({
      status: 500,
      code: "DOWNLOAD_FAILED",
      message: e instanceof Error ? e.message : "下载失败",
      requestId,
    });
  }

  return new Response(new Uint8Array(buffer), {
    headers: {
      "Content-Type": DOCX_MIME,
      "Content-Disposition": buildContentDisposition(job.title ?? "report"),
      "x-request-id": requestId,
    },
  });
}
