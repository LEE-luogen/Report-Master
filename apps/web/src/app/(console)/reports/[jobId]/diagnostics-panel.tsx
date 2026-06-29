"use client";

import { useState } from "react";
import { AlertCircle, ChevronDown, ChevronUp } from "lucide-react";
import type { UserVisibleDiagnostic } from "@/server/diagnostics/user-message";
import { ownerLabel } from "@/server/diagnostics/user-message";

/**
 * 报告失败诊断卡：展示业务化错误说明、下一步动作和处理人；
 * 「查看高级详情」收起原始 errorCode/errorMessage/payload。
 */
export default function ReportDiagnosticsPanel({
  diagnostic,
}: {
  diagnostic: UserVisibleDiagnostic;
}) {
  const [advanced, setAdvanced] = useState(false);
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
