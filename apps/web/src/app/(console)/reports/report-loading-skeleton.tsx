"use client";

import { useEffect, useState } from "react";

const REPORT_SECTIONS = [
  { label: "前言", lines: ["85%", "100%"], delay: 600 },
  { label: "项目背景", lines: ["100%", "75%"], delay: 1200 },
  { label: "项目开展情况", lines: ["90%", "100%", "80%"], delay: 1800 },
  { label: "问卷说明", lines: ["100%", "85%"], delay: 2400 },
  { label: "问卷结果分析", lines: ["100%", "90%", "85%", "100%", "75%"], delay: 3200 },
  { label: "调研结果", lines: ["100%", "80%", "90%"], delay: 4000 },
];

export default function ReportLoadingSkeleton() {
  const [visibleSections, setVisibleSections] = useState<number[]>([]);
  const [filledSections, setFilledSections] = useState<number[]>([]);

  useEffect(() => {
    // 按序显示章节
    const showTimers = REPORT_SECTIONS.map((sec, i) =>
      setTimeout(() => setVisibleSections((prev) => [...prev, i]), sec.delay)
    );

    // 填充章节（显示后延迟填充）
    const fillTimers = REPORT_SECTIONS.map((sec, i) =>
      setTimeout(() => setFilledSections((prev) => [...prev, i]), sec.delay + 300)
    );

    return () => {
      showTimers.forEach(clearTimeout);
      fillTimers.forEach(clearTimeout);
    };
  }, []);

  return (
    <div className="flex items-center justify-center py-16">
      <div
        className="w-full max-w-[720px] animate-[fadeInUp_600ms_ease-out_forwards] opacity-0"
        style={{
          animation: "fadeInUp 600ms ease-out forwards",
        }}
      >
        {/* 文档卡片 */}
        <div className="rounded-2xl border border-[var(--border)] bg-white shadow-lg overflow-hidden">
          {/* 卡片头部 */}
          <div className="flex items-center justify-between px-6 py-5 border-b border-[var(--border-soft)]">
            <div className="flex items-center gap-3">
              <div
                className="h-2 w-2 rounded-full bg-[var(--brand)]"
                style={{
                  boxShadow: "0 0 0 3px rgba(37, 99, 235, 0.15)",
                  animation: "dotPulse 2s ease-in-out infinite",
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
            <div
              className="pb-5 mb-6 border-b border-[var(--border-soft)]"
              style={{ animation: "fadeIn 500ms ease-out 200ms forwards", opacity: 0 }}
            >
              <div
                className="h-6 w-3/5 rounded-md transition-all duration-600"
                style={{
                  background: filledSections.length > 0
                    ? "linear-gradient(90deg, var(--brand-soft), #DBEAFE)"
                    : "var(--muted)",
                  boxShadow: filledSections.length > 0 ? "0 0 0 1px rgba(37, 99, 235, 0.1)" : "none",
                }}
              />
              <div className="h-3 w-[35%] rounded bg-[var(--muted-soft)] mt-2.5" />
            </div>

            {/* 章节列表 */}
            <div className="space-y-5">
              {REPORT_SECTIONS.map((sec, i) => {
                const isVisible = visibleSections.includes(i);
                const isFilled = filledSections.includes(i);

                return (
                  <div
                    key={i}
                    className="transition-all duration-400"
                    style={{
                      opacity: isVisible ? 1 : 0,
                      transform: isVisible ? "translateY(0)" : "translateY(8px)",
                    }}
                  >
                    {/* 章节头部 */}
                    <div className="flex items-center gap-2.5 mb-3">
                      <div
                        className="w-[3px] h-4 rounded-full transition-all duration-400"
                        style={{
                          background: isFilled ? "var(--brand)" : "var(--ink-5)",
                        }}
                      />
                      <span
                        className="text-[13px] font-medium transition-colors duration-400"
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
                          className="h-2.5 rounded transition-all duration-500"
                          style={{
                            width,
                            background: isFilled
                              ? "var(--brand-soft)"
                              : "var(--muted-soft)",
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
        @keyframes fadeInUp {
          from {
            opacity: 0;
            transform: translateY(16px);
          }
          to {
            opacity: 1;
            transform: translateY(0);
          }
        }

        @keyframes fadeIn {
          from {
            opacity: 0;
          }
          to {
            opacity: 1;
          }
        }

        @keyframes dotPulse {
          0%, 100% {
            transform: scale(1);
            opacity: 1;
          }
          50% {
            transform: scale(0.85);
            opacity: 0.7;
          }
        }
      `}</style>
    </div>
  );
}
