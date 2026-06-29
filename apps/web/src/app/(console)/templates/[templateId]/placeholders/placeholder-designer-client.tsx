"use client";

import { useMemo, useState } from "react";
import {
  classifyBusinessFields,
  type BusinessFieldEntry,
  type BusinessFieldStatus,
} from "@/server/templates/business-fields";
import {
  Button,
  Dialog,
  Notice,
  StatusBadge,
  cn,
} from "@/components/ui";
import { Layers } from "lucide-react";

interface Placeholder {
  id: string;
  key: string;
  type: string;
  occurrences: number;
  bindingPath: string | null;
  required: boolean;
  fallbackPolicy: string;
  exampleValue: unknown;
  renderRule: unknown;
}

interface Version {
  id: string;
  version: number;
  status: string;
  manifest: unknown;
}

interface Template {
  id: string;
  name: string;
  description: string | null;
}

const TYPE_LABELS: Record<string, string> = {
  field: "字段",
  block: "段落块",
  repeat: "重复块",
  table: "表格",
  media: "媒体",
};

const TYPE_BG: Record<string, string> = {
  field: "bg-[var(--brand-soft)] text-[var(--brand-hover)]",
  block: "bg-[var(--success-soft)] text-[var(--success)]",
  repeat: "bg-[#F3E8FF] text-[#6B21A8]",
  table: "bg-[var(--warning-soft)] text-[var(--warning)]",
  media: "bg-[#FCE7F3] text-[#9D174D]",
};

// 字段树：用于点击后自动填入 binding_path
const FIELD_TREE = {
  meta: [
    "report_title",
    "theme",
    "product",
    "region",
    "survey_period",
    "survey_period_display",
    "sample_size",
    "valid_count",
    "question_count",
    "report_date",
    "service_unit",
  ],
  sections: {
    preface: ["content"],
    project_background: ["content"],
    result_analysis: ["intro", "overview_charts", "dimensions"],
    summary: [
      "key_issue_items",
      "key_issue_analysis",
      "overall_analysis",
      "recommendations",
    ],
  },
  attachments: ["attachment1_name", "attachment2_name", "questions"],
};

const STATUS_TONE: Record<BusinessFieldStatus, "success" | "warning" | "danger"> = {
  recognized: "success",
  needs_confirm: "warning",
  needs_fix: "danger",
};

const STATUS_LABEL: Record<BusinessFieldStatus, string> = {
  recognized: "已识别",
  needs_confirm: "需确认",
  needs_fix: "需修复",
};

