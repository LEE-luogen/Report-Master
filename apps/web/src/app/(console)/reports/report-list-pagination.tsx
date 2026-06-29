"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { Button, Select } from "@/components/ui";

export default function ReportListPagination({
  page,
  pageSize,
  total,
  totalPages,
  pageSizeOptions,
}: {
  page: number;
  pageSize: number;
  total: number;
  totalPages: number;
  pageSizeOptions: number[];
}) {
  const router = useRouter();
  const sp = useSearchParams();

  function buildHref(next: { page?: number; pageSize?: number }): string {
    const params = new URLSearchParams(sp.toString());
    if (next.page === undefined || next.page <= 1) {
      params.delete("page");
    } else {
      params.set("page", String(next.page));
    }
    if (next.pageSize !== undefined) {
      params.set("page_size", String(next.pageSize));
    }
    const q = params.toString();
    return q ? `/reports?${q}` : "/reports";
  }

  function go(target: number) {
    if (target < 1 || target > totalPages || target === page) return;
    router.push(buildHref({ page: target }));
  }

  function changePageSize(size: number) {
    router.push(buildHref({ page: 1, pageSize: size }));
  }

  const start = total === 0 ? 0 : (page - 1) * pageSize + 1;
  const end = Math.min(page * pageSize, total);

  return (
    <div className="flex flex-col items-start gap-3 border-t border-[var(--border)] px-4 py-3 text-xs text-[var(--ink-3)] sm:flex-row sm:items-center sm:justify-between">
      <div>共 {total} 条 · 显示 {start}-{end}</div>
      <div className="flex items-center gap-3">
        <label className="flex items-center gap-1">
          <span>每页</span>
          <Select
            value={pageSize}
            onChange={(e) => changePageSize(Number(e.target.value))}
            className="!h-8 !w-auto !text-xs !pr-7"
          >
            {pageSizeOptions.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </Select>
          <span>条</span>
        </label>
        <div className="flex items-center gap-1">
          <Button
            type="button"
            variant="secondary"
            size="sm"
            onClick={() => go(page - 1)}
            disabled={page <= 1}
            aria-label="上一页"
          >
            <ChevronLeft className="h-3.5 w-3.5" aria-hidden />
          </Button>
          <span className="px-1">
            第 {page} / {totalPages} 页
          </span>
          <Button
            type="button"
            variant="secondary"
            size="sm"
            onClick={() => go(page + 1)}
            disabled={page >= totalPages}
            aria-label="下一页"
          >
            <ChevronRight className="h-3.5 w-3.5" aria-hidden />
          </Button>
        </div>
      </div>
    </div>
  );
}
