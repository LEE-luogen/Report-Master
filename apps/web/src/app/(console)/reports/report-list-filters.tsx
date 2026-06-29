"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { Search, RotateCcw } from "lucide-react";
import { Button, FormField, Select, TextInput } from "@/components/ui";

interface OptionItem {
  value: string;
  label: string;
}

interface NamedItem {
  id: string;
  name: string;
}

const PAGE_SIZE_OPTIONS = [20, 50, 100];

export default function ReportListFilters({
  initialTitle,
  initialThemeId,
  initialProductId,
  initialStatus,
  initialPageSize,
  themes,
  products,
  statusOptions,
}: {
  initialTitle: string;
  initialThemeId: string;
  initialProductId: string;
  initialStatus: string;
  initialPageSize: number;
  themes: NamedItem[];
  products: NamedItem[];
  statusOptions: OptionItem[];
}) {
  const router = useRouter();
  const sp = useSearchParams();

  const [title, setTitle] = useState(initialTitle);
  const [themeId, setThemeId] = useState(initialThemeId);
  const [productId, setProductId] = useState(initialProductId);
  const [status, setStatus] = useState(initialStatus);
  const [pageSize, setPageSize] = useState(initialPageSize);

  function buildHref(params: {
    title?: string;
    themeId?: string;
    productId?: string;
    status?: string;
    page?: number;
    pageSize?: number;
  }): string {
    const next = new URLSearchParams();
    if (params.title) next.set("title", params.title);
    if (params.themeId) next.set("theme_id", params.themeId);
    if (params.productId) next.set("product_id", params.productId);
    if (params.status) next.set("status", params.status);
    if (params.page && params.page > 1) next.set("page", String(params.page));
    if (params.pageSize) next.set("page_size", String(params.pageSize));
    const q = next.toString();
    return q ? `/reports?${q}` : "/reports";
  }

  function handleSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    router.push(
      buildHref({
        title: title.trim(),
        themeId,
        productId,
        status,
        page: 1,
        pageSize,
      }),
    );
  }

  function handleReset() {
    setTitle("");
    setThemeId("");
    setProductId("");
    setStatus("");
    router.push(
      buildHref({
        pageSize: sp.get("page_size") ? Number(sp.get("page_size")) : undefined,
      }),
    );
  }

  return (
    <form
      onSubmit={handleSubmit}
      className="grid gap-3 rounded-xl border border-[var(--border)] bg-white p-4 sm:grid-cols-2 lg:grid-cols-5"
    >
      <FormField label="标题">
        <div className="relative">
          <Search
            className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--ink-4)]"
            aria-hidden
          />
          <TextInput
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="按标题模糊查询"
            className="pl-8"
          />
        </div>
      </FormField>

      <FormField label="主题">
        <Select value={themeId} onChange={(e) => setThemeId(e.target.value)}>
          <option value="">全部主题</option>
          {themes.map((t) => (
            <option key={t.id} value={t.id}>
              {t.name}
            </option>
          ))}
        </Select>
      </FormField>

      <FormField label="品种">
        <Select value={productId} onChange={(e) => setProductId(e.target.value)}>
          <option value="">全部品种</option>
          {products.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </Select>
      </FormField>

      <FormField label="状态">
        <Select value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">全部状态</option>
          {statusOptions.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </Select>
      </FormField>

      <FormField label="每页">
        <Select
          value={pageSize}
          onChange={(e) => setPageSize(Number(e.target.value))}
        >
          {PAGE_SIZE_OPTIONS.map((s) => (
            <option key={s} value={s}>
              {s} 条
            </option>
          ))}
        </Select>
      </FormField>

      <div className="col-span-full flex items-center justify-end gap-2">
        <Button type="button" variant="secondary" size="sm" onClick={handleReset}>
          <RotateCcw className="h-3.5 w-3.5" aria-hidden />
          重置
        </Button>
        <Button type="submit" size="sm">
          查询
        </Button>
      </div>
    </form>
  );
}
