"use client";

import { useState, useEffect } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Plus,
  FileText,
  LayoutTemplate,
  Menu,
  X,
  Stethoscope,
  ChevronRight,
  PanelLeftClose,
  PanelLeftOpen,
} from "lucide-react";
import { cn } from "@/components/ui/cn";

const NAV_ITEMS = [
  { href: "/reports/new", label: "生成报告", icon: Plus },
  { href: "/reports", label: "报告记录", icon: FileText },
  { href: "/templates", label: "模板管理", icon: LayoutTemplate },
];

function isActive(pathname: string, href: string): boolean {
  if (href === "/reports") {
    // 报告记录：精确匹配 /reports，且不能命中 /reports/new
    return pathname === "/reports" || /^\/reports\/[^/]+/.test(pathname) && !pathname.startsWith("/reports/new");
  }
  if (href === "/reports/new") {
    return pathname === "/reports/new";
  }
  if (href === "/templates") {
    return pathname === "/templates" || pathname.startsWith("/templates/");
  }
  return false;
}

function BrandLink() {
  return (
    <Link href="/" className="flex items-center gap-2" aria-label="返回首页">
      <span
        aria-hidden
        className="flex h-7 w-7 items-center justify-center rounded-md bg-[var(--brand)] text-white"
      >
        <Stethoscope className="h-4 w-4" />
      </span>
      <span className="text-sm font-semibold tracking-tight text-[var(--ink)]">
        报告大师
      </span>
    </Link>
  );
}

function NavItems({
  pathname,
  collapsed,
  onNavigate,
}: {
  pathname: string;
  collapsed?: boolean;
  onNavigate?: () => void;
}) {
  return (
    <nav className="flex flex-col gap-0.5 p-2" aria-label="主菜单">
      {NAV_ITEMS.map((item) => {
        const Icon = item.icon;
        const active = isActive(pathname, item.href);
        return (
          <Link
            key={item.href}
            href={item.href}
            onClick={onNavigate}
            aria-current={active ? "page" : undefined}
            className={cn(
              "group relative flex items-center gap-2.5 rounded-md px-3 py-2 text-sm transition-colors",
              collapsed && "justify-center px-2",
              active
                ? "bg-[var(--brand-soft)] text-[var(--brand-hover)] font-medium"
                : "text-[var(--ink-2)] hover:bg-[var(--muted)]",
            )}
            title={collapsed ? item.label : undefined}
          >
            <Icon className="h-4 w-4 shrink-0" aria-hidden />
            {!collapsed && <span>{item.label}</span>}
          </Link>
        );
      })}
    </nav>
  );
}

/**
 * 面包屑：根据 pathname 推导出当前所在页面。
 * 一级菜单基于 NAV_ITEMS；其它路径用通用规则。
 */
function deriveBreadcrumbs(pathname: string): { label: string; href?: string }[] {
  if (pathname === "/reports/new") {
    return [{ label: "生成报告" }];
  }
  if (pathname === "/reports") {
    return [{ label: "报告记录" }];
  }
  if (pathname.startsWith("/reports/")) {
    return [
      { label: "报告记录", href: "/reports" },
      { label: "报告详情" },
    ];
  }
  if (pathname === "/templates") {
    return [{ label: "模板管理" }];
  }
  if (/^\/templates\/[^/]+\/placeholders$/.test(pathname)) {
    return [
      { label: "模板管理", href: "/templates" },
      { label: "模板详情", href: pathname.replace(/\/placeholders$/, "") },
      { label: "模板体检" },
    ];
  }
  if (/^\/templates\/[^/]+$/.test(pathname)) {
    return [
      { label: "模板管理", href: "/templates" },
      { label: "模板详情" },
    ];
  }
  return [];
}

function Breadcrumbs({ pathname }: { pathname: string }) {
  const items = deriveBreadcrumbs(pathname);
  if (items.length === 0) return null;
  return (
    <nav aria-label="面包屑" className="flex items-center gap-1 text-sm">
      {items.map((item, i) => (
        <span key={`${i}-${item.label}`} className="flex items-center gap-1">
          {i > 0 && (
            <ChevronRight
              className="h-3.5 w-3.5 text-[var(--ink-5)]"
              aria-hidden
            />
          )}
          {item.href ? (
            <Link
              href={item.href}
              className="text-[var(--ink-4)] hover:text-[var(--ink-2)]"
            >
              {item.label}
            </Link>
          ) : (
            <span className="font-medium text-[var(--ink)]">{item.label}</span>
          )}
        </span>
      ))}
    </nav>
  );
}

