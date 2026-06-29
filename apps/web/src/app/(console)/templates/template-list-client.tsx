"use client";

import { useCallback, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Layout as LayoutIcon, Plus, ChevronRight } from "lucide-react";

import {
  Button,
  Dialog,
  EmptyState,
  FormField,
  Notice,
  StatusBadge,
  TextInput,
  Textarea,
  UploadZone,
} from "@/components/ui";

interface TemplateVersion {
  id: string;
  version: number;
  status: string;
  preflightStatus: string | null;
  createdAt: Date;
}

interface Template {
  id: string;
  name: string;
  description: string | null;
  status: string;
  currentVersionId: string | null;
  versions: TemplateVersion[];
  _count: { versions: number };
}

const TEMPLATE_TYPE = "patient-questionnaire-report" as const;

const TEMPLATE_STATUS_LABELS: Record<string, string> = {
  draft: "草稿",
  published: "已发布",
  archived: "已归档",
};

function templateTone(status: string) {
  if (status === "published") return "success" as const;
  if (status === "archived") return "neutral" as const;
  return "neutral" as const;
}

const PREFLIGHT_LABELS: Record<string, string> = {
  draft: "待检查",
  pending: "待检查",
  ok: "检查通过",
  passed: "检查通过",
  warning: "需确认",
  error: "需修复",
};

function preflightTone(status: string | null | undefined) {
  switch (status) {
    case "ok":
    case "passed":
      return "success" as const;
    case "warning":
      return "warning" as const;
    case "error":
      return "danger" as const;
    default:
      return "neutral" as const;
  }
}

type UploadPhase =
  | "idle"
  | "selecting"
  | "creating-template"
  | "uploading-version"
  | "scanning"
  | "success"
  | "scan-failed"
  | "error";

