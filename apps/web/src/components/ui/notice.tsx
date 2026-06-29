import { cn } from "./cn";
import { CheckCircle2, AlertCircle, Info, AlertTriangle } from "lucide-react";

type Tone = "info" | "success" | "warning" | "danger";

const META: Record<
  Tone,
  { wrap: string; icon: React.ComponentType<{ className?: string; "aria-hidden"?: boolean }>; iconClass: string }
> = {
  info: {
    wrap: "border-[var(--brand-soft)] bg-[var(--brand-soft)] text-[var(--brand-hover)]",
    icon: Info,
    iconClass: "text-[var(--brand)]",
  },
  success: {
    wrap: "border-[#A7F3D0] bg-[var(--success-soft)] text-[#065F46]",
    icon: CheckCircle2,
    iconClass: "text-[var(--success)]",
  },
  warning: {
    wrap: "border-[#FED7AA] bg-[var(--warning-soft)] text-[#92400E]",
    icon: AlertTriangle,
    iconClass: "text-[var(--warning)]",
  },
  danger: {
    wrap: "border-[#FECACA] bg-[var(--danger-soft)] text-[#991B1B]",
    icon: AlertCircle,
    iconClass: "text-[var(--danger)]",
  },
};

export function Notice({
  tone = "info",
  title,
  children,
  className,
  action,
}: {
  tone?: Tone;
  title?: React.ReactNode;
  children?: React.ReactNode;
  className?: string;
  action?: React.ReactNode;
}) {
  const meta = META[tone];
  const Icon = meta.icon;
  return (
    <div
      role="status"
      className={cn(
        "flex items-start gap-3 rounded-lg border px-4 py-3",
        meta.wrap,
        className,
      )}
    >
      <Icon className={cn("h-4 w-4 shrink-0 mt-0.5", meta.iconClass)} aria-hidden />
      <div className="flex-1 min-w-0 text-sm">
        {title && <div className="font-medium">{title}</div>}
        {children && <div className={cn(title && "mt-0.5", "leading-relaxed")}>{children}</div>}
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </div>
  );
}
