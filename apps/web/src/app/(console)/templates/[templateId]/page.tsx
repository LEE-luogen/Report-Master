import Link from "next/link";
import { notFound } from "next/navigation";
import { ChevronRight } from "lucide-react";

import { prisma } from "@/server/db";
import { StatusBadge } from "@/components/ui";

import TemplateDetailHeaderClient from "./template-detail-header-client";

const TEMPLATE_STATUS_LABELS: Record<string, string> = {
  draft: "草稿",
  published: "已发布",
  archived: "已归档",
};

function templateTone(status: string) {
  if (status === "published") return "success" as const;
  return "neutral" as const;
}

const TYPE_LABELS: Record<string, string> = {
  field: "字段",
  block: "段落块",
  repeat: "重复块",
  table: "表格",
  media: "媒体",
};

const TYPE_BG_CLASSES: Record<string, string> = {
  field: "bg-[var(--brand-soft)] text-[var(--brand-hover)]",
  block: "bg-[var(--success-soft)] text-[var(--success)]",
  repeat: "bg-[#F3E8FF] text-[#6B21A8]",
  table: "bg-[var(--warning-soft)] text-[var(--warning)]",
  media: "bg-[#FCE7F3] text-[#9D174D]",
};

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

function formatTime(d: Date | null | undefined): string {
  if (!d) return "—";
  const y = d.getFullYear();
  const m = (d.getMonth() + 1).toString().padStart(2, "0");
  const day = d.getDate().toString().padStart(2, "0");
  const h = d.getHours().toString().padStart(2, "0");
  const mi = d.getMinutes().toString().padStart(2, "0");
  return `${y}-${m}-${day} ${h}:${mi}`;
}

const DEV_CREATED_BY_ID = "dev-system-user";

