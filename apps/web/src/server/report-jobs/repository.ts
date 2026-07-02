import { Prisma, ReportJobStatus, type ReportJobEventLevel } from "@prisma/client";

import { prisma } from "@/server/db";
import { saveArtifact } from "@/server/storage";
import { toPrismaJson, toPrismaJsonOptional } from "@/server/prisma-json";
import { FINAL_STATUSES } from "@/server/report-jobs/state";
import { buildRetryCreateInput, type RetrySourceJob } from "@/server/report-jobs/retry";

export interface CreateReportJobInput {
  title: string;
  themeId: string;
  productId: string;
  templateVersionId: string;
  dataSourceId: string;
  region: string;
  surveyPeriod: string;
  keyIssueQuestionRefs: string[];
  serviceUnit?: string;
  validCount?: number;
  outputFormat: string;
  remark?: string;
  createdById: string;
  // v2 fields
  profileId?: string;
  profileVersion?: string;
  contentSchema?: string;
  rendererId?: string;
  jobInputs?: Record<string, unknown>;
  requirementsSnapshot?: Record<string, unknown>;
}

export async function createReportJob(input: CreateReportJobInput) {
  return prisma.reportJob.create({
    data: {
      title: input.title,
      themeId: input.themeId,
      productId: input.productId,
      templateVersionId: input.templateVersionId,
      dataSourceId: input.dataSourceId,
      region: input.region,
      surveyPeriod: input.surveyPeriod,
      keyIssueQuestionRefs: input.keyIssueQuestionRefs,
      serviceUnit: input.serviceUnit,
      validCount: input.validCount,
      outputFormat: input.outputFormat,
      remark: input.remark,
      status: "queued",
      createdById: input.createdById,
      profileId: input.profileId,
      profileVersion: input.profileVersion,
      contentSchema: input.contentSchema,
      rendererId: input.rendererId,
      jobInputs: toPrismaJsonOptional(input.jobInputs) as unknown as Prisma.InputJsonValue | undefined,
      requirementsSnapshot: toPrismaJsonOptional(input.requirementsSnapshot) as unknown as Prisma.InputJsonValue | undefined,
    },
  });
}

export async function findReportJobById(jobId: string) {
  return prisma.reportJob.findFirst({
    where: { id: jobId, deletedAt: null },
    include: {
      templateVersion: { include: { template: true } },
      dataSource: true,
      events: { orderBy: { createdAt: "asc" } },
      artifacts: true,
    },
  });
}

export async function ensureReportJobReferences(input: {
  theme_id: string;
  product_id: string;
  template_version_id: string;
  data_source_id: string;
}) {
  const [theme, product, templateVersion, dataSource] = await Promise.all([
    prisma.reportTheme.findUnique({ where: { id: input.theme_id } }),
    prisma.product.findUnique({ where: { id: input.product_id } }),
    prisma.templateVersion.findUnique({
      where: { id: input.template_version_id },
    }),
    prisma.dataSource.findUnique({ where: { id: input.data_source_id } }),
  ]);
  return { theme, product, templateVersion, dataSource };
}

export async function updateReportJobStatus(
  jobId: string,
  status: ReportJobStatus,
  extra?: {
    startedAt?: Date;
    completedAt?: Date;
    failedAt?: Date;
    errorCode?: string | null;
    errorMessage?: string | null;
    diagnosticsUrl?: string | null;
    artifactUrl?: string | null;
    timings?: Record<string, number> | null;
  },
) {
  const { timings, ...rest } = extra ?? {};
  return prisma.reportJob.update({
    where: { id: jobId },
    data: { status, ...rest, timings: toPrismaJsonOptional(timings) },
  });
}

export async function addReportJobEvent(
  jobId: string,
  phase: string,
  level: ReportJobEventLevel,
  message: string,
  payload?: Record<string, unknown>,
) {
  return prisma.reportJobEvent.create({
    data: {
      reportJobId: jobId,
      phase,
      level,
      message,
      payload: payload
        ? (toPrismaJson(payload) as unknown as Prisma.InputJsonValue)
        : undefined,
    },
  });
}

export async function saveJobArtifact(
  jobId: string,
  phase: string,
  filename: string,
  buffer: Buffer,
) {
  const artifact = await saveArtifact(jobId, phase, filename, buffer);
  await prisma.artifact.create({
    data: {
      reportJobId: jobId,
      kind: phase,
      filename,
      url: artifact.url,
      mime: artifact.mime,
      size: artifact.size,
    },
  });
  return artifact;
}

export async function listReportJobs(userId: string, limit = 50) {
  return prisma.reportJob.findMany({
    where: { createdById: userId, deletedAt: null },
    orderBy: { createdAt: "desc" },
    take: limit,
    include: {
      templateVersion: { include: { template: true } },
      dataSource: true,
      _count: { select: { events: true } },
    },
  });
}

export interface ListReportJobsQuery {
  title?: string;
  themeId?: string;
  productId?: string;
  status?: string;
  page?: number;
  pageSize?: number;
}

export const DEFAULT_PAGE_SIZE = 20;
export const ALLOWED_PAGE_SIZES = [20, 50, 100] as const;

