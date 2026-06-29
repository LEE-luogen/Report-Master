import Link from "next/link";
import { FileText, Plus } from "lucide-react";

import { prisma } from "@/server/db";
import { BUSINESS_STATUS_LABELS } from "@/server/diagnostics/user-message";
import {
  ALLOWED_PAGE_SIZES,
  DEFAULT_PAGE_SIZE,
  listReportJobsPaginated,
} from "@/server/report-jobs/repository";
import { EmptyState } from "@/components/ui";

import ReportListFilters from "./report-list-filters";
import ReportListClient from "./report-list-client";

const DEV_CREATED_BY_ID = "dev-system-user";

function firstValue(value: string | string[] | undefined): string | undefined {
  if (Array.isArray(value)) return value[0];
  return value;
}

export default async function ReportsPage({
  searchParams,
}: {
  searchParams: Promise<{ [key: string]: string | string[] | undefined }>;
}) {
  const sp = await searchParams;

  const title = firstValue(sp.title)?.trim() || undefined;
  const themeId = firstValue(sp.theme_id) || undefined;
  const productId = firstValue(sp.product_id) || undefined;
  const status = firstValue(sp.status) || undefined;
  const pageRaw = Number(firstValue(sp.page) ?? 1);
  const pageSizeRaw = Number(firstValue(sp.page_size) ?? DEFAULT_PAGE_SIZE);

  const [{ items, pagination }, themes, products] = await Promise.all([
    listReportJobsPaginated(DEV_CREATED_BY_ID, {
      title,
      themeId,
      productId,
      status,
      page: pageRaw,
      pageSize: pageSizeRaw,
    }),
    prisma.reportTheme.findMany({
      orderBy: { name: "asc" },
      select: { id: true, name: true },
    }),
    prisma.product.findMany({
      orderBy: { name: "asc" },
      select: { id: true, name: true },
    }),
  ]);

  const statusOptions = Object.entries(BUSINESS_STATUS_LABELS).map(
    ([value, label]) => ({ value, label }),
  );

  const hasFilter = Boolean(title || themeId || productId || status);
  const isEmptyAll = items.length === 0 && pagination.total === 0 && !hasFilter;

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-xl font-semibold tracking-tight text-[var(--ink)]">
          报告记录
        </h1>
        <p className="mt-1 text-sm text-[var(--ink-3)]">
          查看所有报告生成任务的状态与结果，DOCX 仅在终态可下载。
        </p>
      </div>

      <ReportListFilters
        initialTitle={title ?? ""}
        initialThemeId={themeId ?? ""}
        initialProductId={productId ?? ""}
        initialStatus={status ?? ""}
        initialPageSize={pagination.page_size}
        themes={themes}
        products={products}
        statusOptions={statusOptions}
      />

      {isEmptyAll ? (
        <EmptyState
          icon={<FileText className="h-5 w-5" aria-hidden />}
          title="暂无报告记录"
          description="点击右上角「新建报告」开始一份新的任务。"
          action={
            <Link
              href="/reports/new"
              className="inline-flex h-9 items-center gap-1.5 rounded-md bg-[var(--brand)] px-3.5 text-sm font-medium text-white hover:bg-[var(--brand-hover)]"
            >
              <Plus className="h-3.5 w-3.5" aria-hidden />
              新建报告
            </Link>
          }
        />
      ) : (
        <ReportListClient
          items={items}
          pagination={pagination}
          pageSizeOptions={[...ALLOWED_PAGE_SIZES]}
        />
      )}
    </div>
  );
}
