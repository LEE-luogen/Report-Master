/**
 * 报告生成工作台 ViewModel 类型定义。
 *
 * - 所有展示给前端的字段都使用稳定 ID 与诚实文案；
 * - 旧任务通过 status/phase/level 兼容映射，不解析中文消息；
 * - 预览块来自 structured_content.v1.json 转换，禁止把原始 JSON 直接交给页面。
 */
import type { UserVisibleDiagnostic } from "@/server/diagnostics/user-message";

export type WorkbenchStepId =
  | "wait"
  | "parse_source"
  | "generate_draft"
  | "generate_structured"
  | "render_template"
  | "complete";

export type WorkbenchStepStatus =
  | "pending"
  | "active"
  | "completed"
  | "warning"
  | "failed";

export interface WorkbenchTimelineStep {
  id: WorkbenchStepId;
  order: number;
  name: string;
  description: string;
  status: WorkbenchStepStatus;
  startedAt: string | null;
  completedAt: string | null;
  /** 后端推导的业务化提示，例如「AI 草稿生成中」「等待执行」。 */
  message: string | null;
}

export type PreviewBlock =
  | { type: "heading"; id: string; level: 1 | 2 | 3 | 4; text: string }
  | { type: "paragraph"; id: string; text: string }
  | {
      type: "table";
      id: string;
      columns: string[];
      rows: Array<Array<string | number>>;
    };

export type PreviewMode = "empty" | "draft" | "final" | "partial" | "degraded";

export interface WorkbenchPreview {
  mode: PreviewMode;
  blocks: PreviewBlock[];
  /**
   * 当前任务在生成过程中，从 Worker 写入的草稿快照（markdown 文本）。
   * - draft / partial 模式下用于客户端从快照恢复；
   * - final 模式下不需要返回（最终内容由 blocks 表达）。
   * 仅 markdown 草稿使用；JSON 草稿不走客户端 markdown 渲染。
   */
  draftMarkdown: string | null;
  /**
   * 草稿格式标记（markdown | json）。客户端据此决定增量渲染策略：
   * markdown 草稿在客户端按 markdown 渐进渲染；JSON 草稿由服务端从
   * 持久化的 JSON artifact 重建 blocks，客户端只在 refetch 时刷新。
   */
  draftFormat?: "markdown" | "json" | null;
  /** 最终预览的稳定章节锚点列表，供目录与复核跳转使用。 */
  outline: Array<{ id: string; text: string; level: 1 | 2 | 3 | 4 }>;
  /** 是否允许下载 Word（completed/review_required 且有 outputDocxUrl）。 */
  notice: string;
}

export interface WorkbenchReviewIssue {
  /** 稳定 ID（hash 自 code + section + question + paragraph）。 */
  id: string;
  /** 警告码（保留原始 warning_code，例如 SECTION_ANALYSIS_LENGTH）。 */
  code: string;
  severity: "info" | "review_required" | "warning";
  /** 业务化消息（来自 worker 写入的 message）。 */
  message: string;
  sectionNumber: string | null;
  questionRef: string | null;
  subtitle: string | null;
  paragraphId: string | null;
  /** 跳转锚点，按 paragraph_id > question_ref > section_number 推导；若无定位则为 null。 */
  anchorId: string | null;
}

export interface WorkbenchJobView {
  id: string;
  title: string;
  status: string;
  statusLabel: string;
  product: string;
  theme: string;
  region: string;
  dataSourceName: string;
  /** 真实有效样本数；前端不允许伪造。 */
  sampleSize: number | null;
  surveyPeriod: string;
  createdAt: string;
  startedAt: string | null;
  completedAt: string | null;
  /** 进入终态时由后端计算的总耗时（秒）；未结束则为 null。 */
  totalSeconds: number | null;
  /** outputDocxUrl 存在且状态允许下载时 true。 */
  downloadable: boolean;
}

export interface ReportWorkspace {
  job: WorkbenchJobView;
  steps: WorkbenchTimelineStep[];
  preview: WorkbenchPreview;
  reviewIssues: WorkbenchReviewIssue[];
  diagnostic: UserVisibleDiagnostic | null;
  /** 客户端是否需要继续接收 SSE / 轮询。 */
  isRunning: boolean;
  /** 流式开关：关闭时前端仅使用轮询。 */
  streamingEnabled: boolean;
}
