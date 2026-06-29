import { prisma } from "@/server/db";

export async function createTemplate(input: {
  name: string;
  description?: string;
  createdById: string;
}) {
  return prisma.template.create({
    data: {
      name: input.name,
      description: input.description,
      createdById: input.createdById,
    },
  });
}

export async function findTemplateById(templateId: string) {
  return prisma.template.findUnique({
    where: { id: templateId },
    include: { versions: true, currentVersion: true },
  });
}

export async function listTemplates(userId: string, limit = 50) {
  return prisma.template.findMany({
    where: { createdById: userId },
    orderBy: { updatedAt: "desc" },
    take: limit,
    include: {
      currentVersion: true,
      versions: { orderBy: { version: "desc" }, take: 1 },
    },
  });
}

export async function createTemplateVersion(input: {
  templateId: string;
  version: number;
  fileUrl: string;
  manifest?: unknown;
  placeholderSchema?: unknown;
  preflightStatus?: string;
}) {
  return prisma.templateVersion.create({
    data: {
      templateId: input.templateId,
      version: input.version,
      fileUrl: input.fileUrl,
      manifest: input.manifest as never,
      placeholderSchema: input.placeholderSchema as never,
      preflightStatus: input.preflightStatus,
    },
    include: { template: true },
  });
}

export async function findTemplateVersionById(versionId: string) {
  return prisma.templateVersion.findUnique({
    where: { id: versionId },
    include: { placeholders: true, template: true },
  });
}

export async function updateTemplateVersionStatus(
  versionId: string,
  status: "draft" | "published" | "archived",
  publishedAt?: Date,
) {
  return prisma.templateVersion.update({
    where: { id: versionId },
    data: { status, publishedAt },
  });
}

export async function setTemplateCurrentVersion(
  templateId: string,
  versionId: string,
) {
  return prisma.template.update({
    where: { id: templateId },
    data: { currentVersionId: versionId },
  });
}

export async function updateTemplate(
  templateId: string,
  data: { name?: string; description?: string },
) {
  return prisma.template.update({
    where: { id: templateId },
    data,
  });
}
