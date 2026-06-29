import { cn } from "./cn";

type Tone =
  | "neutral"
  | "info"
  | "running"
  | "success"
  | "warning"
  | "danger"
  | "review";

const TONE_CLASSES: Record<Tone, string> = {
  neutral: "bg-[var(--muted)] text-[var(--ink-3)]",
  info: "bg-[var(--brand-soft)] text-[var(--brand-hover)]",
  running: "bg-[var(--brand-soft)] text-[var(--brand-hover)]",
  success: "bg-[var(--success-soft)] text-[var(--success)]",
  warning: "bg-[var(--warning-soft)] text-[var(--warning)]",
  danger: "bg-[var(--danger-soft)] text-[var(--danger)]",
  review: "bg-[#FFF7ED] text-[#C2410C]",
};

const DOT_CLASSES: Record<Tone, string> = {
  neutral: "bg-[var(--ink-4)]",
  info: "bg-[var(--brand)]",
  running: "bg-[var(--brand)] animate-pulse",
  success: "bg-[var(--success)]",
  warning: "bg-[var(--warning)]",
  danger: "bg-[var(--danger)]",
  review: "bg-[#F97316]",
};

export function StatusBadge({
  tone = "neutral",
  children,
  showDot = true,
  className,
}: {
  tone?: Tone;
  children: React.ReactNode;
  showDot?: boolean;
  className?: string;
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded px-2 py-0.5 text-[11px] font-medium",
        TONE_CLASSES[tone],
        className,
      )}
    >
      {showDot && (
        <span aria-hidden className={cn("h-1.5 w-1.5 rounded-full", DOT_CLASSES[tone])} />
      )}
      <span>{children}</span>
    </span>
  );
}

/**
 * 业务报告状态 → 视觉 tone
 */
export function statusToTone(status: string): Tone {
  switch (status) {
    case "completed":
      return "success";
    case "review_required":
      return "review";
    case "failed":
    case "content_failed":
    case "template_failed":
      return "danger";
    case "cancelled":
    case "draft":
      return "neutral";
    case "queued":
    case "parsing":
    case "generating_content":
    case "rendering_template":
    case "validating":
      return "running";
    default:
      return "neutral";
  }
}
