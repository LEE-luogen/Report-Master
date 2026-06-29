"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useState, useTransition } from "react";
import { Check, Pencil, Settings, X } from "lucide-react";

import { Button, Notice, StatusBadge } from "@/components/ui";

const TEMPLATE_STATUS_LABELS: Record<string, string> = {
  draft: "草稿",
  published: "已发布",
  archived: "已归档",
};

function templateTone(status: string) {
  if (status === "published") return "success" as const;
  return "neutral" as const;
}

const NAME_MAX = 50;
const DESC_MAX = 500;

export default function TemplateDetailHeaderClient({
  templateId,
  initialName,
  initialDescription,
  status,
  hasCurrentVersion,
  canEdit,
}: {
  templateId: string;
  initialName: string;
  initialDescription: string | null;
  status: string;
  hasCurrentVersion: boolean;
  canEdit: boolean;
}) {
  const router = useRouter();
  const [, startTransition] = useTransition();

  const [editing, setEditing] = useState(false);
  const [name, setName] = useState(initialName);
  const [description, setDescription] = useState(initialDescription ?? "");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const nameLen = name.length;
  const descLen = description.length;
  const nameTooLong = nameLen > NAME_MAX;
  const descTooLong = descLen > DESC_MAX;
  const nameEmpty = name.trim().length === 0;

  const handleStartEdit = useCallback(() => {
    setName(initialName);
    setDescription(initialDescription ?? "");
    setError(null);
    setNotice(null);
    setEditing(true);
  }, [initialName, initialDescription]);

  const handleCancel = useCallback(() => {
    setName(initialName);
    setDescription(initialDescription ?? "");
    setError(null);
    setEditing(false);
  }, [initialName, initialDescription]);

  const handleSave = useCallback(async () => {
    if (nameEmpty) {
      setError("模板名称不能为空");
      return;
    }
    if (nameTooLong) {
      setError("模板名称不能超过 " + NAME_MAX + " 个字符");
      return;
    }
    if (descTooLong) {
      setError("描述不能超过 " + DESC_MAX + " 个字符");
      return;
    }

    setSaving(true);
    setError(null);

    try {
      const res = await fetch("/api/templates/" + templateId, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: name.trim(),
          description: description.trim() || undefined,
        }),
      });

      if (!res.ok) {
        let message = "保存失败";
        try {
          const body = (await res.json()) as {
            error?: { message?: string };
          };
          if (body.error?.message) message = body.error.message;
        } catch {
          /* ignore */
        }
        setError(message);
        setSaving(false);
        return;
      }

      setEditing(false);
      setSaving(false);
      setNotice("保存成功");
      startTransition(() => router.refresh());
    } catch (e) {
      setError(e instanceof Error ? e.message : "保存失败");
      setSaving(false);
    }
  }, [name, description, templateId, router, startTransition, nameEmpty, nameTooLong, descTooLong]);

  return (
    <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
      <div className="min-w-0 flex-1">
        {editing ? (
          <div className="flex flex-col gap-3">
            <div>
              <label className="block text-xs font-medium text-[var(--ink-3)] mb-1">
                模板名称
              </label>
              <input
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                maxLength={NAME_MAX + 10}
                className="w-full rounded-md border border-[var(--border)] bg-white px-3 py-2 text-sm text-[var(--ink)] placeholder:text-[var(--ink-4)] focus:border-[var(--brand)] focus:outline-none focus:ring-1 focus:ring-[var(--brand)]"
                placeholder="请输入模板名称"
              />
              <div className="mt-1 flex items-center justify-between">
                {nameEmpty && (
                  <span className="text-xs text-[var(--danger)]">模板名称不能为空</span>
                )}
                <span
                  className={
                    "ml-auto text-xs " +
                    (nameTooLong ? "text-[var(--danger)]" : "text-[var(--ink-4)]")
                  }
                >
                  {nameLen}/{NAME_MAX}
                </span>
              </div>
            </div>
            <div>
              <label className="block text-xs font-medium text-[var(--ink-3)] mb-1">
                描述
              </label>
              <textarea
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                maxLength={DESC_MAX + 10}
                rows={3}
                className="w-full rounded-md border border-[var(--border)] bg-white px-3 py-2 text-sm text-[var(--ink)] placeholder:text-[var(--ink-4)] focus:border-[var(--brand)] focus:outline-none focus:ring-1 focus:ring-[var(--brand)] resize-y"
                placeholder="请输入模板描述（选填）"
              />
              <span
                className={
                  "ml-auto text-xs " +
                  (descTooLong ? "text-[var(--danger)]" : "text-[var(--ink-4)]")
                }
              >
                {descLen}/{DESC_MAX}
              </span>
            </div>
            {error && (
              <Notice tone="danger" title={error} />
            )}
            <div className="flex items-center gap-2">
              <Button size="sm" onClick={handleSave} disabled={saving}>
                <Check className="mr-1.5 h-3.5 w-3.5" />
                {saving ? "保存中…" : "保存"}
              </Button>
              <Button
                variant="secondary"
                size="sm"
                onClick={handleCancel}
                disabled={saving}
              >
                <X className="mr-1.5 h-3.5 w-3.5" />
                取消
              </Button>
            </div>
          </div>
        ) : (
          <>
            <h1 className="text-xl font-semibold tracking-tight text-[var(--ink)]">
              {initialName}
            </h1>
            {initialDescription ? (
              <p className="mt-1 text-sm text-[var(--ink-3)]">
                {initialDescription}
              </p>
            ) : null}
          </>
        )}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {notice && (
          <Notice tone="success" className="py-2">
            {notice}
          </Notice>
        )}
        <StatusBadge tone={templateTone(status)}>
          {TEMPLATE_STATUS_LABELS[status] ?? status}
        </StatusBadge>
        {canEdit && !editing && (
          <Button variant="secondary" size="sm" onClick={handleStartEdit}>
            <Pencil className="mr-1.5 h-3.5 w-3.5" />
            编辑
          </Button>
        )}
        {hasCurrentVersion && !editing && (
          <Link
            href={"/templates/" + templateId + "/placeholders"}
            className="inline-flex h-9 items-center gap-1.5 rounded-md bg-[var(--brand)] px-3.5 text-sm font-medium text-white hover:bg-[var(--brand-hover)]"
          >
            <Settings className="h-3.5 w-3.5" aria-hidden />
            模板体检
          </Link>
        )}
      </div>
    </div>
  );
}
