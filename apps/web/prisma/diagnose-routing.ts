/**
 * 一次性诊断脚本：检查 report_jobs 和 template_versions 的路由字段完整性。
 *
 * 用法:
 *   cd apps/web
 *   npx tsx prisma/diagnose-routing.ts
 */
import "dotenv/config";
import { PrismaClient } from "@prisma/client";

const prisma = new PrismaClient();

async function main() {
  console.log("=== 路由字段完整性诊断 ===\n");

  // 1. report_jobs
  const jobsNullProfile = await prisma.reportJob.count({
    where: { profileId: null },
  });
  const jobsNullRenderer = await prisma.reportJob.count({
    where: { rendererId: null },
  });
  const jobsTotal = await prisma.reportJob.count();
  console.log(
    `report_jobs: 总数=${jobsTotal} | profileId IS NULL=${jobsNullProfile} | rendererId IS NULL=${jobsNullRenderer}`,
  );

  if (jobsNullProfile > 0 || jobsNullRenderer > 0) {
    const sample = await prisma.reportJob.findMany({
      where: {
        OR: [{ profileId: null }, { rendererId: null }],
      },
      select: { id: true, title: true, profileId: true, rendererId: true, createdAt: true },
      take: 5,
    });
    console.log("  样本:", JSON.stringify(sample, null, 2));
  }

  // 2. template_versions（published）— capability 是 Json?，不能用 Prisma level eq null
  const [tplNullRows] = await prisma.$queryRawUnsafe<Array<{ count: bigint }>>(
    `SELECT COUNT(*)::int AS count FROM template_versions
     WHERE status = 'published'
       AND (profile_id IS NULL OR renderer_id IS NULL OR capability IS NULL)`,
  );
  const tplNull = Number(tplNullRows.count);
  const tplTotal = await prisma.templateVersion.count({ where: { status: "published" } });
  console.log(
    `\ntemplate_versions (published): 总数=${tplTotal} | profileId/rendererId/capability IS NULL=${tplNull}`,
  );

  if (tplNull > 0) {
    const sample = await prisma.$queryRawUnsafe<Array<{ id: string; profile_id: string | null; renderer_id: string | null; capability: unknown }>>(
      `SELECT id, profile_id, renderer_id, capability
       FROM template_versions
       WHERE status = 'published'
         AND (profile_id IS NULL OR renderer_id IS NULL OR capability IS NULL)
       LIMIT 5`,
    );
    console.log("  样本:", JSON.stringify(sample, null, 2));
  }

  // 3. 检查 v1 创建的任务是否缺路由字段（用 raw query 避开 Prisma Json 类型限制）
  const [v1MissingRows] = await prisma.$queryRawUnsafe<Array<{ count: bigint }>>(
    `SELECT COUNT(*)::int AS count FROM report_jobs
     WHERE profile_id IS NULL
       AND renderer_id IS NULL
       AND job_inputs IS NULL`,
  );
  const v1JobsMissing = Number(v1MissingRows.count);
  console.log(`\nv1 任务（profileId+rendererId+jobInputs 均 NULL）: ${v1JobsMissing}`);

  await prisma.$disconnect();
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
