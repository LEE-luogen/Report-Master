"use client";

import {
  CheckCircle2,
  Circle,
  Loader2,
  AlertTriangle,
  XCircle,
} from "lucide-react";

import type {
  WorkbenchStepStatus,
  WorkbenchTimelineStep,
} from "@/server/report-workspace/types";

function StepNode({ status }: { status: WorkbenchStepStatus }) {
  if (status === "completed") {
    return (
      <span
        aria-hidden
        className="flex h-6 w-6 items-center justify-center rounded-full bg-[var(--success)] text-white"
      >
        <CheckCircle2 className="h-3.5 w-3.5" />
      </span>
    );
  }
  if (status === "active") {
    return (
      <span
        aria-hidden
        className="flex h-6 w-6 items-center justify-center rounded-full bg-[var(--brand)] text-white"
      >
        <Loader2 className="h-3.5 w-3.5 animate-spin motion-reduce:animate-none" />
      </span>
    );
  }
  if (status === "warning") {
    return (
      <span
        aria-hidden
        className="flex h-6 w-6 items-center justify-center rounded-full bg-[var(--warning)] text-white"
      >
        <AlertTriangle className="h-3.5 w-3.5" />
      </span>
    );
  }
  if (status === "failed") {
    return (
      <span
        aria-hidden
        className="flex h-6 w-6 items-center justify-center rounded-full bg-[var(--danger)] text-white"
      >
        <XCircle className="h-3.5 w-3.5" />
      </span>
    );
  }
  return (
    <span
      aria-hidden
      className="flex h-6 w-6 items-center justify-center rounded-full border border-[var(--border)] bg-white"
    >
      <Circle className="h-2 w-2 text-[var(--ink-5)]" />
    </span>
  );
}

const STATUS_LABEL: Record<WorkbenchStepStatus, string> = {
  pending: "未开始",
  active: "进行中",
  completed: "已完成",
  warning: "已完成（有警告）",
  failed: "失败",
};

export default function ReportTimeline({
  steps,
}: {
  steps: WorkbenchTimelineStep[];
}) {
  return (
    <ol className="flex flex-col" aria-label="生成进度">
      {steps.map((step, i) => {
        const isLast = i === steps.length - 1;
        const labelColor =
          step.status === "active"
            ? "text-[var(--brand-hover)]"
            : step.status === "completed"
            ? "text-[var(--ink-2)]"
            : step.status === "failed"
            ? "text-[var(--danger)]"
            : step.status === "warning"
            ? "text-[var(--warning)]"
            : "text-[var(--ink-4)]";
        const lineClass =
          step.status === "completed"
            ? "bg-[var(--success)]/40"
            : step.status === "active"
            ? "bg-[var(--brand)]/30"
            : step.status === "failed"
            ? "bg-[var(--danger)]/30"
            : "bg-[var(--border)]";
        return (
          <li key={step.id} className="flex gap-3">
            <div className="flex flex-col items-center">
              <StepNode status={step.status} />
              {!isLast && <div className={`mt-1 min-h-4 w-px flex-1 ${lineClass}`} />}
            </div>
            <div className="pb-4 flex-1 min-w-0">
              <div className="flex items-baseline gap-2">
                <span className={`text-sm font-medium leading-5 ${labelColor}`}>
                  {step.name}
                </span>
                <span className="text-[11px] text-[var(--ink-5)]">
                  {STATUS_LABEL[step.status]}
                </span>
              </div>
              <div className="mt-0.5 text-xs leading-5 text-[var(--ink-4)]">
                {step.message ?? step.description}
              </div>
            </div>
          </li>
        );
      })}
    </ol>
  );
}
