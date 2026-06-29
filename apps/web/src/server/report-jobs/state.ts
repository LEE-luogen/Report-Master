export type ReportJobStatus =
  | "draft"
  | "queued"
  | "parsing"
  | "generating_content"
  | "content_failed"
  | "rendering_template"
  | "template_failed"
  | "validating"
  | "failed"
  | "completed"
  | "review_required";

export const FINAL_STATUSES: ReportJobStatus[] = [
  "completed",
  "failed",
  "content_failed",
  "template_failed",
  "review_required",
];

export function isFinalStatus(status: ReportJobStatus): boolean {
  return FINAL_STATUSES.includes(status);
}
