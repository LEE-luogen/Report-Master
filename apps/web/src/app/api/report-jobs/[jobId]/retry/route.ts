import { z } from "zod";

import { fail, newRequestId, ok } from "@/server/http";
import {
  createRetryReportJob,
  findReportJobById,
  updateReportJobStatus,
  addReportJobEvent,
} from "@/server/report-jobs/repository";
import {
  getReportJobQueue,
  isQueueConfigured,
} from "@/server/queue/report-jobs";
import { readArtifact } from "@/server/storage";

const RetryRequestSchema = z.object({
  request_id: z.string().uuid(),
});

const DEV_CREATED_BY_ID = "dev-system-user";

type RetryJobResult =
  | { ok: true; job: { id: string; status: string }; idempotent: boolean }
  | { ok: false; error: "SOURCE_NOT_FOUND" | "NOT_RETRYABLE" };

type RetrySource = {
  id: string;
  createdById: string;
  status: string;
  dataSource: { fileUrl: string; parseStatus: string | null } | null;
};

export interface RetryRouteDependencies {
  queueConfigured: () => boolean;
  findSourceJob: (jobId: string) => Promise<RetrySource | null>;
  readSourceArtifact: (pathOrUrl: string) => Promise<Buffer>;
  createRetryJob: (jobId: string, requestId: string) => Promise<RetryJobResult>;
  enqueue: (jobId: string) => Promise<void>;
  markFailed: (jobId: string) => Promise<void>;
  addEvent: (jobId: string) => Promise<void>;
}

const defaultDependencies: RetryRouteDependencies = {
  queueConfigured: isQueueConfigured,
  findSourceJob: findReportJobById,
  readSourceArtifact: readArtifact,
  createRetryJob: createRetryReportJob,
  enqueue: async (jobId) => {
    const queue = getReportJobQueue();
    await queue.add("report.generate", { reportJobId: jobId }, { jobId });
  },
  markFailed: async (jobId) => {
    await updateReportJobStatus(jobId, "failed", {
      failedAt: new Date(),
      errorCode: "QUEUE_ENQUEUE_FAILED",
      errorMessage: "重新生成任务入队失败",
    });
  },
  addEvent: async (jobId) => {
    await addReportJobEvent(jobId, "retry", "error", "入队失败，任务已标记为 failed");
  },
};

export function createRetryPostHandler(deps: RetryRouteDependencies) {
  return async function retryPost(
    request: Request,
    { params }: { params: Promise<{ jobId: string }> },
  ) {
  const requestId = newRequestId();
  const { jobId } = await params;

  // 1. 解析请求体
  let raw: unknown;
  try {
    raw = await request.json();
  } catch {
    return fail({
      status: 400,
      code: "INVALID_JSON",
      message: "请求体不是合法的 JSON",
      requestId,
    });
  }

  // 2. 校验 request_id
  const parsed = RetryRequestSchema.safeParse(raw);
  if (!parsed.success) {
    return fail({
      status: 422,
      code: "VALIDATION_ERROR",
      message: "request_id 必须为合法的 UUID",
      requestId,
    });
  }

  const { request_id: clientRequestId } = parsed.data;

  // 3. 检查队列配置
  if (!deps.queueConfigured()) {
    return fail({
      status: 503,
      code: "QUEUE_NOT_CONFIGURED",
      message: "REDIS_URL 未配置，无法创建异步任务",
      requestId,
    });
  }

  // 4. 检查来源任务存在且属于当前用户
  const sourceJob = await deps.findSourceJob(jobId);
  if (!sourceJob) {
    return fail({
      status: 404,
      code: "REPORT_JOB_NOT_FOUND",
      message: "原任务不存在",
      requestId,
    });
  }

  if (sourceJob.createdById !== DEV_CREATED_BY_ID) {
    return fail({
      status: 404,
      code: "REPORT_JOB_NOT_FOUND",
      message: "原任务不存在",
      requestId,
    });
  }

  // 5. 检查数据源文件可用性
  if (!sourceJob.dataSource || sourceJob.dataSource.parseStatus === "failed") {
    return fail({
      status: 409,
      code: "REPORT_JOB_DATA_SOURCE_UNAVAILABLE",
      message: "数据源文件不可用",
      requestId,
    });
  }

  try {
    await deps.readSourceArtifact(sourceJob.dataSource.fileUrl);
  } catch {
    return fail({
      status: 409,
      code: "REPORT_JOB_DATA_SOURCE_UNAVAILABLE",
      message: "数据源文件不可用",
      requestId,
    });
  }

  // 6. 创建重试任务（幂等）
  const result = await deps.createRetryJob(jobId, clientRequestId);

  if (!result.ok) {
    if (result.error === "SOURCE_NOT_FOUND") {
      return fail({
        status: 404,
        code: "REPORT_JOB_NOT_FOUND",
        message: "原任务不存在",
        requestId,
      });
    }
    if (result.error === "NOT_RETRYABLE") {
      return fail({
        status: 409,
        code: "REPORT_JOB_NOT_RETRYABLE",
        message: "该任务当前状态不允许重新生成",
        requestId,
      });
    }
    return fail({
      status: 500,
      code: "UNKNOWN_ERROR",
      message: "重新生成任务创建失败",
      requestId,
    });
  }

  // 幂等命中：返回已有任务，不再次入队
  if (result.idempotent) {
    return ok(result.job, requestId);
  }

  // 7. 入队
  const newJob = result.job;
  try {
    await deps.enqueue(newJob.id);
  } catch {
    await deps.markFailed(newJob.id);
    await deps.addEvent(newJob.id);

    return fail({
      status: 503,
      code: "QUEUE_ENQUEUE_FAILED",
      message: "重新生成任务入队失败",
      requestId,
    });
  }

  return ok(newJob, requestId);
  };
}

export const POST = createRetryPostHandler(defaultDependencies);
