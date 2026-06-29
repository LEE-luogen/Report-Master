import { fail, newRequestId, ok } from "@/server/http";
import { findReportJobById } from "@/server/report-jobs/repository";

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
  return ok(
    {
      status: job.status,
      errorCode: job.errorCode,
      errorMessage: job.errorMessage,
      events: job.events,
      timings: job.timings,
    },
    requestId,
  );
}
