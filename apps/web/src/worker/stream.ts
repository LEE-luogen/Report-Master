import { Buffer } from "buffer";

import Redis from "ioredis";

import { saveArtifact } from "@/server/storage";
import { liveStreamKey } from "@/server/report-workspace/stream-store";

/**
 * Worker 侧流式消费 + Redis Stream + 草稿快照工具。
 *
 * 为了在 Worker 中同时把 NDJSON delta 转发给 Redis Stream，
 * 并定期把累计 markdown 落盘做断点恢复，这里提供两个公开类：
 *
 *  - `LiveStreamEmitter`：封装 XADD（含 MAXLEN ~）；
 *  - `DraftSnapshotter`：在内存里累计 markdown，并按时间 / 大小触发快照。
 *
 * 接口与 web 服务端 stream-store.ts 写入的事件保持一致。
 */

const MAX_LEN = 20_000;
const TTL_SECONDS = 24 * 60 * 60;

function parseRedisConnection(url: string) {
  const parsed = new URL(url);
  return {
    host: parsed.hostname,
    port: parsed.port ? Number(parsed.port) : 6379,
    username: parsed.username || undefined,
    password: parsed.password || undefined,
    db:
      parsed.pathname && parsed.pathname !== "/"
        ? Number(parsed.pathname.slice(1))
        : undefined,
    maxRetriesPerRequest: null,
  } as const;
}

export class LiveStreamEmitter {
  private redis: Redis | null = null;
  private readonly key: string;
  constructor(
    private readonly jobId: string,
    redisUrl: string,
  ) {
    this.key = liveStreamKey(jobId);
    this.redis = new Redis(parseRedisConnection(redisUrl));
  }

  async emit(type: string, payload: Record<string, unknown>): Promise<void> {
    if (!this.redis) return;
    const json = JSON.stringify({ type, ...payload });
    try {
      await this.redis.xadd(
        this.key,
        "MAXLEN",
        "~",
        String(MAX_LEN),
        "*",
        "type",
        type,
        "payload",
        json,
      );
      await this.redis.expire(this.key, TTL_SECONDS);
    } catch {
      // 流式只用于可观察性，写入失败不应中断主流程
    }
  }

  async close(): Promise<void> {
    if (this.redis) {
      try {
        await this.redis.quit();
      } catch {
        // ignore
      }
      this.redis = null;
    }
  }
}

interface DraftSnapshotterOptions {
  jobId: string;
  /** 最小刷新间隔（毫秒）。 */
  flushIntervalMs: number;
  /** 距上次快照新增字节超过此值立即刷新。 */
  flushThresholdBytes: number;
  /** 真正写入磁盘的回调（返回保存后的 url）。 */
  persist: (jobId: string, content: string) => Promise<string>;
}

export class DraftSnapshotter {
  private buffer = "";
  private lastFlushAt = Date.now();
  private lastFlushedLength = 0;
  private lastUrl: string | null = null;

  constructor(private readonly opts: DraftSnapshotterOptions) {}

  /** 当前累计内容长度（字符数）。 */
  get length(): number {
    return this.buffer.length;
  }

  /** 当前累计草稿。 */
  get content(): string {
    return this.buffer;
  }

  /** 已落盘的 artifact URL；尚未保存时为 null。 */
  get url(): string | null {
    return this.lastUrl;
  }

  async append(text: string): Promise<void> {
    this.buffer += text;
    const now = Date.now();
    const sinceFlush = now - this.lastFlushAt;
    const newBytes = Buffer.byteLength(this.buffer.slice(this.lastFlushedLength));
    if (
      sinceFlush >= this.opts.flushIntervalMs ||
      newBytes >= this.opts.flushThresholdBytes
    ) {
      await this.flush();
    }
  }

  /** 强制写入快照（成功或失败状态都会调用一次）。 */
  async flush(): Promise<void> {
    if (this.buffer.length === 0) return;
    try {
      const url = await this.opts.persist(this.opts.jobId, this.buffer);
      this.lastUrl = url;
      this.lastFlushAt = Date.now();
      this.lastFlushedLength = this.buffer.length;
    } catch {
      // 快照写入失败不阻塞主流程，下一轮重试
    }
  }

