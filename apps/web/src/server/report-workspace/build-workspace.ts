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
  emptyPreview,
  resolveReviewAnchor,
} from "./preview";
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
  let preview: WorkbenchPreview;
  const isCompleted = job.status === "completed" || job.status === "review_required";
  if (isCompleted && job.contentJsonUrl) {
    const buf = await readArtifactSafe(job.contentJsonUrl);
    if (buf) {
      try {
        const parsed = JSON.parse(buf.toString("utf-8"));
        preview = buildFinalPreview(parsed);
      } catch {
        preview = emptyPreview("内容预览读取失败，请下载 Word 文件查看完整报告");
      }
    } else {
      preview = emptyPreview("内容预览读取失败，请下载 Word 文件查看完整报告");
    }
  } else if (isCompleted) {
    // 完成但没有 contentJsonUrl，尝试从 draft 中渲染
    const draftBuf = await readArtifactSafe(job.draftMarkdownUrl);
    preview = draftBuf
      ? buildDraftPreview(draftBuf.toString("utf-8"), "draft")
      : emptyPreview("内容预览，最终排版以 Word 文件为准");
  } else {
    const isFailed = ["failed", "content_failed", "template_failed"].includes(
      job.status,
    );
    const draftBuf = await readArtifactSafe(job.draftMarkdownUrl);
    if (draftBuf) {
      const md = draftBuf.toString("utf-8");
      preview = buildDraftPreview(md, isFailed ? "partial" : "draft");
    } else if (job.status === "queued" || job.status === "draft") {
      preview = emptyPreview("Agent 尚未启动，报告正文将在生成开始后展示");
    } else if (isFailed) {
      preview = emptyPreview("本次生成在收到草稿前已失败，未能保留正文");
    } else {
      preview = emptyPreview("Agent 正在准备报告草稿，请稍候");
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
