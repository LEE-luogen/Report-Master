import { notFound } from "next/navigation";
import { prisma } from "@/server/db";
import PlaceholderDesignerClient from "./placeholder-designer-client";

export default async function PlaceholdersPage({
  params,
}: {
  params: Promise<{ templateId: string }>;
}) {
  const { templateId } = await params;

  const template = await prisma.template.findUnique({
    where: { id: templateId },
    include: {
      currentVersion: {
        include: { placeholders: { orderBy: { key: "asc" } } },
      },
      versions: { orderBy: { version: "desc" }, take: 5 },
    },
  });

  if (!template) notFound();

  const version = template.currentVersion ?? template.versions[0];
  if (!version) notFound();

  const placeholders = await prisma.placeholder.findMany({
    where: { templateVersionId: version.id },
    orderBy: { key: "asc" },
  });

  return (
    <PlaceholderDesignerClient
      template={template}
      version={version}
      placeholders={placeholders}
    />
  );
}
