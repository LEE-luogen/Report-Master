"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState, useTransition } from "react";
import { Download, Trash2 } from "lucide-react";

import {
  Button,
  Dialog,
  StatusBadge,
  statusToTone,
} from "@/components/ui";

import ReportListPagination from "./report-list-pagination";
import ReportLoadingSkeleton from "./report-loading-skeleton";
import ReportRowActions from "./report-row-actions";

const BUSINESS_STATUS_LABELS: Record<string, string> = {
  pending: "待处理",
  processing: "处理中",
  review_required: "待审核",
  completed: "已完成",
  failed: "失败",
  content_failed: "内容失败",
  template_failed: "排版失败",
  cancelled: "已取消",
};

const DOWNLOADABLE_STATUSES = new Set(["completed", "review_required"]);
const DELETABLE_STATUSES = new Set([
  "completed",
  "review_required",
  "failed",
  "content_failed",
  "template_failed",
  "cancelled",
]);

interface ReportJobItem {
  id: string;
  title: string;
  status: string;
  region: string;
  createdAt: Date;
  outputDocxUrl: string | null;
  theme: { name: string };
  product: { name: string };
}

interface PaginationInfo {
  page: number;
  page_size: number;
  total: number;
  total_pages: number;
}

function formatTime(iso: Date) {
  const d = new Date(iso);
  return `${d.getMonth() + 1}月${d.getDate()}日 ${d
    .getHours()
    .toString()
    .padStart(2, "0")}:${d.getMinutes().toString().padStart(2, "0")}`;
}

function getAriaLabel(title: string) {
  return "选择\u300c" + title + "\u300d";
}

