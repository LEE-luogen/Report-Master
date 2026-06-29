import { prisma } from "@/server/db";
import TemplateListClient from "./template-list-client";

export default async function TemplatesPage() {
  const userId = "dev-system-user";

  const templates = await prisma.template.findMany({
    where: { createdById: userId },
    orderBy: { updatedAt: "desc" },
    include: {
      currentVersion: true,
      versions: { orderBy: { version: "desc" }, take: 1 },
      _count: { select: { versions: true } },
    },
  });

  return <TemplateListClient templates={templates} />;
}
