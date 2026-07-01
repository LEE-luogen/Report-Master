/**
 * 把 Prisma ReportJob + Artifacts + Events + 草稿快照 收敛为
 * 前端工作台需要的 ReportWorkspace。
 */
import {
  BUSINESS_STATUS_LABELS,
  translateError,
  type UserVisibleDiagnostic,
} from "@/server/diagnostics/user-message";
import { readArtifact } from "@/server/storage";

import { buildTimeline, isRunningStatus } from "./timeline";
import {
  buildDraftPreview,
  buildFinalPreview,
  degradedPreview,
  emptyPreview,
  resolveReviewAnchor,
} from "./preview";
import { selectPreviewBuilder } from "./preview-builders";
import type {
  ReportWorkspace,
  WorkbenchJobView,
  WorkbenchPreview,
  WorkbenchReviewIssue,
} from "./types";

interface PrismaJobLike {
  id: string;
  title: string;
  status: string;
  region: string;
  surveyPeriod: string;
  validCount: number | null;
  outputDocxUrl: string | null;
  contentJsonUrl: string | null;
  draftMarkdownUrl: string | null;
  draftContentUrl: string | null;
  draftFormat: string | null;
  profileId: string | null;
  profileVersion: string | null;
  contentSchema: string | null;
  rendererId: string | null;
  errorCode: string | null;
  errorMessage: string | null;
  createdAt: Date;
  startedAt: Date | null;
  completedAt: Date | null;
  failedAt: Date | null;
  timings: unknown;
  product: { name: string };
  theme: { name: string };
  dataSource: { originalFilename: string; sampleSize: number | null };
  events: Array<{
    id: string;
    phase: string;
    level: "info" | "warning" | "error";
    message: string;
    payload: unknown;
    createdAt: Date;
  }>;
}

function formatJobView(job: PrismaJobLike): WorkbenchJobView {
  const status = job.status;
  const downloadable =
    (status === "completed" || status === "review_required") &&
    Boolean(job.outputDocxUrl);
  const timings = job.timings as Record<string, number> | null;
  let totalSeconds: number | null = null;
  if (timings && typeof timings.total === "number") {
    totalSeconds = timings.total;
  } else if (job.completedAt && job.startedAt) {
    totalSeconds = (job.completedAt.getTime() - job.startedAt.getTime()) / 1000;
  } else if (job.failedAt && job.startedAt) {
    totalSeconds = (job.failedAt.getTime() - job.startedAt.getTime()) / 1000;
  }
  return {
    id: job.id,
    title: job.title,
    status,
    statusLabel: BUSINESS_STATUS_LABELS[status] ?? status,
    product: job.product.name,
    theme: job.theme.name,
    region: job.region,
    dataSourceName: job.dataSource.originalFilename,
    sampleSize: job.validCount ?? job.dataSource.sampleSize ?? null,
    surveyPeriod: job.surveyPeriod,
    createdAt: job.createdAt.toISOString(),
    startedAt: job.startedAt ? job.startedAt.toISOString() : null,
    completedAt: job.completedAt ? job.completedAt.toISOString() : null,
    totalSeconds,
    downloadable,
  };
}

async function readArtifactSafe(pathOrUrl: string | null): Promise<Buffer | null> {
  if (!pathOrUrl) return null;
  try {
    return await readArtifact(pathOrUrl);
  } catch {
    return null;
  }
}

interface WarningPayload {
  warning_code?: string;
  severity?: string;
  section_number?: string | null;
  question_ref?: string | null;
  subtitle?: string | null;
  paragraph_id?: string | null;
  message?: string;
}