export default function ReportListClient({
  items,
  pagination,
  pageSizeOptions,
}: {
  items: ReportJobItem[];
  pagination: PaginationInfo;
  pageSizeOptions: number[];
}) {
  const router = useRouter();
  const [, startTransition] = useTransition();

  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
  const [deleteConfirmOpen, setDeleteConfirmOpen] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [downloadProgress, setDownloadProgress] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  // 加载状态判定：数据到达后延迟一小段时间确保内容已渲染
  useEffect(() => {
    if (items.length > 0 || pagination.total === 0) {
      // 使用 requestAnimationFrame 确认 DOM 已更新
      requestAnimationFrame(() => {
        requestAnimationFrame(() => {
          setIsLoading(false);
        });
      });
    }
  }, [items, pagination.total]);

  const pageIds = items.map((i) => i.id);
  const selectedOnPage = items.filter((i) => selectedIds.has(i.id));
  const allPageSelected =
    pageIds.length > 0 && pageIds.every((id) => selectedIds.has(id));

  const downloadableSelected = selectedOnPage.filter(
    (i) =>
      DOWNLOADABLE_STATUSES.has(i.status) && Boolean(i.outputDocxUrl),
  );

  const deletableSelected = selectedOnPage.filter((i) =>
    DELETABLE_STATUSES.has(i.status),
  );

  const toggleSelectAll = useCallback(() => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (allPageSelected) {
        pageIds.forEach((id) => next.delete(id));
      } else {
        pageIds.forEach((id) => next.add(id));
      }
      return next;
    });
  }, [allPageSelected, pageIds]);

  const toggleRow = useCallback((id: string) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }, []);

  const handleBatchDownload = useCallback(async () => {
    if (downloadableSelected.length === 0) return;
    setDownloadProgress("\u5373\u5c06\u4e0b\u8f7d " + downloadableSelected.length + " \u4efd\u62a5\u544a\u2026");

    for (let i = 0; i < downloadableSelected.length; i++) {
      const job = downloadableSelected[i];
      setDownloadProgress(
        "\u6b63\u5728\u4e0b\u8f7d\u7b2c " + (i + 1) + "/" + downloadableSelected.length + " \u4efd\u62a5\u544a\u2026"
      );
      try {
        const res = await fetch("/api/report-jobs/" + job.id + "/download");
        if (!res.ok) continue;
        const blob = await res.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = (job.title || "\u62a5\u544a") + ".docx";
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        URL.revokeObjectURL(url);
      } catch {
        /* ignore */
      }
      if (i < downloadableSelected.length - 1) {
        await new Promise((r) => setTimeout(r, 300));
      }
    }

    setDownloadProgress(null);
  }, [downloadableSelected]);

  const openBatchDelete = useCallback(() => {
    setDeleteError(null);
    setDeleteConfirmOpen(true);
  }, []);

  const handleBatchDelete = useCallback(async () => {
    setDeleting(true);
    setDeleteError(null);

    let successCount = 0;
    let failCount = 0;

    for (const job of deletableSelected) {
      try {
        const res = await fetch("/api/report-jobs/" + job.id, { method: "DELETE" });
        if (res.ok) successCount++;
        else failCount++;
      } catch {
        failCount++;
      }
    }

    setDeleting(false);
    setDeleteConfirmOpen(false);
    setSelectedIds(new Set());

    if (failCount > 0) {
      setDeleteError(
        "\u5df2\u5220\u9664 " + successCount + " \u9879\uff0c" + failCount + " \u9879\u5220\u9664\u5931\u8d25",
      );
    }

    startTransition(() => router.refresh());
  }, [deletableSelected, router, startTransition]);

  const hasSelection = selectedOnPage.length > 0;
  const batchLabel = "\u6279\u91cf\u4e0b\u8f7d\uff08" + downloadableSelected.length + "\uff09";
  const deleteLabel = "\u6279\u91cf\u5220\u9664\uff08" + deletableSelected.length + "\uff09";
  const selectedCount = String(selectedOnPage.length);

  // 加载状态：显示骨架动效
  if (isLoading) {
    return <ReportLoadingSkeleton />;
  }

  return (
    <div>
      {hasSelection ? (
        <div className="flex items-center gap-3 rounded-lg border border-[var(--brand)]/30 bg-[var(--brand-soft)] px-4 py-2.5">
          <span className="text-sm text-[var(--ink-2)]">
            已选 <strong>{selectedCount}</strong> 项
          </span>
          <div className="ml-auto flex items-center gap-2">
            <Button
              variant="secondary"
              size="sm"
              disabled={downloadableSelected.length === 0}
              onClick={handleBatchDownload}
            >
              <Download className="mr-1.5 h-3.5 w-3.5" />
              {downloadProgress ?? batchLabel}
            </Button>
            <Button
              variant="danger"
              size="sm"
              disabled={deletableSelected.length === 0}
              onClick={openBatchDelete}
            >
              <Trash2 className="mr-1.5 h-3.5 w-3.5" />
              {deleteLabel}
            </Button>
            <button
              type="button"
              onClick={() => setSelectedIds(new Set())}
              className="text-xs text-[var(--ink-4)] hover:text-[var(--ink-2)]"
            >
              取消选择
            </button>
          </div>
        </div>
      ) : null}

      <div className="rounded-xl border border-[var(--border)] bg-white">
        <div className="hidden md:block overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="border-b border-[var(--border)] bg-[var(--muted-soft)]">
              <tr className="text-left text-xs font-medium text-[var(--ink-3)]">
                <th className="w-10 px-3 py-2.5">
                  <input
                    type="checkbox"
                    checked={allPageSelected}
                    onChange={toggleSelectAll}
                    aria-label="全选当前页"
                    className="h-4 w-4 rounded border-[var(--border)] text-[var(--brand)] focus:ring-[var(--brand)]"
                  />
                </th>
                <th className="px-3 py-2.5">标题</th>
                <th className="px-3 py-2.5">主题</th>
                <th className="px-3 py-2.5">品种</th>
                <th className="px-3 py-2.5">地区</th>
                <th className="px-3 py-2.5">状态</th>
                <th className="px-3 py-2.5">创建时间</th>
                <th className="px-3 py-2.5 text-right">操作</th>
              </tr>
            </thead>
            <tbody>
              {items.length === 0
                ? <NoMatchRow colSpan={8} />
                : items.map((job) => (
                    <TableRow
                      key={job.id}
                      job={job}
                      checked={selectedIds.has(job.id)}
                      onToggle={() => toggleRow(job.id)}
                      isOnlyItemOnPage={items.length === 1}
                      page={pagination.page}
                    />
                  ))}
            </tbody>
          </table>
        </div>

        <ul className="flex flex-col gap-3 p-3 md:hidden">
          {items.length === 0
            ? <li className="px-4 py-8 text-center text-sm text-[var(--ink-4)]">没有匹配的报告记录</li>
            : items.map((job) => (
                <li
                  key={job.id}
                  className="rounded-lg border border-[var(--border)] bg-white px-4 py-3"
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <Link
                        href={"/reports/" + job.id}
                        className="block truncate text-sm font-medium text-[var(--ink)] hover:text-[var(--brand)]"
                      >
                        {job.title}
                      </Link>
                      <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-xs text-[var(--ink-3)]">
                        <span>{job.product.name}</span>
                        <span>·</span>
                        <span className="truncate">{job.theme.name}</span>
                      </div>
                      <div className="mt-0.5 text-xs text-[var(--ink-4)]">
                        {job.region + " · " + formatTime(job.createdAt)}
                      </div>
                    </div>
                    <StatusBadge tone={statusToTone(job.status)}>
                      {BUSINESS_STATUS_LABELS[job.status] ?? job.status}
                    </StatusBadge>
                  </div>
                  <div className="mt-3">
                    <ReportRowActions
                      jobId={job.id}
                      status={job.status}
                      hasOutput={Boolean(job.outputDocxUrl)}
                      isOnlyItemOnPage={items.length === 1}
                      page={pagination.page}
                    />
                  </div>
                </li>
              ))}
        </ul>

        {pagination.total > 0 ? (
          <ReportListPagination
            page={pagination.page}
            pageSize={pagination.page_size}
            total={pagination.total}
            totalPages={pagination.total_pages}
            pageSizeOptions={pageSizeOptions}
          />
        ) : null}
      </div>

      <Dialog
        open={deleteConfirmOpen}
        onClose={() => !deleting && setDeleteConfirmOpen(false)}
        title="确认批量删除报告？"
        description={
          "将永久删除选中的 " + deletableSelected.length + " 份报告，删除后无法恢复。"
        }
        size="sm"
        footer={
          <div>
            <Button
              variant="secondary"
              size="sm"
              disabled={deleting}
              onClick={() => setDeleteConfirmOpen(false)}
            >
              取消
            </Button>
            <Button
              variant="danger"
              size="sm"
              disabled={deleting}
              onClick={handleBatchDelete}
            >
              {deleting ? "删除中…" : "确认删除 " + deletableSelected.length + " 项"}
            </Button>
          </div>
        }
      >
        {deleteError ? (
          <div className="rounded-md bg-[var(--danger-soft)] px-3 py-2 text-xs text-[var(--danger)]">
            {deleteError}
          </div>
        ) : null}
      </Dialog>
    </div>
  );
}