  /** 用上游 finalize 后的最终内容覆盖草稿（也会触发持久化）。 */
  async replaceFinal(content: string): Promise<void> {
    this.buffer = content;
    this.lastFlushAt = 0;
    this.lastFlushedLength = 0;
    await this.flush();
  }
}

/**
 * 调用 content-service 的流式 markdown 接口（Markdown profiles 专用）。
 *
 * 返回一个 async iterator，按到达顺序产出：
 *   - { type: "delta", text, offset }
 *   - { type: "completed", content, length }
 *
 * 上游报错或 HTTP 错误会抛出 ContentStreamError。
 */
export class ContentStreamError extends Error {
  constructor(
    public readonly code: string,
    message: string,
  ) {
    super(message);
    this.name = "ContentStreamError";
  }
}

export interface ContentStreamDelta {
  type: "delta";
  text: string;
  offset: number;
  /** Format discriminator supplied by the generic draft endpoint. */
  format?: "markdown" | "json" | string;
}
export interface ContentStreamDiagnostic {
  type: "diagnostic";
  text?: string;
  offset?: number;
  format?: "markdown" | "json" | string;
  payload?: Record<string, unknown>;
}
export interface ContentStreamCompleted {
  type: "completed";
  content: string;
  length: number;
  /** Phase 7-8: format discriminator from the streaming event. */
  format?: "markdown" | "json" | string;
}
export type ContentStreamEvent =
  | ContentStreamDelta
  | ContentStreamDiagnostic
  | ContentStreamCompleted;

