import { prisma } from "@/server/db";
import { newRequestId, ok } from "@/server/http";

export async function GET() {
  const requestId = newRequestId();
  const userId = "dev-system-user";

  const [themes, products] = await Promise.all([
    prisma.reportTheme.findMany({
      where: { status: "active" },
      orderBy: { name: "asc" },
      select: {
        id: true,
        name: true,
        description: true,
        productId: true,
      },
    }),
    prisma.product.findMany({
      orderBy: { name: "asc" },
      include: { defaultTheme: { select: { id: true, name: true } } },
    }),
  ]);

  return ok({ themes, products }, requestId);
}