function normalizePagination(input: { page?: number; pageSize?: number }) {
  const pageSizeRaw = Number(input.pageSize ?? DEFAULT_PAGE_SIZE);
  const pageSize = (ALLOWED_PAGE_SIZES as readonly number[]).includes(pageSizeRaw)
    ? pageSizeRaw
    : DEFAULT_PAGE_SIZE;
  const pageRaw = Number(input.page ?? 1);
  const page = Number.isFinite(pageRaw) && pageRaw >= 1 ? Math.floor(pageRaw) : 1;
  return { page, pageSize };
}

function buildListWhere(
  userId: string,
  filters: ListReportJobsQuery,
): Prisma.ReportJobWhereInput {
  const where: Prisma.ReportJobWhereInput = {
    createdById: userId,
    deletedAt: null,
  };
  const title = filters.title?.trim();
  if (title) {
    where.title = { contains: title, mode: "insensitive" };
  }
  if (filters.themeId) where.themeId = filters.themeId;
  if (filters.productId) where.productId = filters.productId;
  if (filters.status) {
    where.status = filters.status as ReportJobStatus;
  }
  return where;
}

export async function listReportJobsPaginated(
  userId: string,
  filters: ListReportJobsQuery = {},
) {
  const { page, pageSize } = normalizePagination(filters);
  const where = buildListWhere(userId, filters);

  const [items, total] = await prisma.$transaction([
    prisma.reportJob.findMany({
      where,
      orderBy: { createdAt: "desc" },
      skip: (page - 1) * pageSize,
      take: pageSize,
      include: {
        theme: { select: { name: true } },
        product: { select: { name: true } },
      },
    }),
    prisma.reportJob.count({ where }),
  ]);

  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  return {
    items,
    pagination: {
      page,
      page_size: pageSize,
      total,
      total_pages: totalPages,
    },
  };
}

/**
 * 校验任务是否允许被删除（仅终态：completed/review_required/failed/content_failed/template_failed/cancelled）。
 */
export function isDeletableStatus(status: ReportJobStatus): boolean {
  return (FINAL_STATUSES as readonly string[]).includes(status) || status === "cancelled";
}

/**
 * 写入软删除标记并清空产物 URL，同时删除 Artifact 元数据。
 * 不会触碰任务事件，便于审计。
 */
export async function softDeleteReportJob(
  jobId: string,
  deletedById: string,
) {
  return prisma.$transaction(async (tx) => {
    await tx.artifact.deleteMany({ where: { reportJobId: jobId } });
    return tx.reportJob.update({
      where: { id: jobId },
      data: {
        deletedAt: new Date(),
        deletedById,
        contentJsonUrl: null,
        outputDocxUrl: null,
        diagnosticsUrl: null,
      },
    });
  });
}

/**
 * 通过幂等 request_id 查找已存在的重试任务。
 */
export async function findRetryJobByRequestId(requestId: string) {
  return prisma.reportJob.findFirst({
    where: { retryRequestId: requestId, deletedAt: null },
  });
}

/**
 * 在事务内创建重试任务：重新读取来源任务、校验状态、写入新任务和两条关联事件。
 * 唯一键冲突时查询并返回已有任务。
 */
export async function createRetryReportJob(
  sourceJobId: string,
  requestId: string,
) {
  // 幂等：先查是否已存在相同 requestId 的任务
  const existing = await findRetryJobByRequestId(requestId);
  if (existing) {
    return { ok: true as const, job: existing, idempotent: true as const };
  }

  return prisma.$transaction(async (tx) => {
    const source = await tx.reportJob.findFirst({
      where: { id: sourceJobId, deletedAt: null },
    });
    if (!source) {
      return { ok: false as const, error: "SOURCE_NOT_FOUND" as const };
    }

    const sourceStatus = source.status as string;
    const retryableStatuses = ["failed", "content_failed", "template_failed"];
    if (!retryableStatuses.includes(sourceStatus)) {
      return { ok: false as const, error: "NOT_RETRYABLE" as const };
    }

    const input = buildRetryCreateInput(source as unknown as RetrySourceJob, requestId);

    let newJob;
    try {
      newJob = await tx.reportJob.create({
        data: {
          ...input,
          jobInputs: toPrismaJsonOptional(input.jobInputs) as unknown as Prisma.InputJsonValue | undefined,
          requirementsSnapshot: toPrismaJsonOptional(input.requirementsSnapshot) as unknown as Prisma.InputJsonValue | undefined,
        },
      });
    } catch (e) {
      // 极端竞态：前查询未命中但插入时冲突
      if (e instanceof Prisma.PrismaClientKnownRequestError && e.code === "P2002") {
        const raced = await findRetryJobByRequestId(requestId);
        if (raced) {
          return { ok: true as const, job: raced, idempotent: true as const };
        }
      }
      throw e;
    }

    // 写入两条关联事件
    await tx.reportJobEvent.createMany({
      data: [
        {
          reportJobId: newJob.id,
          phase: "retry",
          level: "info",
          message: `从任务 ${sourceJobId} 重新生成`,
        },
        {
          reportJobId: sourceJobId,
          phase: "retry",
          level: "info",
          message: `已创建重试任务 ${newJob.id}`,
        },
      ],
    });

    return { ok: true as const, job: newJob, idempotent: false as const };
  });
}