// ── Sub-components ──

function NoMatchRow({ colSpan }: { colSpan: number }) {
  return (
    <tr>
      <td
        colSpan={colSpan}
        className="px-5 py-12 text-center text-sm text-[var(--ink-4)]"
      >
        没有匹配的报告记录
      </td>
    </tr>
  );
}

function TableRow({
  job,
  checked,
  onToggle,
  isOnlyItemOnPage,
  page,
}: {
  job: ReportJobItem;
  checked: boolean;
  onToggle: () => void;
  isOnlyItemOnPage: boolean;
  page: number;
}) {
  return (
    <tr className="border-b border-[var(--border-soft)] last:border-0 hover:bg-[var(--muted-soft)]">
      <td className="px-3 py-3">
        <input
          type="checkbox"
          checked={checked}
          onChange={onToggle}
          aria-label={getAriaLabel(job.title)}
          className="h-4 w-4 rounded border-[var(--border)] text-[var(--brand)] focus:ring-[var(--brand)]"
        />
      </td>
      <td className="max-w-[200px] truncate px-3 py-3 font-medium text-[var(--ink)]">
        <Link
          href={"/reports/" + job.id}
          className="hover:text-[var(--brand)]"
        >
          {job.title}
        </Link>
      </td>
      <td className="max-w-[140px] truncate px-3 py-3 text-[var(--ink-2)]">
        {job.theme.name}
      </td>
      <td className="px-3 py-3 text-[var(--ink-2)]">
        {job.product.name}
      </td>
      <td className="px-3 py-3 text-[var(--ink-2)]">
        {job.region}
      </td>
      <td className="px-3 py-3">
        <StatusBadge tone={statusToTone(job.status)}>
          {BUSINESS_STATUS_LABELS[job.status] ?? job.status}
        </StatusBadge>
      </td>
      <td className="px-3 py-3 text-[var(--ink-3)]">
        {formatTime(job.createdAt)}
      </td>
      <td className="px-3 py-3">
        <div className="flex justify-end">
          <ReportRowActions
            jobId={job.id}
            status={job.status}
            hasOutput={Boolean(job.outputDocxUrl)}
            isOnlyItemOnPage={isOnlyItemOnPage}
            page={page}
            compact={true}
          />
        </div>
      </td>
    </tr>
  );
}
