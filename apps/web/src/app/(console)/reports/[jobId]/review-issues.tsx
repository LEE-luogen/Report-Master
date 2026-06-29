"use client";

import { AlertTriangle } from "lucide-react";

import type { WorkbenchReviewIssue } from "@/server/report-workspace/types";

export default function ReviewIssues({
  issues,
  activeId,
  onSelect,
}: {
  issues: WorkbenchReviewIssue[];
  activeId: string | null;
  onSelect: (issue: WorkbenchReviewIssue) => void;
}) {
  if (issues.length === 0) return null;
  return (
    <section className="border-t border-[var(--border)] px-5 py-4">
      <div className="mb-3 flex items-center gap-2">
        <AlertTriangle aria-hidden className="h-3.5 w-3.5 text-[var(--warning)]" />
        <h3 className="text-xs font-semibold text-[var(--warning)]">
          待复核问题（{issues.length}）
        </h3>
      </div>
      <ul className="flex flex-col gap-2">
        {issues.map((issue) => {
          const clickable = Boolean(issue.anchorId);
          const isActive = activeId === issue.id;
          const className =
            "w-full text-left rounded-md border px-3 py-2 transition-colors " +
            (isActive
              ? "border-[#FED7AA] bg-[var(--warning-soft)]"
              : "border-[var(--border-soft)] bg-white hover:border-[#FED7AA] hover:bg-[var(--warning-soft)]/60");
          const meta: string[] = [];
          if (issue.sectionNumber) meta.push(`§${issue.sectionNumber}`);
          if (issue.subtitle) meta.push(issue.subtitle);
          if (issue.questionRef) meta.push(issue.questionRef.toUpperCase());
          const metaText = meta.join(" · ");
          if (!clickable) {
            return (
              <li key={issue.id}>
                <div className={className}>
                  <div className="text-xs font-medium leading-tight text-[var(--ink-2)]">
                    {issue.message}
                  </div>
                  {metaText && (
                    <div className="mt-0.5 text-[11px] leading-tight text-[var(--ink-4)]">
                      {metaText}
                    </div>
                  )}
                  <div className="mt-1 text-[11px] text-[var(--ink-5)]">
                    无具体定位，仅作记录
                  </div>
                </div>
              </li>
            );
          }
          return (
            <li key={issue.id}>
              <button
                type="button"
                onClick={() => onSelect(issue)}
                className={className}
              >
                <div className="text-xs font-medium leading-tight text-[var(--ink-2)]">
                  {issue.message}
                </div>
                {metaText && (
                  <div className="mt-0.5 text-[11px] leading-tight text-[var(--ink-4)]">
                    {metaText}
                  </div>
                )}
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