export default function PlaceholderDesignerClient({
  template,
  version,
  placeholders,
}: {
  template: Template;
  version: Version;
  placeholders: Placeholder[];
}) {
  const [mode, setMode] = useState<"normal" | "advanced">("normal");
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const [bindingPath, setBindingPath] = useState("");
  const [required, setRequired] = useState(false);
  const [fallbackPolicy, setFallbackPolicy] = useState("fail");
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [messageTone, setMessageTone] = useState<"success" | "error">("success");
  const [fieldTreeMobileOpen, setFieldTreeMobileOpen] = useState(false);

  const scanResult = useMemo(
    () =>
      classifyBusinessFields(
        placeholders.map((p) => ({
          key: p.key,
          occurrences: p.occurrences,
          bindingPath: p.bindingPath,
        })),
      ),
    [placeholders],
  );

  const summary = useMemo(() => {
    const acc = { recognized: 0, needs_confirm: 0, needs_fix: 0 };
    for (const entry of scanResult.entries) acc[entry.status] += 1;
    return acc;
  }, [scanResult]);

  const selected = placeholders.find((p) => p.key === selectedKey);

  const handleSelect = (p: Placeholder) => {
    setSelectedKey(p.key);
    setBindingPath(p.bindingPath ?? "");
    setRequired(p.required);
    setFallbackPolicy(p.fallbackPolicy);
    setMessage(null);
  };

  const handleSave = async () => {
    if (!selected) return;
    setSaving(true);
    setMessage(null);
    try {
      const res = await fetch(`/api/placeholders/${selected.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          binding_path: bindingPath || null,
          required,
          fallback_policy: fallbackPolicy,
        }),
      });
      if (!res.ok) {
        const data = await res.json();
        throw new Error(data.error?.message || "保存失败");
      }
      setMessage("已保存");
      setMessageTone("success");
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "保存失败");
      setMessageTone("error");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-[var(--ink)]">
            模板体检 · {template.name}
          </h1>
          <p className="mt-1 text-sm text-[var(--ink-3)]">
            版本 v{version.version} · 占位符仅可修改 binding_path / required / fallback_policy。
          </p>
        </div>
        <div
          role="tablist"
          aria-label="体检模式切换"
          className="inline-flex rounded-md border border-[var(--border)] bg-white p-0.5 text-xs"
        >
          <button
            role="tab"
            aria-selected={mode === "normal"}
            onClick={() => setMode("normal")}
            className={cn(
              "rounded px-3 py-1.5 transition-colors",
              mode === "normal"
                ? "bg-[var(--ink)] text-white"
                : "text-[var(--ink-3)] hover:text-[var(--ink)]",
            )}
          >
            普通模式
          </button>
          <button
            role="tab"
            aria-selected={mode === "advanced"}
            onClick={() => setMode("advanced")}
            className={cn(
              "rounded px-3 py-1.5 transition-colors",
              mode === "advanced"
                ? "bg-[var(--ink)] text-white"
                : "text-[var(--ink-3)] hover:text-[var(--ink)]",
            )}
          >
            高级模式
          </button>
        </div>
      </div>

      {mode === "normal" ? (
        <NormalModeView
          entries={scanResult.entries}
          unknownPlaceholders={scanResult.unknownPlaceholders}
          summary={summary}
        />
      ) : (
        <AdvancedModeView
          placeholders={placeholders}
          selected={selected}
          selectedKey={selectedKey}
          bindingPath={bindingPath}
          required={required}
          fallbackPolicy={fallbackPolicy}
          saving={saving}
          message={message}
          messageTone={messageTone}
          onSelect={handleSelect}
          onBindingPathChange={setBindingPath}
          onRequiredChange={setRequired}
          onFallbackPolicyChange={setFallbackPolicy}
          onSave={handleSave}
          onOpenFieldTreeMobile={() => setFieldTreeMobileOpen(true)}
        />
      )}

      <Dialog
        open={fieldTreeMobileOpen}
        onClose={() => setFieldTreeMobileOpen(false)}
        title="字段树"
        description="点击字段路径自动填入到绑定路径"
        size="md"
      >
        <FieldTree
          onSelect={(path) => {
            setBindingPath(path);
            setFieldTreeMobileOpen(false);
          }}
        />
      </Dialog>
    </div>
  );
}

// ──────────────────── 普通模式 ────────────────────
function NormalModeView({
  entries,
  unknownPlaceholders,
  summary,
}: {
  entries: BusinessFieldEntry[];
  unknownPlaceholders: { key: string }[];
  summary: { recognized: number; needs_confirm: number; needs_fix: number };
}) {
  return (
    <div className="flex flex-col gap-4">
      <div className="grid gap-3 sm:grid-cols-3">
        <SummaryCard label="已识别" count={summary.recognized} tone="success" />
        <SummaryCard label="需确认" count={summary.needs_confirm} tone="warning" />
        <SummaryCard label="需修复" count={summary.needs_fix} tone="danger" />
      </div>

      <section className="rounded-xl border border-[var(--border)] bg-white">
        <div className="border-b border-[var(--border)] px-5 py-3 text-sm font-medium text-[var(--ink)]">
          模板填充位置体检结果
        </div>
        <ul className="divide-y divide-[var(--border-soft)]">
          {entries.map((entry) => (
            <li key={entry.id} className="px-5 py-4">
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <div className="text-sm font-medium text-[var(--ink)]">
                      {entry.label}
                    </div>
                    <StatusBadge tone={STATUS_TONE[entry.status]}>
                      {STATUS_LABEL[entry.status]}
                    </StatusBadge>
                    {entry.required && (
                      <span className="text-[11px] text-[var(--danger)]">必需</span>
                    )}
                  </div>
                  <div className="mt-1 text-xs text-[var(--ink-3)]">
                    {entry.description}
                  </div>
                  <div className="mt-2 text-xs text-[var(--ink-2)]">
                    <span className="text-[var(--ink-4)]">Word 中出现：</span>
                    {entry.occurrences} 次
                  </div>
                  <div className="mt-1 text-xs text-[var(--ink-2)]">
                    <span className="text-[var(--ink-4)]">下一步：</span>
                    {entry.hint}
                  </div>
                </div>
              </div>
            </li>
          ))}
        </ul>
      </section>

      {unknownPlaceholders.length > 0 && (
        <Notice tone="warning" title={`模板中还有 ${unknownPlaceholders.length} 个未归类的填充位置`}>
          如果不在业务字段目录中，可能是自定义占位符；请切换到「高级模式」查看详情。
        </Notice>
      )}
    </div>
  );
}

function SummaryCard({
  label,
  count,
  tone,
}: {
  label: string;
  count: number;
  tone: "success" | "warning" | "danger";
}) {
  return (
    <div className="rounded-xl border border-[var(--border)] bg-white px-5 py-4">
      <StatusBadge tone={tone}>{label}</StatusBadge>
      <div className="mt-3 text-2xl font-semibold tracking-tight text-[var(--ink)]">
        {count}
      </div>
    </div>
  );
}

// ──────────────────── 高级模式 ────────────────────
function AdvancedModeView({
  placeholders,
  selected,
  selectedKey,
  bindingPath,
  required,
  fallbackPolicy,
  saving,
  message,
  messageTone,
  onSelect,
  onBindingPathChange,
  onRequiredChange,
  onFallbackPolicyChange,
  onSave,
  onOpenFieldTreeMobile,
}: {
  placeholders: Placeholder[];
  selected: Placeholder | undefined;
  selectedKey: string | null;
  bindingPath: string;
  required: boolean;
  fallbackPolicy: string;
  saving: boolean;
  message: string | null;
  messageTone: "success" | "error";
  onSelect: (p: Placeholder) => void;
  onBindingPathChange: (v: string) => void;
  onRequiredChange: (v: boolean) => void;
  onFallbackPolicyChange: (v: string) => void;
  onSave: () => void;
  onOpenFieldTreeMobile: () => void;
}) {
  return (
    <div className="grid gap-4 lg:grid-cols-[280px_minmax(0,1fr)_260px]">
      {/* 左：占位符列表 */}
      <section className="flex max-h-[70vh] flex-col rounded-xl border border-[var(--border)] bg-white">
        <div className="border-b border-[var(--border)] px-4 py-3 text-sm font-medium text-[var(--ink)]">
          占位符列表 · 共 {placeholders.length}
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto">
          {placeholders.length === 0 ? (
            <div className="px-4 py-8 text-center text-xs text-[var(--ink-4)]">
              未扫描到占位符
            </div>
          ) : (
            <ul>
              {placeholders.map((p) => (
                <li key={p.id}>
                  <button
                    type="button"
                    onClick={() => onSelect(p)}
                    aria-current={selectedKey === p.key ? "true" : undefined}
                    className={cn(
                      "flex w-full items-start justify-between gap-2 border-l-2 px-4 py-2.5 text-left transition-colors",
                      selectedKey === p.key
                        ? "border-[var(--brand)] bg-[var(--brand-soft)]"
                        : "border-transparent hover:bg-[var(--muted-soft)]",
                    )}
                  >
                    <div className="min-w-0">
                      <div className="truncate font-mono text-xs text-[var(--ink)]">
                        {p.key}
                      </div>
                      <div className="mt-1 flex items-center gap-1.5">
                        <span
                          className={cn(
                            "inline-flex items-center rounded px-1.5 py-0.5 text-[10px] font-medium",
                            TYPE_BG[p.type] ?? "bg-[var(--muted)] text-[var(--ink-3)]",
                          )}
                        >
                          {TYPE_LABELS[p.type] ?? p.type}
                        </span>
                        {p.required && (
                          <span className="text-[10px] font-medium text-[var(--danger)]">
                            必填
                          </span>
                        )}
                      </div>
                    </div>
                    <span className="shrink-0 text-[10px] text-[var(--ink-4)]">
                      ×{p.occurrences}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      </section>

      {/* 中：配置区 */}
      <section className="flex max-h-[70vh] flex-col rounded-xl border border-[var(--border)] bg-white">
        <div className="flex items-center justify-between gap-3 border-b border-[var(--border)] px-5 py-3">
          <div className="text-sm font-medium text-[var(--ink)]">占位符配置</div>
          <button
            type="button"
            onClick={onOpenFieldTreeMobile}
            className="inline-flex items-center gap-1 rounded-md border border-[var(--border)] bg-white px-2.5 py-1 text-xs text-[var(--ink-2)] hover:bg-[var(--muted-soft)] lg:hidden"
          >
            <Layers className="h-3.5 w-3.5" aria-hidden />
            字段树
          </button>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto p-5">
          {selected ? (
            <div className="flex flex-col gap-5">
              <div>
                <label className="block text-xs text-[var(--ink-4)] mb-1">
                  占位符 Key
                </label>
                <div className="rounded-md border border-[var(--border)] bg-[var(--muted-soft)] px-3 py-2 text-sm font-mono">
                  {selected.key}
                </div>
              </div>

              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <label className="block text-xs text-[var(--ink-4)] mb-1">类型</label>
                  <span
                    className={cn(
                      "inline-flex items-center rounded px-2.5 py-1 text-xs font-medium",
                      TYPE_BG[selected.type] ?? "bg-[var(--muted)] text-[var(--ink-3)]",
                    )}
                  >
                    {TYPE_LABELS[selected.type] ?? selected.type}
                  </span>
                </div>
                <div>
                  <label className="block text-xs text-[var(--ink-4)] mb-1">出现次数</label>
                  <div className="text-sm text-[var(--ink)]">{selected.occurrences}</div>
                </div>
              </div>

              <div>
                <label htmlFor="binding-path" className="block text-xs text-[var(--ink-4)] mb-1">
                  绑定内容路径
                </label>
                <input
                  id="binding-path"
                  type="text"
                  value={bindingPath}
                  onChange={(e) => onBindingPathChange(e.target.value)}
                  placeholder="如：meta.product"
                  className="block w-full rounded-md border border-[var(--border)] bg-white px-3 py-2 text-sm font-mono focus:outline-none focus:ring-2 focus:ring-[var(--brand-ring)] focus:border-[var(--brand)]"
                />
                <div className="mt-1 text-xs text-[var(--ink-4)]">
                  使用点号分隔的路径，可点击右侧字段树自动填入。
                </div>
              </div>

              <div className="grid gap-4 sm:grid-cols-2">
                <label className="flex cursor-pointer items-center gap-2 text-sm text-[var(--ink-2)]">
                  <input
                    type="checkbox"
                    checked={required}
                    onChange={(e) => onRequiredChange(e.target.checked)}
                    className="accent-[var(--brand)]"
                  />
                  <span>必填</span>
                </label>
                <div>
                  <label htmlFor="fallback" className="block text-xs text-[var(--ink-4)] mb-1">
                    缺失策略
                  </label>
                  <select
                    id="fallback"
                    value={fallbackPolicy}
                    onChange={(e) => onFallbackPolicyChange(e.target.value)}
                    className="block w-full rounded-md border border-[var(--border)] bg-white px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-[var(--brand-ring)] focus:border-[var(--brand)]"
                  >
                    <option value="fail">fail · 缺失即失败</option>
                    <option value="empty">empty · 允许空值</option>
                    <option value="default">default · 使用默认值</option>
                  </select>
                </div>
              </div>

              <div>
                <label className="block text-xs text-[var(--ink-4)] mb-1">示例值</label>
                <div className="max-h-32 overflow-y-auto rounded-md border border-[var(--border)] bg-[var(--muted-soft)] px-3 py-2 text-xs text-[var(--ink-3)]">
                  {selected.exampleValue
                    ? JSON.stringify(selected.exampleValue, null, 2)
                    : "无"}
                </div>
              </div>

              <div className="flex items-center gap-3">
                <Button onClick={onSave} disabled={saving}>
                  {saving ? "保存中…" : "保存"}
                </Button>
                {message && (
                  <span
                    role="status"
                    className={cn(
                      "text-sm",
                      messageTone === "success"
                        ? "text-[var(--success)]"
                        : "text-[var(--danger)]",
                    )}
                  >
                    {message}
                  </span>
                )}
              </div>
            </div>
          ) : (
            <div className="flex h-full items-center justify-center text-sm text-[var(--ink-4)]">
              选择左侧占位符进行配置
            </div>
          )}
        </div>
      </section>

      {/* 右：字段树（桌面端常驻） */}
      <section className="hidden max-h-[70vh] flex-col rounded-xl border border-[var(--border)] bg-white lg:flex">
        <div className="border-b border-[var(--border)] px-4 py-3 text-sm font-medium text-[var(--ink)]">
          字段树
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto p-3">
          <div className="mb-2 text-xs text-[var(--ink-4)]">
            点击字段路径自动填入到绑定路径
          </div>
          <FieldTree onSelect={onBindingPathChange} />
        </div>
      </section>
    </div>
  );
}

// ──────────────────── 字段树渲染 ────────────────────
function FieldTree({
  onSelect,
}: {
  onSelect: (path: string) => void;
}) {
  return <>{renderTree(FIELD_TREE, "", onSelect)}</>;
}

function renderTree(
  obj: unknown,
  prefix: string,
  onSelect: (path: string) => void,
): React.ReactNode {
  if (typeof obj === "string") {
    const path = prefix ? `${prefix}.${obj}` : obj;
    return (
      <button
        key={path}
        type="button"
        onClick={() => onSelect(path)}
        className="block w-full rounded px-2 py-1 text-left text-xs font-mono text-[var(--ink-2)] hover:bg-[var(--muted)]"
      >
        {obj}
      </button>
    );
  }
  if (Array.isArray(obj)) {
    return obj.map((item) => renderTree(item, prefix, onSelect));
  }
  if (typeof obj === "object" && obj !== null) {
    return Object.entries(obj).map(([key, value]) => {
      const path = prefix ? `${prefix}.${key}` : key;
      return (
        <div key={path}>
          <div className="px-2 py-1 text-xs font-medium text-[var(--ink)]">{key}</div>
          <div className="border-l border-[var(--border-soft)] pl-3">
            {renderTree(value, path, onSelect)}
          </div>
        </div>
      );
    });
  }
  return null;
}
