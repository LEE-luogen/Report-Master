"use client";

/**
 * 工作台流客户端：在 SSE 可用时按事件更新；否则回退到 3 秒轮询。
 *
 * 流式事件契约：
 *   - "snapshot":      { status, draft, offset }
 *   - "content.delta": { offset, text }
 *   - "step.updated":  { stepId, status, message, at }
 *   - "job.terminal":  { status }
 *
 * 客户端只关心：
 *   - 渐进式更新 draft（按 offset 去重）
 *   - 在终态时触发整页重取（拉到结构化最终预览）
 *   - SSE 失败时切到轮询
 */
import type { ReportWorkspace } from "@/server/report-workspace/types";

export interface StreamClientCallbacks {
  /** 收到任何阶段更新时触发。 */
  onWorkspaceUpdate: (workspace: ReportWorkspace) => void;
  /**
   * 增量内容到达时触发；text 是从 offset 开始的内容片段。
   * format 指示草稿类型：markdown 草稿可在客户端按 markdown 渐进渲染；
   * json 草稿不在客户端拼接渲染，改由 onWorkspaceUpdate（refetch）刷新。
   */
  onDraftDelta: (offset: number, text: string, format: "markdown" | "json") => void;
  /** 终态时触发，组件应当重取最终工作台。 */
  onTerminal: () => void;
}

interface StreamEventSnapshot {
  type: "snapshot";
  status: string;
  draft: string;
  format?: "markdown" | "json";
  offset: number;
}
interface StreamEventDelta {
  type: "content.delta";
  offset: number;
  text: string;
  format?: "markdown" | "json";
}
interface StreamEventStep {
  type: "step.updated";
  stepId: string;
  status: string;
  message: string;
  at: string;
}
interface StreamEventTerminal {
  type: "job.terminal";
  status: string;
}
type StreamEvent =
  | StreamEventSnapshot
  | StreamEventDelta
  | StreamEventStep
  | StreamEventTerminal;

export interface StreamClientHandle {
  close(): void;
}

export function startStreamClient(
  jobId: string,
  callbacks: StreamClientCallbacks,
  options: { streamingEnabled: boolean },
): StreamClientHandle {
  let closed = false;
  let pollTimer: ReturnType<typeof setTimeout> | null = null;
  let eventSource: EventSource | null = null;
  let receivedOffset = 0;
  let pollErrorBackoff = 3000;

  async function refetchWorkspace() {
    try {
      const res = await fetch(`/api/report-jobs/${jobId}/workspace`, {
        cache: "no-store",
      });
      if (!res.ok) return null;
      const body = (await res.json()) as { data?: ReportWorkspace };
      return body.data ?? null;
    } catch {
      return null;
    }
  }

  async function tick() {
    if (closed) return;
    const ws = await refetchWorkspace();
    if (closed) return;
    if (ws) {
      callbacks.onWorkspaceUpdate(ws);
      if (!ws.isRunning) {
        callbacks.onTerminal();
        return;
      }
      pollErrorBackoff = 3000;
    } else {
      pollErrorBackoff = Math.min(pollErrorBackoff * 2, 30_000);
    }
    pollTimer = setTimeout(tick, pollErrorBackoff);
  }

  function startPolling() {
    if (pollTimer) clearTimeout(pollTimer);
    pollTimer = setTimeout(tick, 3000);
  }

  function handleEvent(raw: string) {
    let parsed: StreamEvent;
    try {
      parsed = JSON.parse(raw) as StreamEvent;
    } catch {
      return;
    }
    if (parsed.type === "snapshot") {
      receivedOffset = parsed.offset;
      const fmt = parsed.format === "json" ? "json" : "markdown";
      // markdown 草稿：客户端直接用快照渲染；
      // json 草稿：不在客户端拼接，交给随后的 refetch 由服务端重建预览。
      if (fmt === "markdown") {
        callbacks.onDraftDelta(0, parsed.draft, "markdown");
      }
      // SSR 时拿到的 workspace 是 Worker 启动前的快照。SSE 第一帧 snapshot
      // 到达说明后端流通道已经就绪，立即重取一次 workspace，把 SSR 与
      // Worker 启动之间的 step.updated 缺口补上（避免「等待执行 → 解析」
      // 中间态丢失）。
      void refetchWorkspace().then((ws) => {
        if (ws && !closed) callbacks.onWorkspaceUpdate(ws);
      });
    } else if (parsed.type === "content.delta") {
      const fmt = parsed.format === "json" ? "json" : "markdown";
      if (fmt === "json") {
        // JSON 草稿增量不可直接拼接成可读文本；由服务端从持久化的
        // JSON artifact 重建预览，这里触发一次轻量 refetch。
        void refetchWorkspace().then((ws) => {
          if (ws && !closed) callbacks.onWorkspaceUpdate(ws);
        });
        return;
      }
      if (parsed.offset < receivedOffset) {
        // 已收到过，跳过；不抛错
        return;
      }
      callbacks.onDraftDelta(parsed.offset, parsed.text, "markdown");
      receivedOffset = parsed.offset + parsed.text.length;
    } else if (parsed.type === "step.updated") {
      // 让组件按需重取（轻量）
      void refetchWorkspace().then((ws) => {
        if (ws && !closed) callbacks.onWorkspaceUpdate(ws);
      });
    } else if (parsed.type === "job.terminal") {
      callbacks.onTerminal();
    }
  }

  if (options.streamingEnabled && typeof EventSource !== "undefined") {
    try {
      eventSource = new EventSource(`/api/report-jobs/${jobId}/stream`);
      eventSource.onmessage = (ev) => {
        if (typeof ev.data === "string" && ev.data.length > 0) {
          handleEvent(ev.data);
        }
      };
      eventSource.onerror = () => {
        // SSE 失败：关闭并降级到轮询
        if (eventSource) {
          eventSource.close();
          eventSource = null;
        }
        if (!closed) startPolling();
      };
    } catch {
      eventSource = null;
      startPolling();
    }
  } else {
    startPolling();
  }

  return {
    close() {
      closed = true;
      if (pollTimer) clearTimeout(pollTimer);
      if (eventSource) eventSource.close();
    },
  };
}