export async function* streamReportContentMarkdown(
  contentServiceUrl: string,
  payload: {
    questionnaire: unknown;
    product: string;
    region: string;
    survey_period: string;
    sample_size?: number;
    service_unit?: string;
    theme?: string;
    key_issue_question_refs?: string[];
    profile_id?: string | null;
  },
  options: { internalToken?: string } = {},
): AsyncGenerator<ContentStreamEvent, void, unknown> {
  const res = await fetch(`${contentServiceUrl}/generate-markdown-stream`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${options.internalToken || ""}`,
    },
    body: JSON.stringify(payload),
  });
  if (!res.ok || !res.body) {
    let body: unknown = null;
    try {
      body = await res.json();
    } catch {
      // ignore
    }
    const err =
      body && typeof body === "object" && "error" in body
        ? ((body as { error?: { code?: string; message?: string } }).error ?? {})
        : {};
    throw new ContentStreamError(
      err.code || "MARKDOWN_GENERATION_FAILED",
      err.message || `内容服务流式接口返回 ${res.status}`,
    );
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let bufferedLine = "";
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    bufferedLine += decoder.decode(value, { stream: true });
    let newlineIdx;
    while ((newlineIdx = bufferedLine.indexOf("\n")) >= 0) {
      const line = bufferedLine.slice(0, newlineIdx).trim();
      bufferedLine = bufferedLine.slice(newlineIdx + 1);
      if (!line) continue;
      let parsed: Record<string, unknown>;
      try {
        parsed = JSON.parse(line) as Record<string, unknown>;
      } catch {
        continue;
      }
      const type = parsed.type;
      if (type === "content.delta") {
        const text = typeof parsed.text === "string" ? parsed.text : "";
        const offset = typeof parsed.offset === "number" ? parsed.offset : 0;
        yield { type: "delta", text, offset };
      } else if (type === "content.completed") {
        const content =
          typeof parsed.content === "string" ? parsed.content : "";
        const length =
          typeof parsed.length === "number" ? parsed.length : content.length;
        yield { type: "completed", content, length };
      } else if (type === "error") {
        throw new ContentStreamError(
          typeof parsed.code === "string"
            ? parsed.code
            : "MARKDOWN_GENERATION_FAILED",
          typeof parsed.message === "string"
            ? parsed.message
            : "上游流式接口报错",
        );
      }
    }
  }
}

/**
 * 默认的草稿快照保存器：把 markdown 写入 artifact 目录。
 */
export async function saveDraftMarkdown(
  jobId: string,
  content: string,
): Promise<string> {
  const artifact = await saveArtifact(
    jobId,
    "content",
    "report_content.draft.md",
    Buffer.from(content, "utf-8"),
  );
  return artifact.url;
}

/**
 * Phase 7-8: format-aware draft snapshot writer.
 *
 * JSON content is persisted only when ``validated`` is true. Unvalidated
 * JSON snapshots are diagnostic artifacts and never become draftContentUrl.
 */
export async function saveDraftContent(
  jobId: string,
  content: string,
  format: "markdown" | "json" | string,
  validated = true,
): Promise<string> {
  const isJson = format === "json";
  const phase = isJson && !validated ? "diagnostics" : "content";
  const ext = isJson ? "json" : "md";
  const filename =
    isJson && !validated
      ? "report_content.unvalidated.json.txt"
      : `report_content.draft.${ext}`;
  const artifact = await saveArtifact(
    jobId,
    phase,
    filename,
    Buffer.from(content, "utf-8"),
  );
  return artifact.url;
}

/**
 * Phase 7-8: generic draft streamer.
 *
 * Calls ``/generate-draft-stream`` instead of the old
 * ``/generate-markdown-stream``. Returns a ``ContentStreamEvent`` whose
 * ``completed`` branch carries the ``format`` discriminator from the
 * server so the caller can persist ``.md`` or ``.json`` without
 * hard-coding any profile ID.
 */
export async function* streamDraft(
  contentServiceUrl: string,
  payload: {
    questionnaire: unknown;
    profile_id: string;
    profile_version?: string | null;
    product?: string;
    region?: string;
    survey_period?: string;
    sample_size?: number;
    service_unit?: string;
    theme?: string;
    key_issue_question_refs?: string[];
  },
  options: { internalToken?: string } = {},
): AsyncGenerator<ContentStreamEvent, void, unknown> {
  const res = await fetch(`${contentServiceUrl}/generate-draft-stream`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${options.internalToken || ""}`,
    },
    body: JSON.stringify(payload),
  });
  if (!res.ok || !res.body) {
    let body: unknown = null;
    try {
      body = await res.json();
    } catch {
      // ignore
    }
    const err =
      body && typeof body === "object" && "error" in body
        ? ((body as { error?: { code?: string; message?: string } }).error ?? {})
        : {};
    throw new ContentStreamError(
      err.code || "DRAFT_GENERATION_FAILED",
      err.message || `内容服务流式接口返回 ${res.status}`,
    );
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let bufferedLine = "";
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    bufferedLine += decoder.decode(value, { stream: true });
    let newlineIdx;
    while ((newlineIdx = bufferedLine.indexOf("\n")) >= 0) {
      const line = bufferedLine.slice(0, newlineIdx).trim();
      bufferedLine = bufferedLine.slice(newlineIdx + 1);
      if (!line) continue;
      let parsed: Record<string, unknown>;
      try {
        parsed = JSON.parse(line) as Record<string, unknown>;
      } catch {
        continue;
      }
      const type = parsed.type;
      const format = typeof parsed.format === "string" ? parsed.format : "markdown";
      if (type === "content.delta") {
        const text = typeof parsed.text === "string" ? parsed.text : "";
        const offset = typeof parsed.offset === "number" ? parsed.offset : 0;
        yield { type: "delta", text, offset, format };
      } else if (type === "content.unvalidated_delta") {
        const text = typeof parsed.text === "string" ? parsed.text : "";
        const offset = typeof parsed.offset === "number" ? parsed.offset : 0;
        yield { type: "diagnostic", text, offset, format };
      } else if (type === "content.diagnostic") {
        const payload =
          parsed.payload && typeof parsed.payload === "object"
            ? (parsed.payload as Record<string, unknown>)
            : undefined;
        yield { type: "diagnostic", format, payload };
      } else if (type === "content.completed") {
        // JSON completed: content is the parsed JSON object.
        // Markdown completed: content is a string.
        const rawContent = parsed.content;
        const content =
          typeof rawContent === "string"
            ? rawContent
            : typeof rawContent === "object" && rawContent !== null
              ? JSON.stringify(rawContent, null, 2)
              : "";
        const length =
          typeof parsed.length === "number" ? parsed.length : content.length;
        yield { type: "completed", content, length, format };
      } else if (type === "error") {
        throw new ContentStreamError(
          typeof parsed.code === "string"
            ? parsed.code
            : "DRAFT_GENERATION_FAILED",
          typeof parsed.message === "string"
            ? parsed.message
            : "上游流式接口报错",
        );
      }
    }
  }
}
