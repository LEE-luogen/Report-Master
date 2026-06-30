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

  // Enrich each template version with profile/renderer info from capability.
  // Drop any published version whose capability is missing or invalid so that
  // the wizard never offers an incompatible template.
  const enriched = templates.map((t) => ({
    ...t,
    versions: t.versions
      .filter((v) => isValidCapability(v.capability))
      .map((v) => {
        const cap = v.capability as Record<string, unknown>;
        const accepts = cap.accepts as Record<string, unknown> | undefined;
        return {
          ...v,
          profile_id: accepts?.profile_id ?? null,
          profile_version: accepts?.profile_version_range ?? null,
          renderer_id: cap.renderer_id ?? null,
          requires_key_issue_selection: hasKeyIssueRequirement(cap),
        };
      }),
  }));

  return ok({ templates: enriched }, requestId);
}

function hasKeyIssueRequirement(cap: Record<string, unknown>): boolean {
  const reqs = cap.input_requirements as Array<Record<string, unknown>> | undefined;
  if (!Array.isArray(reqs)) return false;
  const keyIssue = reqs.find((r) => r.key === "key_issue_question_refs");
  return keyIssue?.required === true;
}

function isValidCapability(value: unknown): value is Record<string, unknown> {
  if (value === null || typeof value !== "object" || Array.isArray(value)) {
    return false;
  }
  const cap = value as Record<string, unknown>;
  return (
    typeof cap.renderer_id === "string" &&
    typeof cap.accepts === "object" &&
    cap.accepts !== null &&
    typeof (cap.accepts as Record<string, unknown>).profile_id === "string"
  );
}
