"use client";

import type { WorkbenchTimelineStep, WorkbenchStepId } from "@/server/report-workspace/types";

const LOADER_SECTIONS = [
  { label: "前言", lines: ["85%", "100%"] },
  { label: "项目背景", lines: ["100%", "75%"] },
  { label: "项目开展情况", lines: ["90%", "100%", "80%"] },
  { label: "问卷说明", lines: ["100%", "85%"] },
  { label: "问卷结果分析", lines: ["100%", "90%", "85%", "100%", "75%"] },
  { label: "调研结果", lines: ["100%", "80%", "90%"] },
];

interface ReportGenerationLoaderProps {
  steps: WorkbenchTimelineStep[];
}

function getVisibleCount(activeStepId: WorkbenchStepId | null): number {
  switch (activeStepId) {
    case "wait":
      return 1;
    case "parse_source":
      return 2;
    case "generate_markdown":
      return 4;
    default:
      return 0;
  }
}

function getFilledCount(activeStepId: WorkbenchStepId | null): number {
  switch (activeStepId) {
    case "parse_source":
      return 1;
    case "generate_markdown":
      return 3;
    default:
      return 0;
  }
}

function getActiveStepId(steps: WorkbenchTimelineStep[]): WorkbenchStepId | null {
  const active = steps.find((s) => s.status === "active");
  if (active) return active.id;
  // 若 generate_markdown 已完成且后续步骤未完成，仍视为生成阶段
  const md = steps.find((s) => s.id === "generate_markdown");
  const structured = steps.find((s) => s.id === "generate_structured");
  if (md?.status === "completed" && structured && structured.status !== "completed") {
    return "generate_markdown";
  }
  return null;
}

// 暴露给单元测试：在不挂载 React 组件的前提下断言时间轴 → 视觉状态的映射。
export const __loaderInternals = {
  getVisibleCount,
  getFilledCount,
  getActiveStepId,
};

export default function ReportGenerationLoader({ steps }: ReportGenerationLoaderProps) {
  const activeStepId = getActiveStepId(steps);
  const visibleCount = getVisibleCount(activeStepId);
  const filledCount = getFilledCount(activeStepId);

  return (
    <div className="flex items-center justify-center py-16">
      <div className="rgl-card-wrapper w-full max-w-[720px] opacity-0">
        {/* 文档卡片 */}
        <div className="rounded-2xl border border-[var(--border)] bg-white shadow-lg overflow-hidden">
          {/* 卡片头部 */}
          <div className="flex items-center justify-between px-6 py-5 border-b border-[var(--border-soft)]">
            <div className="flex items-center gap-3">
              <div
                className="rgl-pulse-dot h-2 w-2 rounded-full bg-[var(--brand)]"
                style={{
                  boxShadow: "0 0 0 3px rgba(37, 99, 235, 0.15)",
                }}
              />
              <span className="text-sm font-medium text-[var(--ink)]">
                报告加载中
              </span>
            </div>
            <span className="text-xs text-[var(--ink-4)]">
              正在获取数据...
            </span>
          </div>

          {/* 卡片主体 */}
          <div className="p-6">
            {/* 标题块 */}
            <div className="rgl-title-block pb-5 mb-6 border-b border-[var(--border-soft)] opacity-0">
              <div
                className="h-6 w-3/5 rounded-md transition-all duration-600"
                style={{
                  background:
                    filledCount > 0
                      ? "linear-gradient(90deg, var(--brand-soft), #DBEAFE)"
                      : "var(--muted)",
                  boxShadow:
                    filledCount > 0 ? "0 0 0 1px rgba(37, 99, 235, 0.1)" : "none",
                }}
              />
              <div className="h-3 w-[35%] rounded bg-[var(--muted-soft)] mt-2.5" />
            </div>

            {/* 章节列表 */}
            <div className="space-y-5">
              {LOADER_SECTIONS.map((sec, i) => {
                const isVisible = i < visibleCount;
                const isFilled = i < filledCount;

                return (
                  <div
                    key={i}
                    className="rgl-section transition-all duration-400 motion-reduce:transition-none"
                    style={{
                      opacity: isVisible ? 1 : 0,
                      transform: isVisible ? "translateY(0)" : "translateY(8px)",
                    }}
                  >
                    {/* 章节头部 */}
                    <div className="flex items-center gap-2.5 mb-3">
                      <div
                        className="w-[3px] h-4 rounded-full transition-all duration-400 motion-reduce:transition-none"
                        style={{
                          background: isFilled ? "var(--brand)" : "var(--ink-5)",
                        }}
                      />
                      <span
                        className="text-[13px] font-medium transition-colors duration-400 motion-reduce:transition-none"
                        style={{
                          color: isFilled ? "var(--ink)" : "var(--ink-5)",
                        }}
                      >
                        {sec.label}
                      </span>
                      {isFilled && (
                        <div className="ml-auto">
                          <svg
                            width="14"
                            height="14"
                            viewBox="0 0 14 14"
                            fill="none"
                            className="text-[var(--brand)]"
                          >
                            <path
                              d="M3 7L6 10L11 4"
                              stroke="currentColor"
                              strokeWidth="2"
                              strokeLinecap="round"
                              strokeLinejoin="round"
                            />
                          </svg>
                        </div>
                      )}
                    </div>

                    {/* 内容行 */}
                    <div className="pl-[13px] space-y-2">
                      {sec.lines.map((width, j) => (
                        <div
                          key={j}
                          className="h-2.5 rounded transition-all duration-500 motion-reduce:transition-none"
                          style={{
                            width,
                            background: isFilled ? "var(--brand-soft)" : "var(--muted-soft)",
                            transitionDelay: isFilled ? `${j * 120}ms` : "0ms",
                          }}
                        />
                      ))}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      </div>

      <style>{`
        .rgl-card-wrapper {
          animation: rglFadeInUp 600ms ease-out forwards;
        }
        .rgl-title-block {
          animation: rglFadeIn 500ms ease-out 200ms forwards;
        }
        .rgl-pulse-dot {
          animation: rglDotPulse 2s ease-in-out infinite;
        }

        @keyframes rglFadeInUp {
          from { opacity: 0; transform: translateY(16px); }
          to   { opacity: 1; transform: translateY(0); }
        }
        @keyframes rglFadeIn {
          from { opacity: 0; }
          to   { opacity: 1; }
        }
        @keyframes rglDotPulse {
          0%, 100% { transform: scale(1); opacity: 1; }
          50%      { transform: scale(0.85); opacity: 0.7; }
        }

        @media (prefers-reduced-motion: reduce) {
          .rgl-card-wrapper,
          .rgl-title-block,
          .rgl-pulse-dot {
            animation: none !important;
            opacity: 1 !important;
            transform: none !important;
          }
        }
      `}</style>
    </div>
  );
}
