/**
 * 报告生成实时事件存储（Redis Stream 实现）。
 *
 * - Key 模式：report-job:{jobId}:live
 * - 保留窗口：24 小时，最大约 20,000 条事件（XADD MAXLEN ~）
 * - 事件按 offset 单调递增，支持客户端断线续传
 *
 * 这里只封装最少的 Redis 操作：append、读取、消费分发。
 * SSE 路由会调用 readFrom / subscribe。
 */
import Redis from "ioredis";

import { requireEnv } from "@/server/env";

export interface LiveStreamEvent {
  /** Redis Stream ID，例如 "1735420000000-0"。 */
  id: string;
  /** NDJSON event 类型。 */
  type: string;
  /** event 的原始 JSON payload 字符串。 */
  payload: string;
}

const KEY_PREFIX = "report-job:";
const KEY_SUFFIX = ":live";
const MAX_LEN = 20_000;
const TTL_SECONDS = 24 * 60 * 60;

let redisClient: Redis | null = null;
function getRedis(): Redis {
  if (redisClient) return redisClient;
  const url = requireEnv("REDIS_URL");
  redisClient = new Redis(url, {
    maxRetriesPerRequest: null,
  });
  return redisClient;
}

export function liveStreamKey(jobId: string): string {
  return `${KEY_PREFIX}${jobId}${KEY_SUFFIX}`;
}

export async function appendLiveEvent(
  jobId: string,
  type: string,
  payloadJson: string,
): Promise<string> {
  const r = getRedis();
  const key = liveStreamKey(jobId);
  // 使用近似 MAXLEN 限制内存
  const id = await r.xadd(
    key,
    "MAXLEN",
    "~",
    String(MAX_LEN),
    "*",
    "type",
    type,
    "payload",
    payloadJson,
  );
  await r.expire(key, TTL_SECONDS);
  return (id as string) ?? "0-0";
}

export async function readLiveEventsSince(
  jobId: string,
  lastId: string | null,
  options: { block?: number; count?: number } = {},
): Promise<LiveStreamEvent[]> {
  const r = getRedis();
  const key = liveStreamKey(jobId);
  const from = lastId && lastId.length > 0 ? lastId : "0";
  const args: (string | number)[] = ["COUNT", options.count ?? 100];
  if (options.block && options.block > 0) {
    args.push("BLOCK", options.block);
  }
  // XREAD COUNT N [BLOCK ms] STREAMS key id
  const res = (await (
    r as unknown as {
      xread: (
        ...args: unknown[]
      ) => Promise<Array<[string, Array<[string, string[]]>]> | null>;
    }
  ).xread(...args, "STREAMS", key, from)) ?? null;
  if (!res || res.length === 0) return [];
  const [, items] = res[0];
  const out: LiveStreamEvent[] = [];
  for (const [id, fields] of items) {
    let type = "";
    let payload = "";
    for (let i = 0; i < fields.length; i += 2) {
      if (fields[i] === "type") type = fields[i + 1] ?? "";
      else if (fields[i] === "payload") payload = fields[i + 1] ?? "";
    }
    out.push({ id, type, payload });
  }
  return out;
}

/**
 * 关闭全局 Redis 客户端（供测试 / 关停使用）。
 */
export async function disposeStreamStore(): Promise<void> {
  if (redisClient) {
    await redisClient.quit().catch(() => {});
    redisClient = null;
  }
}
