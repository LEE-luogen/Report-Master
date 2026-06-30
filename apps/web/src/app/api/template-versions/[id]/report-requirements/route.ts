import { prisma } from "@/server/db";
import { fail, newRequestId, ok } from "@/server/http";
import { buildRequirements } from "@/server/report-profiles/requirements";
import type { TemplateCapability } from "@/server/report-profiles/types";

export async function GET(
  _request: Request,
  { params }: { params: Promise<{ id: string }> },
) {
  const requestId = newRequestId();
  const { id } = await params;

  const templateVersion = await prisma.templateVersion.findUnique({
    where: { id },
    include: { template: true },
  });

  if (!templateVersion) {
    return fail({
      status: 404,
      code: "TEMPLATE_VERSION_NOT_FOUND",
      message: `模板版本 ${id} 不存在`,
      requestId,
    });
  }

  if (templateVersion.status !== "published") {
    return fail({
      status: 400,
      code: "TEMPLATE_NOT_PUBLISHED",
      message: "模板版本未发布，无法获取任务要求",
      requestId,
    });
  }

  const capability = (templateVersion as unknown as { capability: TemplateCapability | null }).capability;
  if (!capability) {
    return fail({
      status: 400,
      code: "TEMPLATE_CAPABILITY_INVALID",
      message: "模板版本缺少能力声明（capability）",
      requestId,
    });
  }

  const result = buildRequirements(id, capability);
  if (!result.ok) {
    const statusCode =
      result.error.code === "PROFILE_NOT_FOUND"
        ? 404
        : result.error.code === "RENDERER_NOT_REGISTERED"
          ? 500
          : 400;
    return fail({
      status: statusCode,
      code: result.error.code,
      message: result.error.message,
      requestId,
    });
  }

  return ok(result.requirements, requestId);
}
