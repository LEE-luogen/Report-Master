"use client";

import { useCallback, useRef, useState } from "react";
import { AlertCircle, ChevronDown, ChevronUp, RefreshCw } from "lucide-react";
import type { UserVisibleDiagnostic } from "@/server/diagnostics/user-message";
import { ownerLabel } from "@/server/diagnostics/user-message";
import { Button, Dialog } from "@/components/ui";
import { ensureRetryRequestId, isRetryableStatus } from "@/server/report-jobs/retry";

/**
 * 报告失败诊断卡：展示业务化错误说明、下一步动作和处理人；
 * 「查看高级详情」收起原始 errorCode/errorMessage/payload。
 * 失败状态可触发「重新生成」。
 */
export default function ReportDiagnosticsPanel({
  diagnostic,
  jobId,
  jobStatus,
  onRetryCreated,
}: {
  diagnostic: UserVisibleDiagnostic;
  jobId?: string;
  jobStatus?: string;
  onRetryCreated?: (newJobId: string) => void;
}) {
  const [advanced, setAdvanced] = useState(false);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const requestIdRef = useRef<string | null>(null);

  const showRetry = jobStatus ? isRetryableStatus(jobStatus) : false;

  const handleOpenDialog = useCallback(() => {
    requestIdRef.current = crypto.randomUUID();
    setError(null);
    setDialogOpen(true);
  }, []);

  const handleCloseDialog = useCallback(() => {
    if (loading) return;
    setDialogOpen(false);
    setError(null);
  }, [loading]);

  const handleConfirm = useCallback(async () => {
    if (!jobId) return;
    const retryRequestId = ensureRetryRequestId(
      requestIdRef.current,
      () => crypto.randomUUID(),
    );
    requestIdRef.current = retryRequestId;
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(`/api/report-jobs/${jobId}/retry`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ request_id: retryRequestId }),
      });
      if (!res.ok) {
        const body = (await res.json()) as {
          error?: { message?: string };
        };
        setError(body.error?.message ?? "请求失败，请稍后再试");
        // 允许再次提交时使用新 request ID
        requestIdRef.current = null;
        return;
      }
      const body = (await res.json()) as { data?: { id?: string } };
      const newJobId = body.data?.id;
      setDialogOpen(false);
      if (newJobId && onRetryCreated) {
        onRetryCreated(newJobId);
      }
    } catch {
      setError("网络错误，请检查连接后重试");
      requestIdRef.current = null;
    } finally {
      setLoading(false);
    }
  }, [jobId, onRetryCreated]);

  const t = diagnostic.technicalDetails;
  return (
    <section className="rounded-xl border border-[#FECACA] bg-[var(--danger-soft)]">
      <div className="flex items-start gap-3 px-5 py-4">
        <AlertCircle
          className="mt-0.5 h-4 w-4 shrink-0 text-[var(--danger)]"
          aria-hidden
        />
        <div className="flex-1 min-w-0">
          <div className="text-sm font-semibold text-[#991B1B]">
            {diagnostic.title}
          </div>
          <div className="mt-1 text-sm text-[#7F1D1D]">
            {diagnostic.description}
          </div>
          <div className="mt-2 text-sm text-[#7F1D1D]">
            <span className="font-medium">下一步：</span>
            {diagnostic.action}
          </div>
          <div className="mt-1 text-xs text-[#B91C1C]">
            处理人：{ownerLabel(diagnostic.owner)}
          </div>
        </div>
        <div className="flex shrink-0 items-center gap-1.5">
          {showRetry && jobId && (
            <button
              type="button"
              onClick={handleOpenDialog}
              className="inline-flex items-center gap-1 rounded-md border border-[#FECACA] bg-white px-2.5 py-1 text-xs font-medium text-[#991B1B] hover:bg-[var(--danger-soft)]"
            >
              <RefreshCw className="h-3 w-3" aria-hidden />
              重新生成
            </button>
          )}
          <button
            type="button"
            onClick={() => setAdvanced((v) => !v)}
            aria-expanded={advanced}
            className="inline-flex shrink-0 items-center gap-1 rounded-md border border-[#FECACA] bg-white px-2.5 py-1 text-xs font-medium text-[#991B1B] hover:bg-[var(--danger-soft)]"
          >
            {advanced ? (
              <>
                收起 <ChevronUp className="h-3 w-3" aria-hidden />
              </>
            ) : (
              <>
                高级详情 <ChevronDown className="h-3 w-3" aria-hidden />
              </>
            )}
          </button>
        </div>
      </div>
      {advanced && (
        <div className="border-t border-[#FECACA] bg-white/60 px-5 py-3">
          <dl className="space-y-1 text-xs text-[#7F1D1D]">
            <DRow label="错误码" value={t.errorCode} />
            {t.errorMessage && <DRow label="原始信息" value={t.errorMessage} />}
            {t.phase && <DRow label="阶段" value={t.phase} />}
            {t.status && <DRow label="技术状态" value={t.status} />}
          </dl>
          {t.details != null && (
            <pre className="mt-2 max-h-48 overflow-auto whitespace-pre-wrap break-words rounded-md bg-white px-3 py-2 text-[11px] text-[#7F1D1D]">
              {typeof t.details === "string"
                ? t.details
                : JSON.stringify(t.details, null, 2)}
            </pre>
          )}
        </div>
      )}

      <Dialog
        open={dialogOpen}
        onClose={handleCloseDialog}
        title="重新生成报告"
        description="将复用本次报告信息、模板版本和配置快照，并再次调用模型创建一条新的报告任务。原失败记录会保留。"
        footer={
          <>
            <Button
              variant="secondary"
              size="sm"
              onClick={handleCloseDialog}
              disabled={loading}
            >
              取消
            </Button>
            <Button
              variant="danger"
              size="sm"
              loading={loading}
              onClick={handleConfirm}
            >
              {loading ? "正在创建…" : "确认重新生成"}
            </Button>
          </>
        }
      >
        {error && (
          <div className="mt-2 rounded-md bg-[var(--danger-soft)] px-3 py-2 text-sm text-[#991B1B]">
            {error}
          </div>
        )}
      </Dialog>
    </section>
  );
}

function DRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex gap-2">
      <dt className="w-16 shrink-0 text-[#B91C1C]">{label}</dt>
      <dd className="min-w-0 flex-1 break-words">{value}</dd>
    </div>
  );
}
