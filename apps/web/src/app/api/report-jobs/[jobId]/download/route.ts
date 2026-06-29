import { newRequestId } from "@/server/http";
import { findReportJobById } from "@/server/report-jobs/repository";
import { readArtifact } from "@/server/storage";

import { handleDownload } from "./handler";

export async function GET(
  _request: Request,
  { params }: { params: Promise<{ jobId: string }> },
) {
  const requestId = newRequestId();
  const { jobId } = await params;
  return handleDownload(jobId, requestId, {
    findJob: (id) => findReportJobById(id),
    readFile: (pathOrUrl) => readArtifact(pathOrUrl),
  });
}
