import { prisma } from "@/server/db";
import { readLiveEventsSince } from "@/server/report-workspace/stream-store";
import { isRunningStatus } from "@/server/report-workspace/timeline";
import { readArtifact } from "@/server/storage";

const HEARTBEAT_INTERVAL_MS = 15_000;
const MAX_BACKLOG = 200;

const TERMINAL_STATUSES = new Set([
  "completed",
  "review_required",
  "failed",
  "content_failed",
  "template_failed",
]);

export async function GET(
  request: Request,
  { params }: { params: Promise<{ jobId: string }> },
) {
  const { jobId } = await params;
  // Ensure job exists
  const job = await prisma.reportJob.findFirst({
    where: { id: jobId, deletedAt: null },
    select: {
      id: true,
      status: true,
      draftMarkdownUrl: true,
      draftContentUrl: true,
      draftFormat: true,
    },
  });
  if (!job) {
    return new Response("not found", { status: 404 });
  }

  const enabled =
    (process.env.REPORT_WORKBENCH_STREAMING_ENABLED ?? "true").toLowerCase() !==
    "false";
  if (!enabled) {
    return new Response("streaming disabled", { status: 503 });
  }

  const lastEventId = request.headers.get("last-event-id");

  const encoder = new TextEncoder();
  const stream = new ReadableStream<Uint8Array>({
    async start(controller) {
      const writeEvent = (id: string, data: string) => {
        controller.enqueue(
          encoder.encode(`id: ${id}\ndata: ${data}\n\n`),
        );
      };
      const writeComment = (msg: string) => {
        controller.enqueue(encoder.encode(`: ${msg}\n\n`));
      };

      // Send initial snapshot from artifact + status.
      // 按 draftFormat 恢复正确草稿来源：json 草稿优先读取 draftContentUrl，
      // markdown 草稿读取 draftContentUrl 或 legacy draftMarkdownUrl。
      const draftFormat = job.draftFormat === "json" ? "json" : "markdown";
      const draftUrl = job.draftContentUrl ?? job.draftMarkdownUrl;
      let draft = "";
      if (draftUrl) {
        try {
          const buf = await readArtifact(draftUrl);
          draft = buf.toString("utf-8");
        } catch {
          draft = "";
        }
      }
      const snapshot = {
        type: "snapshot",
        status: job.status,
        draft,
        format: draftFormat,
        offset: draft.length,
      };
      writeEvent(lastEventId ?? "snapshot-0", JSON.stringify(snapshot));

      let cursor = lastEventId ?? null;
      let closed = false;
      const onAbort = () => {
        closed = true;
        try {
          controller.close();
        } catch {
          // ignore
        }
      };
      request.signal.addEventListener("abort", onAbort, { once: true });

      // 心跳
      const hb = setInterval(() => {
        if (closed) return;
        try {
          writeComment("hb");
        } catch {
          // 已关闭
        }
      }, HEARTBEAT_INTERVAL_MS);

      // 长轮询读取 Redis Stream
      while (!closed) {
        let events;
        try {
          events = await readLiveEventsSince(jobId, cursor, {
            block: 5_000,
            count: MAX_BACKLOG,
          });
        } catch {
          break;
        }
        if (closed) break;
        if (events.length === 0) {
          // 检查 job 状态：若已经进入终态则停止
          const cur = await prisma.reportJob.findUnique({
            where: { id: jobId },
            select: { status: true },
          });
          if (cur && TERMINAL_STATUSES.has(cur.status)) {
            writeEvent(
              `terminal-${Date.now()}`,
              JSON.stringify({ type: "job.terminal", status: cur.status }),
            );
            break;
          }
          continue;
        }
        for (const ev of events) {
          cursor = ev.id;
          writeEvent(ev.id, ev.payload);
          if (ev.type === "job.terminal") {
            closed = true;
            break;
          }
        }
        if (!isRunningStatus(job.status)) break;
      }
      clearInterval(hb);
      try {
        controller.close();
      } catch {
        // ignore
      }
    },
  });

  return new Response(stream, {
    status: 200,
    headers: {
      "Content-Type": "text/event-stream",
      "Cache-Control": "no-cache, no-transform",
      Connection: "keep-alive",
      "X-Accel-Buffering": "no",
    },
  });
}
