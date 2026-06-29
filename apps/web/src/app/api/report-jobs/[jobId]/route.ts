import { prisma } from "@/server/db";
import { fail, newRequestId, ok } from "@/server/http";
import {
  findReportJobById,
  isDeletableStatus,
  softDeleteReportJob,
} from "@/server/report-jobs/repository";
import { deleteJobDirectory } from "@/server/storage";

const DEV_CREATED_BY_ID = "dev-system-user";

export async function GET(
  _request: Request,
  { params }: { params: Promise<{ jobId: string }> },
) {
  const requestId = newRequestId();
  const { jobId } = await params;
  const job = await findReportJobById(jobId);
  if (!job) {
    return fail({
      status: 404,
      code: "REPORT_JOB_NOT_FOUND",
      message: "任务不存在",
      requestId,
    });
  }
  return ok(job, requestId);
}

export async function DELETE(
  _request: Request,
  { params }: { params: Promise<{ jobId: string }> },
) {
  const requestId = newRequestId();
  const { jobId } = await params;

  // 直接查（包含 deletedAt 字段），既能判断"已删除/未删除/不存在"。
  const job = await prisma.reportJob.findUnique({
    where: { id: jobId },
    select: {
      id: true,
      status: true,
      createdById: true,
      deletedAt: true,
    },
  });

  if (!job || job.deletedAt) {
    return fail({
      status: 404,
      code: "REPORT_JOB_NOT_FOUND",
      message: "任务不存在",
      requestId,
    });
  }

  if (job.createdById !== DEV_CREATED_BY_ID) {
    return fail({
      status: 403,
      code: "REPORT_JOB_FORBIDDEN",
      message: "无权操作该任务",
      requestId,
    });
  }

  if (!isDeletableStatus(job.status)) {
    return fail({
      status: 409,
      code: "REPORT_JOB_NOT_DELETABLE",
      message: "任务尚在运行中，请待其完成后再删除",
      requestId,
    });
  }

  // 先物理删除文件目录；目录不存在按成功处理（deleteJobDirectory 用 force:true）。
  // 删除失败则不写入软删标记，允许用户重试。
  try {
    await deleteJobDirectory(jobId);
  } catch (e) {
    return fail({
      status: 500,
      code: "REPORT_JOB_DELETE_FAILED",
      message:
        e instanceof Error ? `本地文件删除失败：${e.message}` : "本地文件删除失败",
      requestId,
    });
  }

  await softDeleteReportJob(jobId, DEV_CREATED_BY_ID);

  return ok({ id: jobId, deleted: true }, requestId);
}
