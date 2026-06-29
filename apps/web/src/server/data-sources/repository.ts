import { prisma } from "@/server/db";

export async function createDataSource(input: {
  originalFilename: string;
  fileUrl: string;
  createdById: string;
}) {
  return prisma.dataSource.create({
    data: {
      originalFilename: input.originalFilename,
      fileUrl: input.fileUrl,
      createdById: input.createdById,
    },
  });
}

export async function findDataSourceById(dataSourceId: string) {
  return prisma.dataSource.findUnique({
    where: { id: dataSourceId },
  });
}

export async function listDataSources(userId: string, limit = 50) {
  return prisma.dataSource.findMany({
    where: { createdById: userId },
    orderBy: { createdAt: "desc" },
    take: limit,
  });
}

export async function updateDataSourceParseStatus(
  dataSourceId: string,
  status: "uploaded" | "parsing" | "parsed" | "failed",
  extra?: {
    parsedJsonUrl?: string;
    questionCount?: number;
    sampleSize?: number;
  },
) {
  return prisma.dataSource.update({
    where: { id: dataSourceId },
    data: { parseStatus: status, ...extra },
  });
}