function buildReviewIssues(
  events: PrismaJobLike["events"],
  previewBlockIds: Set<string>,
): WorkbenchReviewIssue[] {
  const issues: WorkbenchReviewIssue[] = [];
  let seq = 0;
  for (const ev of events) {
    if (ev.level !== "warning") continue;
    const payload =
      ev.payload && typeof ev.payload === "object"
        ? (ev.payload as WarningPayload)
        : ({} as WarningPayload);
    const code =
      typeof payload.warning_code === "string" && payload.warning_code
        ? payload.warning_code
        : "REVIEW_REQUIRED";
    // 跳过非定位类的聚合告警（例如 "内容生成完成，但有 N 个问题需要人工复核"）
    if (
      code === "REVIEW_REQUIRED" &&
      payload.section_number == null &&
      payload.question_ref == null &&
      payload.paragraph_id == null
    ) {
      // 这种事件不是单独的问题项，跳过
      continue;
    }
    const severity =
      payload.severity === "info"
        ? "info"
        : payload.severity === "review_required"
        ? "review_required"
        : "warning";
    const sectionNumber =
      typeof payload.section_number === "string" && payload.section_number
        ? payload.section_number
        : null;
    const questionRef =
      typeof payload.question_ref === "string" && payload.question_ref
        ? payload.question_ref
        : null;
    const subtitle =
      typeof payload.subtitle === "string" && payload.subtitle
        ? payload.subtitle
        : null;
    const paragraphId =
      typeof payload.paragraph_id === "string" && payload.paragraph_id
        ? payload.paragraph_id
        : null;
    const anchorId = resolveReviewAnchor(
      { paragraphId, questionRef, sectionNumber },
      previewBlockIds,
    );
    issues.push({
      id: `review-${seq++}-${ev.id}`,
      code,
      severity,
      message: ev.message,
      sectionNumber,
      questionRef,
      subtitle,
      paragraphId,
      anchorId,
    });
  }
  return issues;
}

function collectBlockIds(preview: WorkbenchPreview): Set<string> {
  const ids = new Set<string>();
  for (const b of preview.blocks) ids.add(b.id);
  return ids;
}

/**
 * 从已落盘的草稿 artifact 还原预览。
 *
 * - JSON 草稿：读取 draftContentUrl，交给 Preview Builder.draftFromJson；
 *   解析失败返回 degraded（可诊断），不静默空预览。
 * - Markdown 草稿：读取 draftContentUrl/draftMarkdownUrl，按 markdown 渲染。
 * - 无任何草稿：返回 empty，调用方决定具体文案。
 */
async function buildDraftPreviewFromArtifacts(
  job: PrismaJobLike,
  builder: ReturnType<typeof selectPreviewBuilder>,
  draftFormat: "markdown" | "json",
  mode: "draft" | "partial",
): Promise<WorkbenchPreview> {
  if (draftFormat === "json") {
    const buf = await readArtifactSafe(job.draftContentUrl ?? job.draftMarkdownUrl);
    if (!buf) return emptyPreview("");
    let parsed: unknown;
    try {
      parsed = JSON.parse(buf.toString("utf-8"));
    } catch {
      return degradedPreview(
        mode === "partial"
          ? "已收到部分草稿，但 JSON 尚不完整，无法解析为预览"
          : "草稿生成中，当前 JSON 片段尚不完整，暂无法解析为预览",
      );
    }
    const built = builder?.draftFromJson(parsed, mode) ?? null;
    if (built) return built;
    return degradedPreview(
      draftFormat === "json"
        ? "JSON 草稿未通过结构契约校验，不能生成正式报告大纲；请查看诊断信息或重新生成"
        : mode === "partial"
        ? "已收到部分 JSON 草稿，但结构尚不足以渲染预览"
        : "草稿生成中，JSON 结构尚不足以渲染预览",
    );
  }
  // markdown
  const buf = await readArtifactSafe(job.draftContentUrl ?? job.draftMarkdownUrl);
  if (!buf) return emptyPreview("");
  return buildDraftPreview(buf.toString("utf-8"), mode);
}

