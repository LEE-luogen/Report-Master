import { Queue } from "bullmq";

import { optionalEnv, requireEnv } from "@/server/env";

export const REPORT_JOB_QUEUE_NAME = "report-jobs";

let sharedQueue: Queue | null = null;

function toQueueConnection(redisUrl: string) {
  const parsed = new URL(redisUrl);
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

export function getReportJobQueue(): Queue {
  if (!sharedQueue) {
    sharedQueue = new Queue(REPORT_JOB_QUEUE_NAME, {
      connection: toQueueConnection(requireEnv("REDIS_URL")),
      defaultJobOptions: {
        removeOnComplete: 200,
        removeOnFail: 200,
      },
    });
  }
  return sharedQueue;
}

export function isQueueConfigured(): boolean {
  return Boolean(optionalEnv("REDIS_URL"));
}