export default function ConsoleShell({
  children,
}: {
  children: React.ReactNode;
}) {
  const pathname = usePathname() || "/";
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(true);
  const [width, setWidth] = useState<number | null>(null);

  // 跟踪窗口宽度，决定移动端 vs 桌面端。
  // <1024 抽屉；>=1024 可折叠侧栏。
  // 从移动端切换到桌面端时自动收起侧栏。
  useEffect(() => {
    function update() {
      const w = window.innerWidth;
      setWidth(w);
      // eslint-disable-next-line react-hooks/set-state-in-effect -- 视口同步副作用：drawer 初始即为 false，仅在用户手动打开后 resize 到桌面时触发一次关闭。
      if (w >= 1024) setDrawerOpen(false);
    }
    update();
    window.addEventListener("resize", update);
    return () => window.removeEventListener("resize", update);
  }, []);

  useEffect(() => {
    if (!drawerOpen) return;
    const handle = (e: KeyboardEvent) => {
      if (e.key === "Escape") setDrawerOpen(false);
    };
    document.addEventListener("keydown", handle);
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", handle);
      document.body.style.overflow = prev;
    };
  }, [drawerOpen]);

  const isMobile = width !== null && width < 1024;

  // 报告详情页采用 full-bleed 布局：双栏工作台需要独立滚动且占满主区域。
  // 其它控制台页面保持原有最大宽度与 padding。
  // 排除 /reports/new，避免生成报告页面错误使用详情页全宽模式。
  const isReportDetail = /^\/reports\/(?!new)[^/]+$/.test(pathname);

  return (
    <div className={cn(
      "flex flex-col bg-[var(--canvas)]",
      isReportDetail ? "h-dvh overflow-hidden" : "min-h-dvh"
    )}>
      {/* 桌面侧栏 */}
      {!isMobile && (
        <aside
          className={cn(
            "fixed inset-y-0 left-0 z-20 flex flex-col border-r border-[var(--border)] bg-white transition-[width] duration-200",
            sidebarCollapsed ? "w-16" : "w-56",
          )}
        >
          <div className="flex h-14 items-center px-3">
            {sidebarCollapsed ? (
              <Link
                href="/"
                aria-label="返回首页"
                className="flex h-7 w-7 items-center justify-center rounded-md bg-[var(--brand)] text-white"
              >
                <Stethoscope className="h-4 w-4" aria-hidden />
              </Link>
            ) : (
              <BrandLink />
            )}
          </div>
          <div className="flex-1 overflow-y-auto">
            <NavItems pathname={pathname} collapsed={sidebarCollapsed} />
          </div>
          <div className="border-t border-[var(--border)] p-2">
            <button
              type="button"
              onClick={() => setSidebarCollapsed((v) => !v)}
              aria-label={sidebarCollapsed ? "展开侧栏" : "收起侧栏"}
              className={cn(
                "flex w-full items-center gap-2 rounded-md px-3 py-2 text-sm text-[var(--ink-3)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--ink)]",
                sidebarCollapsed && "justify-center px-2",
              )}
            >
              {sidebarCollapsed ? (
                <PanelLeftOpen className="h-4 w-4 shrink-0" aria-hidden />
              ) : (
                <>
                  <PanelLeftClose className="h-4 w-4 shrink-0" aria-hidden />
                  <span>收起侧栏</span>
                </>
              )}
            </button>
          </div>
        </aside>
      )}

      {/* 移动端抽屉 */}
      {isMobile && drawerOpen && (
        <div
          className="fixed inset-0 z-40 bg-black/40"
          role="presentation"
          onClick={() => setDrawerOpen(false)}
        >
          <aside
            role="dialog"
            aria-modal="true"
            aria-label="主菜单"
            className="fixed inset-y-0 left-0 flex w-64 flex-col bg-white shadow-[var(--shadow-overlay)]"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex h-14 items-center justify-between px-4 border-b border-[var(--border)]">
              <BrandLink />
              <button
                type="button"
                aria-label="关闭菜单"
                onClick={() => setDrawerOpen(false)}
                className="rounded-md p-1.5 text-[var(--ink-3)] hover:bg-[var(--muted)]"
              >
                <X className="h-4 w-4" aria-hidden />
              </button>
            </div>
            <div className="flex-1 overflow-y-auto">
              <NavItems
                pathname={pathname}
                onNavigate={() => setDrawerOpen(false)}
              />
            </div>
          </aside>
        </div>
      )}

      {/* 主区 */}
      <div
        className={cn(
            "flex min-w-0 flex-1 min-h-0 flex-col transition-[padding] duration-200",
            !isMobile && (sidebarCollapsed ? "pl-16" : "pl-56"),
          )}
      >
        <header className="sticky top-0 z-10 flex h-14 items-center gap-3 border-b border-[var(--border)] bg-white px-4 sm:px-6">
          {isMobile && (
            <button
              type="button"
              aria-label="打开菜单"
              onClick={() => setDrawerOpen(true)}
              className="rounded-md p-2 text-[var(--ink-2)] hover:bg-[var(--muted)] touch-target"
            >
              <Menu className="h-5 w-5" aria-hidden />
            </button>
          )}
          <Breadcrumbs pathname={pathname} />
          <div className="ml-auto">
            <Link
              href="/reports/new"
              className="inline-flex h-9 items-center gap-1.5 rounded-md bg-[var(--brand)] px-3.5 text-sm font-medium text-white hover:bg-[var(--brand-hover)]"
            >
              <Plus className="h-3.5 w-3.5" aria-hidden />
              新建报告
            </Link>
          </div>
        </header>

        <main
          className={cn(
            "flex-1 min-h-0",
            isReportDetail
              ? "flex flex-col overflow-hidden"
              : "px-4 py-6 sm:px-6 sm:py-7",
          )}
        >
          {isReportDetail ? (
            children
          ) : (
            <div className="mx-auto max-w-6xl">{children}</div>
          )}
        </main>
      </div>
    </div>
  );
}
