import { notFound } from "next/navigation";

import { prisma } from "@/server/db";
import { buildReportWorkspace } from "@/server/report-workspace/build-workspace";

import ReportWorkbench from "./report-workbench";

export default async function ReportDetailPage({
  params,
}: {
  params: Promise<{ jobId: string }>;
}) {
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

  if (!job) notFound();

  const workspace = await buildReportWorkspace(job);

  return <ReportWorkbench initialWorkspace={workspace} />;
}
