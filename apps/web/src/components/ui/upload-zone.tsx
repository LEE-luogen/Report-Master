"use client";

import { useCallback, useRef, useState } from "react";
import { Upload, FileWarning, CheckCircle2, Loader2 } from "lucide-react";
import { cn } from "./cn";

export type UploadStatus =
  | "idle"
  | "drag"
  | "uploading"
  | "parsing"
  | "success"
  | "format-error"
  | "parse-error";

/**
 * UploadZone：通用拖放上传区域。
 * 调用方负责文件校验/请求；本组件提供视觉状态。
 */
export function UploadZone({
  accept,
  onFile,
  status,
  filename,
  errorText,
  hint,
  primaryHint,
  className,
  disabled,
}: {
  accept: string;
  onFile: (file: File) => void;
  status: UploadStatus;
  filename?: string | null;
  errorText?: string | null;
  hint?: React.ReactNode;
  primaryHint?: React.ReactNode;
  className?: string;
  disabled?: boolean;
}) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [drag, setDrag] = useState(false);

  const handleSelect = useCallback(
    (file: File | undefined) => {
      if (!file) return;
      onFile(file);
    },
    [onFile],
  );

  const isBusy = status === "uploading" || status === "parsing";
  const isSuccess = status === "success";
  const isError = status === "format-error" || status === "parse-error";

  return (
    <div
      onDragEnter={(e) => {
        e.preventDefault();
        if (!disabled && !isBusy) setDrag(true);
      }}
      onDragOver={(e) => {
        e.preventDefault();
        if (!disabled && !isBusy) setDrag(true);
      }}
      onDragLeave={(e) => {
        e.preventDefault();
        setDrag(false);
      }}
      onDrop={(e) => {
        e.preventDefault();
        setDrag(false);
        if (disabled || isBusy) return;
        handleSelect(e.dataTransfer.files?.[0]);
      }}
      className={cn(
        "rounded-xl border-2 border-dashed transition-colors",
        "p-8 text-center",
        drag
          ? "border-[var(--brand)] bg-[var(--brand-soft)]"
          : isSuccess
            ? "border-[#A7F3D0] bg-[var(--success-soft)]"
            : isError
              ? "border-[#FECACA] bg-[var(--danger-soft)]"
              : "border-[var(--border)] bg-white hover:border-[var(--border-strong)]",
        disabled && "opacity-60 cursor-not-allowed",
        className,
      )}
    >
      <div className="flex flex-col items-center gap-3">
        <div
          className={cn(
            "flex h-10 w-10 items-center justify-center rounded-full",
            isSuccess
              ? "bg-[var(--success-soft)] text-[var(--success)]"
              : isError
                ? "bg-[var(--danger-soft)] text-[var(--danger)]"
                : "bg-[var(--brand-soft)] text-[var(--brand)]",
          )}
          aria-hidden
        >
          {isBusy ? (
            <Loader2 className="h-5 w-5 animate-spin" />
          ) : isSuccess ? (
            <CheckCircle2 className="h-5 w-5" />
          ) : isError ? (
            <FileWarning className="h-5 w-5" />
          ) : (
            <Upload className="h-5 w-5" />
          )}
        </div>
        <div className="text-sm text-[var(--ink)]">
          {status === "uploading"
            ? "上传中…"
            : status === "parsing"
              ? "解析中…"
              : status === "success"
                ? filename || "已上传"
                : drag
                  ? "松开鼠标以上传文件"
                  : primaryHint || (
                      <>
                        点击或拖拽 <span className="font-medium">{accept}</span> 文件到此处
                      </>
                    )}
        </div>
        {hint && (
          <div className="text-xs text-[var(--ink-4)]">{hint}</div>
        )}
        {errorText && (
          <div className="text-xs text-[var(--danger)]">{errorText}</div>
        )}
        {!isBusy && !isSuccess && (
          <button
            type="button"
            onClick={() => inputRef.current?.click()}
            disabled={disabled}
            className="inline-flex h-9 items-center gap-1.5 rounded-md border border-[var(--border)] bg-white px-3 text-xs font-medium text-[var(--ink-2)] hover:bg-[var(--muted-soft)] disabled:opacity-50"
          >
            选择文件
          </button>
        )}
        {isSuccess && (
          <button
            type="button"
            onClick={() => inputRef.current?.click()}
            className="text-xs text-[var(--brand)] hover:underline"
          >
            重新上传
          </button>
        )}
        <input
          ref={inputRef}
          type="file"
          accept={accept}
          className="hidden"
          onChange={(e) => {
            const f = e.target.files?.[0];
            e.target.value = "";
            handleSelect(f);
          }}
        />
      </div>
    </div>
  );
}
