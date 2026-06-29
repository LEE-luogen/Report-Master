import { fail, newRequestId, ok } from "@/server/http";
import { prisma } from "@/server/db";
import { buildReportWorkspace } from "@/server/report-workspace/build-workspace";

export async function GET(
  _request: Request,
  { params }: { params: Promise<{ jobId: string }> },
) {
  const requestId = newRequestId();
  const { jobId } = await params;

  const job = await prisma.reportJob.findFirst({
    where: { id: jobId, deletedAt: null },
    include: {
      theme: true,
      product: true,
      dataSource: true,
      events: { orderBy: { createdAt: "asc" } },
    },
  });

  if (!job) {
    return fail({
      status: 404,
      code: "REPORT_JOB_NOT_FOUND",
      message: "任务不存在",
      requestId,
    });
  }

  const workspace = await buildReportWorkspace(job);
  return ok(workspace, requestId);
}
