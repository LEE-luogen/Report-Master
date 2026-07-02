"use client";

import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ArrowLeft,
  ChevronsDown,
  Clock,
  Download,
  FileText,
  Info,
  Loader2,
  Tag,
} from "lucide-react";

import { StatusBadge, cn, statusToTone } from "@/components/ui";
import type {
  ReportWorkspace,
  WorkbenchReviewIssue,
} from "@/server/report-workspace/types";
import { buildDraftPreview } from "./draft-preview-shim";

import ReportTimeline from "./report-timeline";
import ReportPreview from "./report-preview";
import ReportDiagnosticsPanel from "./diagnostics-panel";
import ReviewIssues from "./review-issues";
import { startStreamClient } from "./stream-client";

type MobileTab = "process" | "content";

function formatRuntime(seconds: number | null): string {
  if (seconds == null || Number.isNaN(seconds)) return "—";
  const total = Math.max(0, Math.round(seconds));
  const m = Math.floor(total / 60);
  const s = total % 60;
  if (m > 0) return `${m} 分 ${s.toString().padStart(2, "0")} 秒`;
  return `${s} 秒`;
}

function useTickingClock(running: boolean): number {
  const [tick, setTick] = useState(0);
  useEffect(() => {
    if (!running) return;
    const id = window.setInterval(() => setTick((v) => v + 1), 1000);
    return () => window.clearInterval(id);
  }, [running]);
  return tick;
}

function deriveRuntime(workspace: ReportWorkspace, _tick: number): string {
  void _tick;
  const job = workspace.job;
  if (job.totalSeconds != null) return formatRuntime(job.totalSeconds);
  if (job.startedAt) {
    const start = new Date(job.startedAt).getTime();
    const seconds = (Date.now() - start) / 1000;
    return formatRuntime(seconds);
  }
  return "—";
}

interface ReportWorkbenchProps {
  initialWorkspace: ReportWorkspace;
}