export default function TemplateListClient({
  templates,
}: {
  templates: Template[];
}) {
  const router = useRouter();
  const [showUpload, setShowUpload] = useState(false);
  const [phase, setPhase] = useState<UploadPhase>("idle");
  const [error, setError] = useState<string | null>(null);
  const [templateName, setTemplateName] = useState("");
  const [templateDesc, setTemplateDesc] = useState("");
  const [file, setFile] = useState<File | null>(null);
  // 当模板创建成功但版本上传失败时，记下 templateId 以便重试时只重传版本
  const [draftTemplateId, setDraftTemplateId] = useState<string | null>(null);

  const reset = useCallback(() => {
    setPhase("idle");
    setError(null);
    setTemplateName("");
    setTemplateDesc("");
    setFile(null);
    setDraftTemplateId(null);
  }, []);

  const uploadAndScanVersion = useCallback(
    async (templateId: string, fileToUpload: File): Promise<boolean> => {
      const buffer = await fileToUpload.arrayBuffer();
      const base64 = btoa(
        new Uint8Array(buffer).reduce(
          (data, byte) => data + String.fromCharCode(byte),
          "",
        ),
      );
      setPhase("uploading-version");
      // 调用 /api/template-versions，必须发送 template_type 字段
      // —— 服务端 zod schema 要求 template_type 必填，否则会 422。
      setPhase("scanning");
      const versionRes = await fetch("/api/template-versions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          template_id: templateId,
          file_base64: base64,
          template_type: TEMPLATE_TYPE,
        }),
      });
      const versionData = await versionRes.json();
      if (!versionRes.ok) {
        const message =
          versionData?.error?.message ||
          (versionData?.error?.code === "TEMPLATE_SCAN_FAILED"
            ? "模板扫描失败"
            : "模板版本上传失败");
        setError(message);
        setPhase("scan-failed");
        return false;
      }
      return true;
    },
    [],
  );

  const handleSubmit = useCallback(async () => {
    if (!file) {
      setError("请选择 .docx 模板文件");
      return;
    }
    if (!templateName.trim() && !draftTemplateId) {
      setError("请输入模板名称");
      return;
    }
    setError(null);
    try {
      let templateId = draftTemplateId;
      if (!templateId) {
        setPhase("creating-template");
        const createRes = await fetch("/api/templates", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            name: templateName.trim(),
            description: templateDesc.trim() || undefined,
          }),
        });
        const createData = await createRes.json();
        if (!createRes.ok) {
          throw new Error(createData?.error?.message || "创建模板失败");
        }
        templateId = createData.data.id as string;
        setDraftTemplateId(templateId);
      }
      const ok = await uploadAndScanVersion(templateId, file);
      if (ok) {
        setPhase("success");
        // 短暂展示成功反馈再刷新
        setTimeout(() => {
          setShowUpload(false);
          reset();
          router.refresh();
        }, 800);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "上传失败");
      setPhase("error");
    }
  }, [file, templateName, templateDesc, draftTemplateId, uploadAndScanVersion, reset, router]);

  const isBusy =
    phase === "creating-template" ||
    phase === "uploading-version" ||
    phase === "scanning";

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-[var(--ink)]">
            模板管理
          </h1>
          <p className="mt-1 text-sm text-[var(--ink-3)]">
            上传 Word 模板后系统会自动扫描占位符并按业务字段分组。
            只有已发布模板可以在生成报告时选择。
          </p>
        </div>
        <Button
          onClick={() => {
            setShowUpload(true);
            setPhase("selecting");
            setError(null);
          }}
        >
          <Plus className="h-3.5 w-3.5" aria-hidden />
          上传模板
        </Button>
      </div>

      {templates.length === 0 ? (
        <EmptyState
          icon={<LayoutIcon className="h-5 w-5" aria-hidden />}
          title="暂无模板"
          description="上传 Word 模板，系统会自动检查可填充位置。"
          action={
            <Button
              onClick={() => {
                setShowUpload(true);
                setPhase("selecting");
                setError(null);
              }}
            >
              <Plus className="h-3.5 w-3.5" aria-hidden />
              上传模板
            </Button>
          }
        />
      ) : (
        <div className="rounded-xl border border-[var(--border)] bg-white">
          {/* 桌面表格 */}
          <div className="hidden md:block overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="border-b border-[var(--border)] bg-[var(--muted-soft)]">
                <tr className="text-left text-xs font-medium text-[var(--ink-3)]">
                  <th className="px-5 py-2.5">名称与描述</th>
                  <th className="px-5 py-2.5">模板状态</th>
                  <th className="px-5 py-2.5">当前版本</th>
                  <th className="px-5 py-2.5">版本数量</th>
                  <th className="px-5 py-2.5">检查状态</th>
                  <th className="px-5 py-2.5 text-right">操作</th>
                </tr>
              </thead>
              <tbody>
                {templates.map((t) => {
                  const latest = t.versions[0];
                  return (
                    <tr
                      key={t.id}
                      className="border-b border-[var(--border-soft)] last:border-0 hover:bg-[var(--muted-soft)]"
                    >
                      <td className="px-5 py-3">
                        <Link
                          href={`/templates/${t.id}`}
                          className="text-sm font-medium text-[var(--ink)] hover:text-[var(--brand)]"
                        >
                          {t.name}
                        </Link>
                        {t.description && (
                          <div className="mt-0.5 max-w-xs truncate text-xs text-[var(--ink-4)]">
                            {t.description}
                          </div>
                        )}
                      </td>
                      <td className="px-5 py-3">
                        <StatusBadge tone={templateTone(t.status)}>
                          {TEMPLATE_STATUS_LABELS[t.status] ?? t.status}
                        </StatusBadge>
                      </td>
                      <td className="px-5 py-3 text-[var(--ink-2)]">
                        {t.currentVersionId
                          ? `v${latest?.version ?? "-"}`
                          : "—"}
                      </td>
                      <td className="px-5 py-3 text-[var(--ink-2)]">
                        {t._count.versions}
                      </td>
                      <td className="px-5 py-3">
                        <StatusBadge tone={preflightTone(latest?.preflightStatus)}>
                          {PREFLIGHT_LABELS[latest?.preflightStatus ?? ""] ??
                            (latest?.preflightStatus ?? "—")}
                        </StatusBadge>
                      </td>
                      <td className="px-5 py-3">
                        <div className="flex items-center justify-end gap-1">
                          <Link
                            href={`/templates/${t.id}`}
                            className="inline-flex h-8 items-center gap-1 rounded-md border border-[var(--border)] bg-white px-3 text-xs text-[var(--ink-2)] hover:bg-[var(--muted-soft)]"
                          >
                            详情
                          </Link>
                          <Link
                            href={`/templates/${t.id}/placeholders`}
                            className="inline-flex h-8 items-center gap-1 rounded-md border border-[var(--border)] bg-white px-3 text-xs text-[var(--ink-2)] hover:bg-[var(--muted-soft)]"
                          >
                            模板体检
                            <ChevronRight className="h-3 w-3" aria-hidden />
                          </Link>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {/* 移动卡片 */}
          <ul className="flex flex-col gap-3 p-3 md:hidden">
            {templates.map((t) => {
              const latest = t.versions[0];
              return (
                <li
                  key={t.id}
                  className="rounded-lg border border-[var(--border)] bg-white px-4 py-3"
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <Link
                        href={`/templates/${t.id}`}
                        className="block truncate text-sm font-medium text-[var(--ink)] hover:text-[var(--brand)]"
                      >
                        {t.name}
                      </Link>
                      {t.description && (
                        <div className="mt-0.5 text-xs text-[var(--ink-3)] line-clamp-2">
                          {t.description}
                        </div>
                      )}
                    </div>
                    <StatusBadge tone={templateTone(t.status)}>
                      {TEMPLATE_STATUS_LABELS[t.status] ?? t.status}
                    </StatusBadge>
                  </div>
                  <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-[var(--ink-3)]">
                    <span>
                      当前版本：
                      {t.currentVersionId ? `v${latest?.version ?? "-"}` : "—"}
                    </span>
                    <span>·</span>
                    <span>版本数：{t._count.versions}</span>
                  </div>
                  <div className="mt-2">
                    <StatusBadge tone={preflightTone(latest?.preflightStatus)}>
                      检查：
                      {PREFLIGHT_LABELS[latest?.preflightStatus ?? ""] ??
                        latest?.preflightStatus ??
                        "—"}
                    </StatusBadge>
                  </div>
                  <div className="mt-3 flex items-center gap-2">
                    <Link
                      href={`/templates/${t.id}`}
                      className="inline-flex h-8 items-center gap-1 rounded-md border border-[var(--border)] bg-white px-3 text-xs text-[var(--ink-2)] hover:bg-[var(--muted-soft)]"
                    >
                      详情
                    </Link>
                    <Link
                      href={`/templates/${t.id}/placeholders`}
                      className="inline-flex h-8 items-center gap-1 rounded-md border border-[var(--border)] bg-white px-3 text-xs text-[var(--ink-2)] hover:bg-[var(--muted-soft)]"
                    >
                      模板体检
                    </Link>
                  </div>
                </li>
              );
            })}
          </ul>
        </div>
      )}

      <Dialog
        open={showUpload}
        onClose={() => {
          if (isBusy) return;
          setShowUpload(false);
          reset();
        }}
        title="上传 Word 模板"
        description="上传 .docx 文件，系统会自动创建模板记录并扫描占位符。"
        size="md"
        footer={
          <>
            <Button
              variant="secondary"
              size="sm"
              disabled={isBusy}
              onClick={() => {
                setShowUpload(false);
                reset();
              }}
            >
              {phase === "scan-failed" || phase === "error" ? "关闭" : "取消"}
            </Button>
            <Button
              size="sm"
              disabled={isBusy || (!file && phase !== "scan-failed")}
              onClick={handleSubmit}
            >
              {phase === "creating-template" && "创建模板中…"}
              {phase === "uploading-version" && "上传版本中…"}
              {phase === "scanning" && "扫描占位符…"}
              {phase === "scan-failed" && "重试扫描"}
              {phase === "success" && "完成"}
              {(phase === "idle" || phase === "selecting" || phase === "error") &&
                "提交并扫描"}
            </Button>
          </>
        }
      >
        <div className="flex flex-col gap-4">
          {error && <Notice tone="danger">{error}</Notice>}

          {draftTemplateId && phase === "scan-failed" && (
            <Notice tone="warning" title="模板草稿已创建">
              模板已成功创建（ID: <span className="font-mono text-xs">{draftTemplateId}</span>），
              但版本扫描失败。重试时仅会重新上传版本，不会创建同名模板。
            </Notice>
          )}

          <FormField label="模板名称" htmlFor="template-name" required>
            <TextInput
              id="template-name"
              value={templateName}
              onChange={(e) => setTemplateName(e.target.value)}
              placeholder="如：用药体验与疗效反馈模板"
              disabled={isBusy || Boolean(draftTemplateId)}
            />
          </FormField>

          <FormField label="描述" htmlFor="template-desc" hint="可选">
            <Textarea
              id="template-desc"
              rows={2}
              value={templateDesc}
              onChange={(e) => setTemplateDesc(e.target.value)}
              disabled={isBusy || Boolean(draftTemplateId)}
            />
          </FormField>

          <FormField label="模板文件" required>
            <UploadZone
              accept=".docx"
              onFile={(f) => {
                if (!f.name.toLowerCase().endsWith(".docx")) {
                  setError("仅支持 .docx 格式的 Word 模板文件");
                  return;
                }
                setError(null);
                setFile(f);
                setPhase("selecting");
              }}
              status={
                isBusy
                  ? phase === "creating-template"
                    ? "uploading"
                    : phase === "uploading-version"
                      ? "uploading"
                      : "parsing"
                  : phase === "success"
                    ? "success"
                    : file
                      ? "success"
                      : phase === "scan-failed" || phase === "error"
                        ? "format-error"
                        : "idle"
              }
              filename={file?.name ?? null}
              hint="只允许 .docx 文件"
            />
          </FormField>

          <Notice tone="info">
            上传后模板会以「草稿」状态保存，需要在「模板体检」中确认占位符无误后才能在生成报告时选择。
          </Notice>
        </div>
      </Dialog>
    </div>
  );
}
