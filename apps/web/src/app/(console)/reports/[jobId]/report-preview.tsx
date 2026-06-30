"use client";

import { forwardRef } from "react";

import type {
  PreviewBlock,
  WorkbenchPreview,
  WorkbenchTimelineStep,
} from "@/server/report-workspace/types";

import ReportGenerationLoader from "./report-generation-loader";

interface ReportPreviewProps {
  preview: WorkbenchPreview;
  highlightedAnchorId: string | null;
  status: string;
  isRunning?: boolean;
  steps?: WorkbenchTimelineStep[];
}

const ReportPreview = forwardRef<HTMLDivElement, ReportPreviewProps>(
  function ReportPreview(
    { preview, highlightedAnchorId, status, isRunning = false, steps = [] },
    ref,
  ) {
    const isStreamingDraft =
      preview.mode === "draft" || status === "generating_content" || status === "parsing";

    const shouldShowLoader =
      isRunning &&
      preview.blocks.length === 0 &&
      (status === "queued" || status === "parsing" || status === "generating_content");

    return (
      <div
        ref={ref}
        className="flex-1 overflow-y-auto px-6 py-5"
        data-testid="report-preview-scroll"
      >
        {preview.notice && (
          <div className="mb-4 rounded-md bg-[var(--muted-soft)] px-3 py-2 text-xs text-[var(--ink-3)]">
            {preview.notice}
          </div>
        )}
        {shouldShowLoader ? (
          <ReportGenerationLoader steps={steps} />
        ) : preview.blocks.length === 0 ? (
          <EmptyPreview status={status} />
        ) : (
          <div className="w-full max-w-[960px] mx-auto px-4 sm:px-8">
            {preview.blocks.map((block) => (
              <PreviewBlockView
                key={block.id}
                block={block}
                highlighted={highlightedAnchorId === block.id}
              />
            ))}
            {isStreamingDraft && (
              <span
                aria-hidden
                className="ml-0.5 inline-block h-4 w-0.5 animate-pulse bg-[var(--brand)] align-middle motion-reduce:animate-none"
              />
            )}
          </div>
        )}
      </div>
    );
  },
);

function EmptyPreview({ status }: { status: string }) {
  let text = "Agent 正在准备报告内容，请稍候";
  if (status === "queued" || status === "draft") {
    text = "Agent 尚未启动，报告正文将在生成开始后展示";
  } else if (
    status === "failed" ||
    status === "content_failed" ||
    status === "template_failed"
  ) {
    text = "本次生成在收到草稿前已失败，未能保留正文";
  }
  return (
    <div className="flex h-full min-h-[200px] flex-col items-center justify-center gap-2 py-16 text-sm text-[var(--ink-4)]">
      {text}
    </div>
  );
}

function PreviewBlockView({
  block,
  highlighted,
}: {
  block: PreviewBlock;
  highlighted: boolean;
}) {
  const baseHighlight = highlighted
    ? "scroll-mt-8 rounded-md bg-[var(--warning-soft)] ring-1 ring-[#FED7AA] -mx-2 px-2"
    : "scroll-mt-8";
  if (block.type === "heading") {
    if (block.level === 2) {
      return (
        <h2
          id={block.id}
          className={`mt-8 mb-3 border-b border-[var(--border-soft)] pb-2 text-base font-semibold leading-snug text-[var(--ink)] ${baseHighlight}`}
        >
          {block.text}
        </h2>
      );
    }
    if (block.level === 3) {
      return (
        <h3
          id={block.id}
          className={`mt-6 mb-2 text-sm font-semibold text-[var(--ink-2)] ${baseHighlight}`}
        >
          {block.text}
        </h3>
      );
    }
    if (block.level === 4) {
      return (
        <h4
          id={block.id}
          className={`mt-5 mb-2 text-sm font-medium text-[var(--ink-2)] ${baseHighlight}`}
        >
          {block.text}
        </h4>
      );
    }
    return (
      <h1
        id={block.id}
        className={`mt-8 mb-4 text-lg font-semibold text-[var(--ink)] ${baseHighlight}`}
      >
        {block.text}
      </h1>
    );
  }
  if (block.type === "paragraph") {
    return (
      <p
        id={block.id}
        className={`mb-3 whitespace-pre-wrap text-sm leading-7 text-[var(--ink-2)] ${baseHighlight}`}
      >
        {block.text}
      </p>
    );
  }
  // table
  return (
    <div id={block.id} className={`my-4 overflow-x-auto ${baseHighlight}`}>
      <table className="w-full border-collapse text-sm">
        <thead>
          <tr className="bg-[var(--muted-soft)] text-left text-[var(--ink-3)]">
            {block.columns.map((c, i) => (
              <th key={i} className="border-b border-[var(--border-soft)] px-3 py-2 font-medium">
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {block.rows.map((row, ri) => (
            <tr key={ri} className="border-b border-[var(--border-soft)]">
              {row.map((cell, ci) => (
                <td key={ci} className="px-3 py-2 text-[var(--ink-2)]">
                  {String(cell)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default ReportPreview;
