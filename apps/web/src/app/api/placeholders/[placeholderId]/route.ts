import { prisma } from "@/server/db";
import { fail, newRequestId, ok } from "@/server/http";

export async function PATCH(
  request: Request,
  { params }: { params: Promise<{ placeholderId: string }> },
) {
  const requestId = newRequestId();
  const { placeholderId } = await params;

  const placeholder = await prisma.placeholder.findUnique({
    where: { id: placeholderId },
  });

  if (!placeholder) {
    return fail({
      status: 404,
      code: "NOT_FOUND",
      message: "占位符不存在",
      requestId,
    });
  }

  const body = await request.json();
  const { binding_path, required, fallback_policy, example_value } = body;

  const updated = await prisma.placeholder.update({
    where: { id: placeholderId },
    data: {
      ...(binding_path !== undefined && { bindingPath: binding_path }),
      ...(required !== undefined && { required }),
      ...(fallback_policy !== undefined && { fallbackPolicy: fallback_policy }),
      ...(example_value !== undefined && { exampleValue: example_value }),
    },
  });

  return ok(updated, requestId);
}