export async function buildReportWorkspace(
  job: PrismaJobLike,
): Promise<ReportWorkspace> {
  // 1. 时间轴
  const steps = buildTimeline(
    {
      status: job.status,
      startedAt: job.startedAt,
      completedAt: job.completedAt,
      failedAt: job.failedAt,
    },
    job.events,
  );

  // 2. 预览（终态优先读取 structured content；运行中或失败时使用草稿）
  //    Preview Builder 由契约信息（profile_id+version → content_schema →
  //    profile_id）选择，通用层不硬编码任何业务 Profile。
  const builder = selectPreviewBuilder({
    profileId: job.profileId,
    profileVersion: job.profileVersion,
    contentSchema: job.contentSchema,
  });
  const draftFormat: "markdown" | "json" =
    job.draftFormat === "json" ? "json" : "markdown";

  let preview: WorkbenchPreview;
  const isCompleted = job.status === "completed" || job.status === "review_required";
  const isFailed = ["failed", "content_failed", "template_failed"].includes(
    job.status,
  );

  if (isCompleted && job.contentJsonUrl) {
    // 终态：读取最终 structured content / envelope。
    const buf = await readArtifactSafe(job.contentJsonUrl);
    if (!buf) {
      preview = degradedPreview("内容预览读取失败，请下载 Word 文件查看完整报告");
    } else {
      let parsed: unknown;
      let parseOk = true;
      try {
        parsed = JSON.parse(buf.toString("utf-8"));
      } catch {
        parseOk = false;
      }
      if (!parseOk) {
        preview = degradedPreview(
          "内容预览解析失败（JSON 无法解析），请下载 Word 文件查看完整报告",
        );
      } else {
        const built = builder
          ? builder.finalFromContent(parsed)
          : buildFinalPreview(parsed);
        if (built && built.blocks.length > 0) {
          preview = built;
        } else {
          // builder 无法解析该 envelope：回退尝试通用 Fix-JLK 解析，
          // 仍失败则降级（绝不静默空预览）。
          const fallback = buildFinalPreview(parsed);
          preview =
            fallback.blocks.length > 0
              ? fallback
              : degradedPreview(
                  "内容预览结构无法识别，请下载 Word 文件查看完整报告",
                );
        }
      }
    }
  } else if (isCompleted) {
    // 完成但没有 contentJsonUrl：尝试从 draft 还原。
    preview = await buildDraftPreviewFromArtifacts(job, builder, draftFormat, "draft");
    if (preview.mode === "empty") {
      preview = emptyPreview("内容预览，最终排版以 Word 文件为准");
    }
  } else if (job.status === "queued" || job.status === "draft") {
    preview = emptyPreview("Agent 尚未启动，报告正文将在生成开始后展示");
  } else {
    // 运行中或失败：用已落盘的草稿（markdown 或 json）渲染。
    preview = await buildDraftPreviewFromArtifacts(
      job,
      builder,
      draftFormat,
      isFailed ? "partial" : "draft",
    );
    if (preview.mode === "empty") {
      if (isFailed) {
        preview = emptyPreview("本次生成在收到草稿前已失败，未能保留正文");
      } else {
        preview = emptyPreview("Agent 正在准备报告草稿，请稍候");
      }
    }
  }

  // 3. 复核问题
  const reviewIssues = buildReviewIssues(job.events, collectBlockIds(preview));

  // 4. 诊断
  let diagnostic: UserVisibleDiagnostic | null = null;
  if (["failed", "content_failed", "template_failed"].includes(job.status)) {
    const lastErrorEvent = [...job.events]
      .reverse()
      .find((e) => e.level === "error");
    const payload =
      lastErrorEvent?.payload && typeof lastErrorEvent.payload === "object"
        ? (lastErrorEvent.payload as Record<string, unknown>)
        : null;
    diagnostic = translateError({
      errorCode: job.errorCode,
      errorMessage: job.errorMessage,
      status: job.status,
      phase: lastErrorEvent?.phase ?? null,
      details: payload?.details ?? null,
    });
  }

  const streamingEnabled =
    (process.env.REPORT_WORKBENCH_STREAMING_ENABLED ?? "true").toLowerCase() !==
    "false";

  return {
    job: formatJobView(job),
    steps,
    preview,
    reviewIssues,
    diagnostic,
    isRunning: isRunningStatus(job.status),
    streamingEnabled,
  };
}

export type { PrismaJobLike };