export default async function TemplateDetailPage({
  params,
}: {
  params: Promise<{ templateId: string }>;
}) {
  const { templateId } = await params;

  const template = await prisma.template.findUnique({
    where: { id: templateId },
    include: {
      currentVersion: true,
      versions: {
        orderBy: { version: "desc" },
        include: { _count: { select: { placeholders: true } } },
      },
    },
  });

  if (!template) notFound();

  const current = template.currentVersion ?? template.versions[0];
  const placeholders = current
    ? await prisma.placeholder.findMany({
        where: { templateVersionId: current.id },
        orderBy: { key: "asc" },
      })
    : [];

  const typeCounts = placeholders.reduce<Record<string, number>>((acc, p) => {
    acc[p.type] = (acc[p.type] ?? 0) + 1;
    return acc;
  }, {});

  const canEdit = template.createdById === DEV_CREATED_BY_ID;

  return (
    <div className="flex flex-col gap-6">
      <TemplateDetailHeaderClient
        templateId={template.id}
        initialName={template.name}
        initialDescription={template.description}
        status={template.status}
        hasCurrentVersion={!!current}
        canEdit={canEdit}
      />

      {/* 基本信息 */}
      <section className="rounded-xl border border-[var(--border)] bg-white p-5">
        <div className="text-sm font-medium text-[var(--ink)]">基本信息</div>
        <dl className="mt-4 grid gap-x-8 gap-y-3 text-sm sm:grid-cols-2">
          <DetailRow label="模板 ID" value={<span className="font-mono text-xs">{template.id}</span>} />
          <DetailRow label="当前版本" value={current ? `v${current.version}` : "—"} />
          <DetailRow label="创建时间" value={formatTime(template.createdAt)} />
          <DetailRow label="更新时间" value={formatTime(template.updatedAt)} />
        </dl>
      </section>

      {/* 模板体检概览 */}
      <section className="rounded-xl border border-[var(--border)] bg-white p-5">
        <div className="flex items-center justify-between">
          <div className="text-sm font-medium text-[var(--ink)]">模板体检概览</div>
          <div className="text-xs text-[var(--ink-3)]">
            共 {placeholders.length} 个填充位置
          </div>
        </div>
        {placeholders.length === 0 ? (
          <div className="mt-4 rounded-lg border border-dashed border-[var(--border)] bg-[var(--canvas)] px-4 py-6 text-center text-sm text-[var(--ink-4)]">
            暂无填充位置（请确认模板已上传并完成体检）
          </div>
        ) : (
          <div className="mt-4 flex flex-wrap gap-2">
            {(["field", "block", "repeat", "table", "media"] as const).map((type) => (
              <span
                key={type}
                className={`inline-flex items-center gap-1.5 rounded px-2.5 py-1 text-xs font-medium ${TYPE_BG_CLASSES[type]}`}
              >
                {TYPE_LABELS[type]} × {typeCounts[type] ?? 0}
              </span>
            ))}
          </div>
        )}
      </section>

      {/* 版本列表 */}
      <section className="rounded-xl border border-[var(--border)] bg-white">
        <div className="border-b border-[var(--border)] px-5 py-3 text-sm font-medium text-[var(--ink)]">
          版本列表
        </div>
        {template.versions.length === 0 ? (
          <div className="px-5 py-12 text-center text-sm text-[var(--ink-4)]">暂无版本</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-[var(--muted-soft)] text-left text-xs font-medium text-[var(--ink-3)]">
                <tr className="border-b border-[var(--border)]">
                  <th className="px-5 py-2.5">版本</th>
                  <th className="px-5 py-2.5">状态</th>
                  <th className="px-5 py-2.5">检查状态</th>
                  <th className="px-5 py-2.5">填充位置</th>
                  <th className="px-5 py-2.5">创建时间</th>
                  <th className="px-5 py-2.5">发布时间</th>
                  <th className="px-5 py-2.5 text-right">操作</th>
                </tr>
              </thead>
              <tbody>
                {template.versions.map((v) => (
                  <tr
                    key={v.id}
                    className={`border-b border-[var(--border-soft)] last:border-0 hover:bg-[var(--muted-soft)] ${
                      v.id === template.currentVersionId ? "bg-[var(--brand-soft)]/30" : ""
                    }`}
                  >
                    <td className="px-5 py-3">
                      <span className="font-medium">v{v.version}</span>
                      {v.id === template.currentVersionId && (
                        <span className="ml-2 inline-flex items-center rounded bg-[var(--brand-soft)] px-1.5 py-0.5 text-[10px] font-medium text-[var(--brand-hover)]">
                          当前
                        </span>
                      )}
                    </td>
                    <td className="px-5 py-3">
                      <StatusBadge tone={templateTone(v.status)}>
                        {TEMPLATE_STATUS_LABELS[v.status] ?? v.status}
                      </StatusBadge>
                    </td>
                    <td className="px-5 py-3">
                      <StatusBadge tone={preflightTone(v.preflightStatus)}>
                        {PREFLIGHT_LABELS[v.preflightStatus ?? ""] ?? v.preflightStatus ?? "—"}
                      </StatusBadge>
                    </td>
                    <td className="px-5 py-3 text-[var(--ink-2)]">{v._count.placeholders}</td>
                    <td className="px-5 py-3 text-[var(--ink-3)]">{formatTime(v.createdAt)}</td>
                    <td className="px-5 py-3 text-[var(--ink-3)]">{formatTime(v.publishedAt)}</td>
                    <td className="px-5 py-3 text-right">
                      {v.id === current?.id && (
                        <Link
                          href={`/templates/${template.id}/placeholders`}
                          className="inline-flex items-center gap-1 text-xs text-[var(--brand)] hover:underline"
                        >
                          模板体检
                          <ChevronRight className="h-3 w-3" aria-hidden />
                        </Link>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}

function DetailRow({
  label,
  value,
}: {
  label: string;
  value: React.ReactNode;
}) {
  return (
    <div className="flex items-baseline justify-between gap-3 border-b border-[var(--border-soft)] pb-2 last:border-0 last:pb-0 sm:border-0 sm:pb-0">
      <dt className="text-xs text-[var(--ink-4)]">{label}</dt>
      <dd className="text-sm text-[var(--ink)]">{value}</dd>
    </div>
  );
}
