import { cn } from "./cn";
import { Check } from "lucide-react";

export interface StepItem {
  key: string;
  label: string;
}

/**
 * 横向步骤条：当前步骤蓝底，已完成蓝软底带 ✓，未到灰色。
 * 支持点击回退到已完成的步骤。
 */
export function Stepper({
  steps,
  current,
  onJumpTo,
  className,
}: {
  steps: StepItem[];
  current: number;
  onJumpTo?: (index: number) => void;
  className?: string;
}) {
  return (
    <ol
      className={cn(
        "flex w-full items-center gap-2 sm:gap-3 overflow-x-auto sm:overflow-x-visible pb-1",
        className,
      )}
      aria-label="步骤进度"
    >
      {steps.map((s, i) => {
        const isCurrent = i === current;
        const isDone = i < current;
        const interactive = onJumpTo && isDone;
        return (
          <li key={s.key} className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              disabled={!interactive}
              onClick={() => interactive && onJumpTo?.(i)}
              aria-current={isCurrent ? "step" : undefined}
              className={cn(
                "flex h-8 w-8 items-center justify-center rounded-full text-sm font-semibold transition-colors",
                isCurrent && "bg-[var(--brand)] text-white",
                isDone &&
                  "bg-[var(--brand-soft)] text-[var(--brand-hover)] hover:bg-[#DBEAFE]",
                !isCurrent && !isDone && "bg-[var(--muted)] text-[var(--ink-4)]",
                interactive ? "cursor-pointer" : "cursor-default",
              )}
            >
              {isDone ? <Check className="h-4 w-4" aria-hidden /> : i + 1}
            </button>
            <span
              className={cn(
                "text-sm whitespace-nowrap",
                isCurrent ? "font-medium text-[var(--ink)]" : "text-[var(--ink-4)]",
              )}
            >
              {s.label}
            </span>
            {i < steps.length - 1 && (
              <span
                aria-hidden
                className={cn(
                  "ml-1 h-px w-8 sm:w-12",
                  isDone ? "bg-[var(--brand)]/30" : "bg-[var(--border)]",
                )}
              />
            )}
          </li>
        );
      })}
    </ol>
  );
}
