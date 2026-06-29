import { cn } from "./cn";

/** 通用空状态 */
export function EmptyState({
  icon,
  title,
  description,
  action,
  className,
}: {
  icon?: React.ReactNode;
  title: React.ReactNode;
  description?: React.ReactNode;
  action?: React.ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "flex flex-col items-center justify-center rounded-xl border border-[var(--border)] bg-white px-6 py-16 text-center",
        className,
      )}
    >
      {icon && (
        <div className="flex h-12 w-12 items-center justify-center rounded-full bg-[var(--muted)] text-[var(--ink-4)]">
          {icon}
        </div>
      )}
      <div className={cn("text-sm font-medium text-[var(--ink-2)]", icon && "mt-4")}>{title}</div>
      {description && (
        <div className="mt-1 max-w-md text-xs text-[var(--ink-4)]">{description}</div>
      )}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

/** 加载占位条 */
export function Skeleton({ className }: { className?: string }) {
  return (
    <span
      role="status"
      aria-label="加载中"
      className={cn(
        "block animate-pulse rounded bg-[var(--muted)]",
        className,
      )}
    />
  );
}
