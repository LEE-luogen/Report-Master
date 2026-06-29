import { prisma } from "@/server/db";
import { newRequestId, ok } from "@/server/http";

export async function GET() {
  const requestId = newRequestId();
  const userId = "dev-system-user";

  const templates = await prisma.template.findMany({
    where: { createdById: userId, status: "published" },
    orderBy: { updatedAt: "desc" },
    include: {
      currentVersion: true,
      versions: {
        where: { status: "published" },
        orderBy: { version: "desc" },
        take: 5,
      },
    },
  });

  return ok({ templates }, requestId);
}
