"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState, useTransition } from "react";
import { Download, Eye, Trash2 } from "lucide-react";
import { Button, Dialog } from "@/components/ui";

const DOWNLOADABLE_STATUSES = new Set(["completed", "review_required"]);

const DELETABLE_STATUSES = new Set([
  "completed",
  "review_required",
  "failed",
  "content_failed",
  "template_failed",
  "cancelled",
]);

export default function ReportRowActions({
  jobId,
  status,
  hasOutput,
  isOnlyItemOnPage,
  page,
  compact = false,
}: {
  jobId: string;
  status: string;
  hasOutput: boolean;
  isOnlyItemOnPage: boolean;
  page: number;
  /** compact=true 时使用图标按钮，用于桌面表格；false 用于卡片纵向布局 */
  compact?: boolean;
}) {
  const router = useRouter();
  const sp = useSearchParams();
  const [, startTransition] = useTransition();
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);

  const canDownload = DOWNLOADABLE_STATUSES.has(status) && hasOutput;
  const canDelete = DELETABLE_STATUSES.has(status);

  function refreshAfterDelete() {
    if (isOnlyItemOnPage && page > 1) {
      const params = new URLSearchParams(sp.toString());
      const prevPage = page - 1;
      if (prevPage <= 1) params.delete("page");
      else params.set("page", String(prevPage));
      const q = params.toString();
      router.push(q ? `/reports?${q}` : "/reports");
    } else {
      startTransition(() => router.refresh());
    }
  }

  async function handleConfirmDelete() {
    setDeleting(true);
    setError(null);
    try {
      const res = await fetch(`/api/report-jobs/${jobId}`, { method: "DELETE" });
      if (!res.ok) {
        let message = "删除失败";
        try {
          const body = (await res.json()) as { error?: { message?: string } };
          if (body.error?.message) message = body.error.message;
        } catch {}
        setError(message);
        setDeleting(false);
        return;
      }
      setConfirmOpen(false);
      setDeleting(false);
      refreshAfterDelete();
    } catch (e) {
      setError(e instanceof Error ? e.message : "删除失败");
      setDeleting(false);
    }
  }

  // 视图：桌面表格用图标 + tooltip；移动卡片用文字按钮
  return (
    <div className={compact ? "flex items-center gap-1" : "flex flex-wrap items-center gap-2"}>
      <Link
        href={`/reports/${jobId}`}
        aria-label="查看报告详情"
        className={
          compact
            ? "inline-flex h-8 w-8 items-center justify-center rounded-md text-[var(--ink-3)] hover:bg-[var(--muted)] hover:text-[var(--ink-2)]"
            : "inline-flex h-8 items-center gap-1.5 rounded-md border border-[var(--border)] bg-white px-3 text-xs text-[var(--ink-2)] hover:bg-[var(--muted-soft)]"
        }
        title="详情"
      >
        <Eye className="h-3.5 w-3.5" aria-hidden />
        {!compact && <span>详情</span>}
      </Link>

      {canDownload ? (
        <a
          href={`/api/report-jobs/${jobId}/download`}
          aria-label="下载 Word 报告"
          className={
            compact
              ? "inline-flex h-8 w-8 items-center justify-center rounded-md text-[var(--brand)] hover:bg-[var(--brand-soft)]"
              : "inline-flex h-8 items-center gap-1.5 rounded-md border border-[var(--border)] bg-white px-3 text-xs text-[var(--ink-2)] hover:bg-[var(--muted-soft)]"
          }
          title="下载 Word 报告"
        >
          <Download className="h-3.5 w-3.5" aria-hidden />
          {!compact && <span>下载 Word 报告</span>}
        </a>
      ) : (
        <span
          aria-disabled
          title={
            DOWNLOADABLE_STATUSES.has(status)
              ? "报告文件缺失"
              : "任务尚未生成可下载的报告"
          }
          className={
            compact
              ? "inline-flex h-8 w-8 items-center justify-center rounded-md text-[var(--ink-5)] cursor-not-allowed"
              : "inline-flex h-8 items-center gap-1.5 rounded-md border border-[var(--border)] bg-white px-3 text-xs text-[var(--ink-4)] cursor-not-allowed"
          }
        >
          <Download className="h-3.5 w-3.5" aria-hidden />
          {!compact && <span>下载 Word 报告</span>}
        </span>
      )}

      {canDelete ? (
        <button
          type="button"
          onClick={() => {
            setError(null);
            setConfirmOpen(true);
          }}
          aria-label="删除报告"
          className={
            compact
              ? "inline-flex h-8 w-8 items-center justify-center rounded-md text-[var(--danger)] hover:bg-[var(--danger-soft)]"
              : "inline-flex h-8 items-center gap-1.5 rounded-md border border-[var(--border)] bg-white px-3 text-xs text-[var(--danger)] hover:bg-[var(--danger-soft)]"
          }
          title="删除"
        >
          <Trash2 className="h-3.5 w-3.5" aria-hidden />
          {!compact && <span>删除</span>}
        </button>
      ) : (
        <span
          aria-disabled
          title="任务尚在运行中"
          className={
            compact
              ? "inline-flex h-8 w-8 items-center justify-center rounded-md text-[var(--ink-5)] cursor-not-allowed"
              : "inline-flex h-8 items-center gap-1.5 rounded-md border border-[var(--border)] bg-white px-3 text-xs text-[var(--ink-4)] cursor-not-allowed"
          }
        >
          <Trash2 className="h-3.5 w-3.5" aria-hidden />
          {!compact && <span>删除</span>}
        </span>
      )}

      <Dialog
        open={confirmOpen}
        onClose={() => !deleting && setConfirmOpen(false)}
        title="确认删除报告？"
        description="删除后无法恢复，本地报告及中间文件将永久删除。"
        size="sm"
        footer={
          <>
            <Button
              variant="secondary"
              size="sm"
              disabled={deleting}
              onClick={() => setConfirmOpen(false)}
            >
              取消
            </Button>
            <Button
              variant="danger"
              size="sm"
              disabled={deleting}
              onClick={handleConfirmDelete}
            >
              {deleting ? "删除中…" : "确认删除"}
            </Button>
          </>
        }
      >
        {error && (
          <div className="rounded-md bg-[var(--danger-soft)] px-3 py-2 text-xs text-[var(--danger)]">
            {error}
          </div>
        )}
      </Dialog>
    </div>
  );
}