export default function ReportWorkbench({ initialWorkspace }: ReportWorkbenchProps) {
  const router = useRouter();
  const [workspace, setWorkspace] = useState<ReportWorkspace>(initialWorkspace);
  const [draftMarkdown, setDraftMarkdown] = useState<string>(
    initialWorkspace.preview.draftMarkdown ?? "",
  );
  // 草稿格式：markdown 草稿在客户端按 markdown 渐进渲染；json 草稿由服务端
  // 重建预览（workspace.preview），客户端不拼接文本。
  const [draftFormat, setDraftFormat] = useState<"markdown" | "json">(
    initialWorkspace.preview.draftFormat === "json" ? "json" : "markdown",
  );
  const [mobileTab, setMobileTab] = useState<MobileTab>("process");
  const [autoFollow, setAutoFollow] = useState(true);
  const [activeReviewId, setActiveReviewId] = useState<string | null>(null);
  const [highlightedAnchor, setHighlightedAnchor] = useState<string | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const tick = useTickingClock(workspace.isRunning);

  // 接收 SSE / 轮询事件
  useEffect(() => {
    if (!workspace.isRunning) return;
    const handle = startStreamClient(
      workspace.job.id,
      {
        onWorkspaceUpdate: (next) => {
          setWorkspace(next);
          setDraftFormat(
            next.preview.draftFormat === "json" ? "json" : "markdown",
          );
          if (next.preview.draftMarkdown) {
            setDraftMarkdown(next.preview.draftMarkdown);
          }
        },
        onDraftDelta: (offset, text, format) => {
          setDraftFormat(format);
          if (format === "json") {
            // JSON 草稿不在客户端拼接；预览由 onWorkspaceUpdate 刷新。
            return;
          }
          setDraftMarkdown((prev) => {
            if (offset === 0) return text;
            if (offset <= prev.length) {
              return prev.slice(0, offset) + text;
            }
            return prev + text;
          });
        },
        onTerminal: async () => {
          try {
            const res = await fetch(
              `/api/report-jobs/${workspace.job.id}/workspace`,
              { cache: "no-store" },
            );
            if (!res.ok) return;
            const body = (await res.json()) as { data?: ReportWorkspace };
            if (body.data) {
              setWorkspace(body.data);
              if (body.data.preview.draftMarkdown != null) {
                setDraftMarkdown(body.data.preview.draftMarkdown);
              }
            }
          } catch {
            // ignored
          }
        },
      },
      { streamingEnabled: workspace.streamingEnabled },
    );
    return () => handle.close();
  }, [workspace.isRunning, workspace.job.id, workspace.streamingEnabled]);

  // 自动跟随：内容增长时滚动到底部
  useEffect(() => {
    if (!autoFollow) return;
    const el = scrollRef.current;
    if (!el) return;
    el.scrollTop = el.scrollHeight;
  }, [draftMarkdown, workspace.preview, autoFollow]);

  const handleScroll = useCallback(() => {
    const el = scrollRef.current;
    if (!el) return;
    const atBottom =
      el.scrollHeight - el.scrollTop - el.clientHeight < 40;
    if (!atBottom && autoFollow) {
      setAutoFollow(false);
    } else if (atBottom && !autoFollow) {
      setAutoFollow(true);
    }
  }, [autoFollow]);

  const handleBackToBottom = useCallback(() => {
    setAutoFollow(true);
    const el = scrollRef.current;
    if (!el) return;
    el.scrollTo({ top: el.scrollHeight, behavior: "smooth" });
  }, []);

  // 当工作台 preview 模式为 final 时，使用最终预览；运行中或失败保留草稿。
  // markdown 草稿在客户端按增量重建；json 草稿与 degraded 直接用服务端预览。
  const previewForRender = useMemo(() => {
    if (workspace.preview.mode === "final") return workspace.preview;
    if (workspace.preview.mode === "degraded") return workspace.preview;
    const isFailed = ["failed", "content_failed", "template_failed"].includes(
      workspace.job.status,
    );
    if (draftFormat === "markdown" && draftMarkdown) {
      return buildDraftPreview(draftMarkdown, isFailed ? "partial" : "draft");
    }
    return workspace.preview;
  }, [workspace.preview, workspace.job.status, draftMarkdown, draftFormat]);

  const previewBlockIds = useMemo(() => {
    const s = new Set<string>();
    for (const b of previewForRender.blocks) s.add(b.id);
    return s;
  }, [previewForRender]);

  const reviewIssuesForRender = useMemo(() => {
    // 当预览是草稿/empty 时，定位锚点失效；这里重写 anchorId。
    return workspace.reviewIssues.map((issue) => {
      const id = resolveAnchorClient(issue, previewBlockIds);
      return { ...issue, anchorId: id };
    });
  }, [workspace.reviewIssues, previewBlockIds]);

  const handleSelectIssue = useCallback(
    (issue: WorkbenchReviewIssue) => {
      if (!issue.anchorId) return;
      setActiveReviewId(issue.id);
      setHighlightedAnchor(issue.anchorId);
      setMobileTab("content");
      window.setTimeout(() => {
        const el = document.getElementById(issue.anchorId!);
        if (el && scrollRef.current) {
          el.scrollIntoView({ behavior: "smooth", block: "start" });
        }
      }, 60);
    },
    [],
  );

  const handleRetryCreated = useCallback(
    (newJobId: string) => {
      router.push(`/reports/${newJobId}`);
    },
    [router],
  );

  const job = workspace.job;
  const isDownloadable = job.downloadable;
  const isRunning = workspace.isRunning;

  return (
    <div className="flex h-full min-h-0 flex-col bg-[var(--canvas)]">
      {/* 顶部：返回 + 标题 + 状态 + 下载 */}
      <div className="shrink-0 border-b border-[var(--border)] bg-white px-4 py-3 sm:px-6">
        <Link
          href="/reports"
          className="inline-flex items-center gap-1.5 text-xs text-[var(--ink-3)] hover:text-[var(--ink-2)]"
        >
          <ArrowLeft className="h-3.5 w-3.5" aria-hidden />
          返回报告列表
        </Link>
        <div className="mt-2 flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-3">
              <h1 className="text-lg font-semibold text-[var(--ink)]">
                {job.title}
              </h1>
              <StatusBadge tone={statusToTone(job.status)}>
                {job.statusLabel}
              </StatusBadge>
            </div>
            <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-[var(--ink-4)]">
              <span className="rounded bg-[var(--muted)] px-2 py-0.5 text-[var(--ink-3)]">
                {job.product}
              </span>
              <span className="rounded bg-[var(--muted)] px-2 py-0.5 text-[var(--ink-3)]">
                {job.theme}
              </span>
              <span className="rounded bg-[var(--muted)] px-2 py-0.5 text-[var(--ink-3)]">
                {job.region}
              </span>
            </div>
          </div>
          <div className="flex shrink-0 items-center gap-2">
            {isDownloadable ? (
              <a
                href={`/api/report-jobs/${job.id}/download`}
                className="inline-flex h-9 items-center gap-1.5 rounded-md bg-[var(--brand)] px-3.5 text-sm font-medium text-white hover:bg-[var(--brand-hover)]"
              >
                <Download className="h-3.5 w-3.5" aria-hidden />
                下载 Word 报告
              </a>
            ) : isRunning ? (
              <button
                disabled
                aria-disabled="true"
                className="inline-flex h-9 items-center gap-1.5 rounded-md bg-[var(--muted)] px-3.5 text-sm font-medium text-[var(--ink-4)]"
              >
                <Loader2 className="h-3.5 w-3.5 animate-spin motion-reduce:animate-none" aria-hidden />
                生成中…
              </button>
            ) : null}
          </div>
        </div>
      </div>

      {/* 移动端 Tab */}
      <div className="shrink-0 border-b border-[var(--border)] bg-white lg:hidden">
        <div className="flex">
          {(["process", "content"] as MobileTab[]).map((tab) => (
            <button
              key={tab}
              onClick={() => setMobileTab(tab)}
              className={cn(
                "flex-1 py-2.5 text-xs font-medium border-b-2 transition-colors",
                mobileTab === tab
                  ? "border-[var(--brand)] text-[var(--brand-hover)]"
                  : "border-transparent text-[var(--ink-4)]",
              )}
            >
              {tab === "process" ? "执行过程" : "报告内容"}
            </button>
          ))}
        </div>
      </div>

      {/* 工作区：左右双栏 */}
      <div className="flex flex-1 min-h-0 gap-4 overflow-hidden p-4 sm:p-4">
        {/* 左侧 */}
        <aside
          className={cn(
            "shrink-0 flex-col overflow-hidden rounded-xl border border-[var(--border)] bg-white",
            mobileTab === "process" ? "flex w-full" : "hidden",
            "lg:flex lg:w-[360px] lg:min-w-[360px] lg:max-w-[360px]",
          )}
        >
          <div className="flex-1 min-h-0 overflow-y-auto">
            <section className="border-b border-[var(--border-soft)] px-5 pb-3 pt-4">
              <h2 className="mb-2 text-xs font-semibold uppercase tracking-wider text-[var(--ink-4)]">
                报告信息
              </h2>
              <div className="flex flex-col gap-1.5 text-xs text-[var(--ink-2)]">
                <InfoLine icon={<Tag className="h-3 w-3" />} label="产品" value={job.product} />
                <InfoLine icon={<Info className="h-3 w-3" />} label="主题" value={job.theme} />
                <InfoLine icon={<FileText className="h-3 w-3" />} label="问卷" value={job.dataSourceName} />
                <InfoLine
                  icon={<Info className="h-3 w-3" />}
                  label="地区"
                  value={job.region}
                />
                {job.sampleSize != null && (
                  <InfoLine
                    icon={<Info className="h-3 w-3" />}
                    label="有效样本"
                    value={`${job.sampleSize}`}
                  />
                )}
                <InfoLine
                  icon={<Clock className="h-3 w-3" />}
                  label={job.totalSeconds != null ? "总耗时" : "运行中"}
                  value={deriveRuntime(workspace, tick)}
                  emphasize={isRunning}
                />
              </div>
            </section>

            <section className="px-5 pb-5 pt-4">
              <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-[var(--ink-4)]">
                执行过程
              </h2>
              <ReportTimeline steps={workspace.steps} />
            </section>

            <ReviewIssues
              issues={reviewIssuesForRender}
              activeId={activeReviewId}
              onSelect={handleSelectIssue}
            />
          </div>
        </aside>

        {/* 右侧 */}
        <main
          className={cn(
            "min-w-0 flex-1 flex-col overflow-hidden rounded-xl border border-[var(--border)] bg-white",
            mobileTab === "content" ? "flex" : "hidden",
            "lg:flex",
          )}
        >
          <header className="flex shrink-0 items-center justify-between border-b border-[var(--border)] px-5 py-3">
            <div className="flex items-center gap-2">
              <h2 className="text-sm font-semibold text-[var(--ink)]">
                报告内容
              </h2>
              {previewForRender.mode === "draft" && (
                <span className="inline-flex items-center gap-1.5 rounded-full border border-[var(--brand)]/40 bg-[var(--brand-soft)] px-2 py-0.5 text-[11px] text-[var(--brand-hover)]">
                  <span aria-hidden className="h-1.5 w-1.5 animate-pulse rounded-full bg-[var(--brand)] motion-reduce:animate-none" />
                  AI 草稿生成中
                </span>
              )}
              {previewForRender.mode === "partial" && (
                <span className="inline-flex items-center gap-1.5 rounded-full border border-[#FECACA] bg-[var(--danger-soft)] px-2 py-0.5 text-[11px] text-[var(--danger)]">
                  已保留部分草稿
                </span>
              )}
              {previewForRender.mode === "final" && (
                <span className="inline-flex items-center gap-1.5 rounded-full border border-[var(--success)]/30 bg-[var(--success-soft)] px-2 py-0.5 text-[11px] text-[var(--success)]">
                  最终内容预览
                </span>
              )}
            </div>
          </header>

          {workspace.diagnostic && (
            <div className="border-b border-[var(--border)] px-5 py-3">
            <ReportDiagnosticsPanel
              diagnostic={workspace.diagnostic}
              jobId={job.id}
              jobStatus={job.status}
              onRetryCreated={handleRetryCreated}
            />
            </div>
          )}

          <div
            className="relative flex flex-1 min-h-0 flex-col"
            onScroll={handleScroll}
          >
            <ReportPreview
              ref={scrollRef}
              preview={previewForRender}
              highlightedAnchorId={highlightedAnchor}
              status={job.status}
              isRunning={isRunning}
              steps={workspace.steps}
            />
            {!autoFollow && isRunning && (
              <button
                type="button"
                onClick={handleBackToBottom}
                className="absolute bottom-5 right-5 inline-flex items-center gap-1.5 rounded-full bg-[var(--brand)] px-3 py-2 text-xs font-medium text-white shadow-[var(--shadow-overlay)] hover:bg-[var(--brand-hover)]"
              >
                <ChevronsDown className="h-3.5 w-3.5" aria-hidden />
                回到最新内容
              </button>
            )}
          </div>
        </main>
      </div>
    </div>
  );
}

function InfoLine({
  icon,
  label,
  value,
  emphasize,
}: {
  icon: React.ReactNode;
  label: string;
  value: string;
  emphasize?: boolean;
}) {
  return (
    <div className="flex items-start gap-2 py-1">
      <span className="mt-0.5 text-[var(--ink-4)]" aria-hidden>
        {icon}
      </span>
      <span className="w-16 shrink-0 text-[var(--ink-4)]">{label}</span>
      <span
        className={cn(
          "min-w-0 flex-1 break-words",
          emphasize ? "text-[var(--brand-hover)] font-medium" : "text-[var(--ink-2)]",
        )}
      >
        {value}
      </span>
    </div>
  );
}

function resolveAnchorClient(
  issue: WorkbenchReviewIssue,
  ids: Set<string>,
): string | null {
  if (issue.paragraphId && ids.has(issue.paragraphId)) return issue.paragraphId;
  if (issue.questionRef && ids.has(`question-${issue.questionRef}`))
    return `question-${issue.questionRef}`;
  if (issue.sectionNumber && ids.has(`section-${issue.sectionNumber}`))
    return `section-${issue.sectionNumber}`;
  return null;
}
