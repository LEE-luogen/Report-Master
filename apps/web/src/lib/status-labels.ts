/**
 * 报告任务状态 → 用户可见文案的唯一事实来源（SSOT）。
 *
 * 列表页、筛选器、详情页、时间轴等所有面向用户的视图必须从此模块导入，
 * 禁止在组件中维护独立的状态 → 文案映射。
 *
 * 未知状态不得直接展示内部值，一律回退为「处理中」。
 */

export const REPORT_STATUS_LABELS: Record<string, string> = {
  draft: "草稿",
  queued: "等待生成",
  parsing: "正在读取问卷",
  generating_content: "正在生成报告",
  content_failed: "生成失败",
  rendering_template: "正在排版",
  template_failed: "排版失败",
  validating: "正在检查报告",
  failed: "生成失败",
  cancelled: "已取消",
  completed: "已完成",
  review_required: "已生成，待人工复核",
};

/**
 * 获取状态的用户可见文案；未知状态回退为「处理中」。
 */
export function getStatusLabel(status: string): string {
  return REPORT_STATUS_LABELS[status] ?? "处理中";
}
