"use client";

import { forwardRef } from "react";
import { cn } from "./cn";

const INPUT_BASE =
  "block w-full h-10 rounded-md border border-[var(--border)] bg-white px-3 text-sm text-[var(--ink)] " +
  "placeholder:text-[var(--ink-4)] " +
  "focus:outline-none focus:ring-2 focus:ring-[var(--brand-ring)] focus:border-[var(--brand)] " +
  "disabled:bg-[var(--muted-soft)] disabled:text-[var(--ink-4)] disabled:cursor-not-allowed";

export interface TextInputProps
  extends React.InputHTMLAttributes<HTMLInputElement> {
  invalid?: boolean;
}

export const TextInput = forwardRef<HTMLInputElement, TextInputProps>(
  function TextInput({ className, invalid, ...rest }, ref) {
    return (
      <input
        ref={ref}
        aria-invalid={invalid || undefined}
        className={cn(
          INPUT_BASE,
          invalid && "border-[var(--danger)] focus:border-[var(--danger)] focus:ring-[var(--danger)]/25",
          className,
        )}
        {...rest}
      />
    );
  },
);

export interface SelectProps
  extends React.SelectHTMLAttributes<HTMLSelectElement> {
  invalid?: boolean;
}

export const Select = forwardRef<HTMLSelectElement, SelectProps>(
  function Select({ className, invalid, children, ...rest }, ref) {
    return (
      <select
        ref={ref}
        aria-invalid={invalid || undefined}
        className={cn(
          INPUT_BASE,
          "appearance-none bg-[length:14px_14px] bg-[right_0.7rem_center] bg-no-repeat pr-9",
          "bg-[url('data:image/svg+xml;utf8,<svg xmlns=%22http://www.w3.org/2000/svg%22 width=%2214%22 height=%2214%22 viewBox=%220 0 24 24%22 fill=%22none%22 stroke=%22%236B7280%22 stroke-width=%222%22 stroke-linecap=%22round%22 stroke-linejoin=%22round%22><path d=%22m6 9 6 6 6-6%22/></svg>')]",
          invalid && "border-[var(--danger)]",
          className,
        )}
        {...rest}
      >
        {children}
      </select>
    );
  },
);

export interface TextareaProps
  extends React.TextareaHTMLAttributes<HTMLTextAreaElement> {
  invalid?: boolean;
}

export const Textarea = forwardRef<HTMLTextAreaElement, TextareaProps>(
  function Textarea({ className, invalid, ...rest }, ref) {
    return (
      <textarea
        ref={ref}
        aria-invalid={invalid || undefined}
        className={cn(
          "block w-full min-h-[80px] rounded-md border border-[var(--border)] bg-white px-3 py-2 text-sm",
          "placeholder:text-[var(--ink-4)]",
          "focus:outline-none focus:ring-2 focus:ring-[var(--brand-ring)] focus:border-[var(--brand)]",
          invalid && "border-[var(--danger)]",
          className,
        )}
        {...rest}
      />
    );
  },
);

/** FormField: 标签 + 控件 + 错误信息 */
export function FormField({
  label,
  htmlFor,
  required,
  hint,
  error,
  children,
  className,
}: {
  label: React.ReactNode;
  htmlFor?: string;
  required?: boolean;
  hint?: React.ReactNode;
  error?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
}) {
  const errorId = error && htmlFor ? `${htmlFor}-error` : undefined;
  return (
    <div className={cn("flex flex-col gap-1.5", className)}>
      {label && (
        <label
          htmlFor={htmlFor}
          className="text-sm font-medium text-[var(--ink-2)]"
        >
          {label}
          {required && <span className="text-[var(--danger)] ml-0.5">*</span>}
        </label>
      )}
      {children}
      {hint && !error && (
        <div className="text-xs text-[var(--ink-4)]">{hint}</div>
      )}
      {error && (
        <div id={errorId} className="text-xs text-[var(--danger)]">
          {error}
        </div>
      )}
    </div>
  );
}
