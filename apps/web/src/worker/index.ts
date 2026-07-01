import "dotenv/config";
import { Worker, Job } from "bullmq";
import { PrismaClient, ReportJobStatus, ReportJobEventLevel } from "@prisma/client";
import { readFile, mkdir, writeFile } from "fs/promises";
import { join } from "path";

import {
  ContentStreamError,
  DraftSnapshotter,
  LiveStreamEmitter,
  saveDraftContent,
  streamDraft,
} from "./stream";

// ── Env ──────────────────────────────────────────────────────────────────────

function requireEnv(key: string): string {
  const value = process.env[key];
  if (!value) throw new Error(`Missing env: ${key}`);
  return value;
}

const REDIS_URL = requireEnv("REDIS_URL");
requireEnv("DATABASE_URL");
const CONTENT_SERVICE_URL = requireEnv("CONTENT_SERVICE_URL");
const TEMPLATE_SERVICE_URL = requireEnv("TEMPLATE_SERVICE_URL");
const STORAGE_ROOT = requireEnv("STORAGE_ROOT");

// ── Redis connection ─────────────────────────────────────────────────────────

function parseRedisConnection(url: string) {
  const parsed = new URL(url);
  return {
    host: parsed.hostname,
    port: parsed.port ? Number(parsed.port) : 6379,
    username: parsed.username || undefined,
    password: parsed.password || undefined,
    db: parsed.pathname && parsed.pathname !== "/" ? Number(parsed.pathname.slice(1)) : undefined,
    maxRetriesPerRequest: null,
  } as const;
}

// ── Prisma ───────────────────────────────────────────────────────────────────

const prisma = new PrismaClient({ log: ["error"] });

// ── Helpers ──────────────────────────────────────────────────────────────────

async function updateJobStatus(
  jobId: string,
  status: ReportJobStatus,
  extra?: {
    startedAt?: Date;
    completedAt?: Date;
    failedAt?: Date;
    errorCode?: string | null;
    errorMessage?: string | null;
    contentJsonUrl?: string | null;
    outputDocxUrl?: string | null;
    diagnosticsUrl?: string | null;
    timings?: Record<string, number> | null;
  },
) {
  return prisma.reportJob.update({
    where: { id: jobId },
    data: {
      status,
      ...extra,
      timings: extra?.timings ?? undefined,
    },
  });
}

async function addEvent(
  jobId: string,
  phase: string,
  level: ReportJobEventLevel,
  message: string,
  payload?: Record<string, unknown>,
) {
  return prisma.reportJobEvent.create({
    data: {
      reportJobId: jobId,
      phase,
      level,
      message,
      payload: payload ? JSON.parse(JSON.stringify(payload)) : undefined,
    },
  });
}

async function saveArtifact(
  jobId: string,
  kind: string,
  filename: string,
  buffer: Buffer,
) {
  const dir = join(STORAGE_ROOT, "jobs", jobId, kind);
  await mkdir(dir, { recursive: true });
  const path = join(dir, filename);
  await writeFile(path, buffer);
  return {
    url: `file://${path}`,
    mime: guessMime(filename),
    size: buffer.length,
  };
}

function guessMime(filename: string): string {
  if (filename.endsWith(".docx")) return "application/vnd.openxmlformats-officedocument.wordprocessingml.document";
  if (filename.endsWith(".json")) return "application/json";
  return "application/octet-stream";
}

async function readArtifact(pathOrUrl: string): Promise<Buffer> {
  const path = pathOrUrl.startsWith("file://") ? pathOrUrl.slice("file://".length) : pathOrUrl;
  return readFile(path);
}

// ── Content Service Client ───────────────────────────────────────────────────

interface ContentGenerateResult {
  // /generate 返回的 data 本身就是 structured_content 顶层
  // 包含 contract_version / meta / sections 等字段
  contract_version: string;
  quality?: { status: string; checks?: unknown[]; errors?: unknown[]; warnings?: unknown[] };
  timings?: Record<string, number>;
  [key: string]: unknown;
}

interface DraftGenerateResult {
  format: "markdown" | "json" | string;
  content: unknown;
  profile_id?: string;
  profile_version?: string;
  timings?: Record<string, number>;
}

/**
 * 非流式通用草稿生成：调用 /generate-draft。
 * 服务端按 profile 决定 format（markdown | json），Worker 不感知具体业务。
 */
async function callContentServiceGenerateDraft(payload: {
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
}): Promise<DraftGenerateResult> {
  const res = await fetch(`${CONTENT_SERVICE_URL}/generate-draft`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${process.env.INTERNAL_TOKEN || ""}`,
    },
    body: JSON.stringify(payload),
  });
  const data = (await res.json()) as {
    data?: DraftGenerateResult;
    error?: { code: string; message: string; details?: unknown[] };
  };
  if (!res.ok || !data.data) {
    const err = data.error;
    throw new ContentServiceError(
      err?.code || "DRAFT_GENERATION_FAILED",
      err?.message || "草稿生成失败",
      err?.details,
    );
  }
  return data.data;
}

/**
 * Wire-level shape of an error item emitted by content-service preflight.
 * Mirrors apps/content-service/scripts/error_codes.py::ErrorItem.to_dict().
 *
 * Stable contract — codes match the Python ErrorCode constants exactly.
 * Routing logic in the worker / UI should branch on `code`, not on the
 * human-readable message. Keep this shape in sync with the Python side; CI
 * (see B8) will diff-check the contract block in SKILL.md.
 */
interface PreflightErrorItem {
  code: string;
  message: string;
  section_number?: string;
  question_ref?: string;
  subtitle?: string;
  paragraph_id?: string;
  actual?: number;
  minimum?: number;
  maximum?: number;
  target_band?: [number, number];
  deficit?: number; // positive int, chars short of `minimum`
  excess?: number; // positive int, chars over `maximum`
  extra?: Record<string, unknown>;
}

/**
 * content-service /generate failure body shape.
 *
 * On preflight failure the service returns BOTH the legacy `error.details`
 * (list[string], one entry per failed check) AND the full preflight result
 * at top-level `data`. We keep both because:
 *   - `error.details` is the back-compat surface for older clients
 *   - `data.errors_structured` is the routing surface for Repair Policy
 *
 * The worker must preserve `errors_structured` and `checks` so downstream
 * consumers can route by stable code instead of regex-parsing the message.
 */
interface ContentServiceFailureBody {
  error?: { code: string; message: string; details?: unknown[] };
  data?: {
    status?: "passed" | "failed";
    errors?: string[];
    errors_structured?: PreflightErrorItem[];
    warnings?: unknown[];
    checks?: Array<{ name: string; status: string; message?: string }>;
  };
}

/**
 * Top-level repair audit block — emitted by content-service when P0+
 * repair is attempted, regardless of success/failure. Preserve verbatim
 * into the report event log; downstream UI/cron can render the audit
 * trail (which operators ran on which paragraphs, what was deferred).
 *
 * IMPORTANT: this lives at the top of the response body next to `data`
 * and `request_id`. It does NOT belong inside `data` — `data` must stay
 * a clean structured_content.v1 artifact.
 */
interface RepairAudit {
  applied: boolean;
  stages: string[]; // e.g. ["P0"]
  fixes_applied: Array<{
    section_number: string;
    question_ref: string;
    subtitle: string;
    operators: string[];
    before_sha256: string;
    after_sha256: string;
  }>;
  deferred: Array<{
    code: string;
    section_number?: string | null;
    question_ref?: string | null;
    subtitle?: string | null;
    reason: string;
  }>;
}

async function callContentServiceGenerate(payload: {
  questionnaire: unknown;
  report_content_md?: string;
  draft?: { format: string; content: unknown };
  profile_id?: string | null;
  profile_version?: string | null;
  product?: string;
  region?: string;
  survey_period?: string;
  sample_size?: number;
  valid_count?: number;
  service_unit?: string;
  theme?: string;
}): Promise<{ content: ContentGenerateResult; repair?: RepairAudit; quality?: { status: string; warnings?: unknown[] } }> {
  const res = await fetch(`${CONTENT_SERVICE_URL}/generate`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${process.env.INTERNAL_TOKEN || ""}`,
    },
    body: JSON.stringify(payload),
  });
  // Success body has `data: ContentGenerateResult`; failure body has
  // `data: preflight result`. They share the wrapper but not the inner shape.
  const body = (await res.json()) as
    | { data?: ContentGenerateResult; repair?: RepairAudit; quality?: { status: string; warnings?: unknown[] } }
    | (ContentServiceFailureBody & { repair?: RepairAudit });
  if (!res.ok || !("data" in body) || !body.data || !("contract_version" in body.data)) {
    const fail = body as ContentServiceFailureBody & { repair?: RepairAudit };
    const err = fail.error;
    throw new ContentServiceError(
      err?.code || "CONTENT_GENERATION_FAILED",
      err?.message || "内容服务调用失败",
      err?.details,
      fail.data?.errors_structured,
      fail.data?.checks,
      fail.repair,
    );
  }
  const success = body as { data: ContentGenerateResult; repair?: RepairAudit; quality?: { status: string; warnings?: unknown[] } };
  return { content: success.data, repair: success.repair, quality: success.quality };
}

class ContentServiceError extends Error {
  constructor(
    public readonly code: string,
    message: string,
    public readonly details?: unknown[],
    /**
     * Stable structured error list — preserve this for Repair Policy and
     * UI routing. NEVER drop it on the floor; legacy `details` is for
     * humans, `errorsStructured` is for code.
     */
    public readonly errorsStructured?: PreflightErrorItem[],
    /**
     * Full preflight checks list (passed + failed). Optional, kept for
     * diagnostics surfaces that want to render the whole grid.
     */
    public readonly checks?: Array<{ name: string; status: string; message?: string }>,
    /**
     * Repair audit (B3+). When present, P0+ repair was attempted but the
     * report still failed preflight after repair. The deferred list tells
     * us which errors need P1/P2/P3 attention.
     */
    public readonly repair?: RepairAudit,
  ) {
    super(message);
    this.name = "ContentServiceError";
  }
}

// ── Template Service Client ──────────────────────────────────────────────────

interface TemplateRenderResult {
  filename?: string;
  docx_base64: string;
  timings?: Record<string, number>;
}

async function callTemplateServiceRender(payload: unknown): Promise<TemplateRenderResult> {
  const res = await fetch(`${TEMPLATE_SERVICE_URL}/render`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${process.env.INTERNAL_TOKEN || ""}`,
    },
    body: JSON.stringify(payload),
  });
  const data = (await res.json()) as {
    data?: TemplateRenderResult;
    error?: { code: string; message: string; details?: unknown[] };
  };
  if (!res.ok || !data.data) {
    const err = data.error;
    throw new TemplateServiceError(
      err?.code || "TEMPLATE_RENDER_FAILED",
      err?.message || "模板渲染服务调用失败",
      err?.details,
    );
  }
  return data.data;
}

class TemplateServiceError extends Error {
  constructor(
    public readonly code: string,
    message: string,
    public readonly details?: unknown[],
  ) {
    super(message);
    this.name = "TemplateServiceError";
  }
}

// ── Pipeline ─────────────────────────────────────────────────────────────────

async function executePipeline(job: Job<{ reportJobId: string }>) {
  const { reportJobId } = job.data;
  const timings: Record<string, number> = {};
  const pipelineStart = Date.now();

  // Load job with all relations
  const reportJob = await prisma.reportJob.findUnique({
    where: { id: reportJobId },
    include: {
      theme: true,
      product: true,
      templateVersion: { include: { template: true } },
      dataSource: true,
    },
  });
  if (!reportJob) {
    throw new Error(`Report job not found: ${reportJobId}`);
  }

  // Pull routing fields explicitly to satisfy TypeScript after schema changes.
  // These fields exist on ReportJob (added in migration 20260630090000);
  // the cast is needed when the TS language server cache lags behind prisma generate.
  const profileId = (reportJob as Record<string, unknown>).profileId as string | null;
  const profileVersion = (reportJob as Record<string, unknown>).profileVersion as string | null;
  const rendererId = (reportJob as Record<string, unknown>).rendererId as string | null;

  // SSE 实时事件通道：必须在 parsing 开始前创建，使「等待执行」到
  // 「读取并解析问卷」之间的状态翻转能立即推到前端工作台。
  // 该 emitter 由整个 pipeline 共享，并在外层 finally 统一关闭，
  // 避免任何阶段抛错时遗留 Redis 连接。
  const liveEmitter = new LiveStreamEmitter(reportJobId, REDIS_URL);
  let snapshotter: DraftSnapshotter | null = null;
  try {

  await updateJobStatus(reportJobId, "parsing", { startedAt: new Date() });

  // ── Routing info ────────────────────────────────────────────────────────
  await addEvent(reportJobId, "routing", "info", "路由信息", {
    profile_id: profileId ?? null,
    renderer_id: rendererId ?? null,
    contract_version: profileId ? "report-job-input-v2" : "report-job-input-v1",
  });

  await addEvent(reportJobId, "parse_source", "info", "开始解析数据源", {
    step_id: "parse_source",
    step_status: "started",
    display_message: "正在读取并解析问卷",
  });
  // 同步通过 SSE 通知前端：wait → completed、parse_source → active。
  // 数据库事件保持为状态真源，SSE 仅负责让前端及时 refetch。
  await liveEmitter.emit("step.updated", {
    stepId: "parse_source",
    status: "active",
    message: "正在读取并解析问卷",
    at: new Date().toISOString(),
  });

  // ── Step 1: Load questionnaire JSON ──────────────────────────────────────

  let questionnaireJson: unknown;
  try {
    const parseStart = Date.now();
    const ds = reportJob.dataSource;

    if (ds.parsedJsonUrl) {
      // Already parsed
      const buffer = await readArtifact(ds.parsedJsonUrl);
      questionnaireJson = JSON.parse(buffer.toString("utf-8"));
    } else {
      await prisma.dataSource.update({
        where: { id: ds.id },
        data: { parseStatus: "parsing" },
      });

      // Need to parse - read the uploaded xlsx and call content-service to parse
      const xlsxBuffer = await readArtifact(ds.fileUrl);
      const xlsxBase64 = xlsxBuffer.toString("base64");

      // Call content-service to parse the questionnaire into normalized JSON
      const parseRes = await fetch(`${CONTENT_SERVICE_URL}/parse-questionnaire`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${process.env.INTERNAL_TOKEN || ""}`,
        },
        body: JSON.stringify({
          questionnaire_xlsx_base64: xlsxBase64,
        }),
      });

      if (!parseRes.ok) {
        const errData = (await parseRes.json()) as { error?: { message: string } };
        throw new Error(`问卷解析失败: ${errData.error?.message || parseRes.statusText}`);
      }

      const parseData = (await parseRes.json()) as { data?: { questionnaire: unknown } };
      questionnaireJson = parseData.data?.questionnaire;

      if (!questionnaireJson) {
        throw new Error("问卷解析结果为空");
      }

      // Save parsed JSON
      const jsonBuffer = Buffer.from(JSON.stringify(questionnaireJson, null, 2), "utf-8");
      const artifact = await saveArtifact(reportJobId, "parsed_source", "questionnaire.json", jsonBuffer);

      // Update data source
      await prisma.dataSource.update({
        where: { id: ds.id },
        data: {
          parseStatus: "parsed",
          parsedJsonUrl: artifact.url,
        },
      });
    }

    timings.parse_source = (Date.now() - parseStart) / 1000;
    await addEvent(reportJobId, "parse_source", "info", `数据源解析完成，耗时 ${timings.parse_source.toFixed(1)}s`, {
      step_id: "parse_source",
      step_status: "completed",
      display_message: "问卷解析完成",
    });
    await liveEmitter.emit("step.updated", {
      stepId: "parse_source",
      status: "completed",
      message: "问卷解析完成",
      at: new Date().toISOString(),
    });
  } catch (error) {
    const message = error instanceof Error ? error.message : "数据源解析失败";
    await prisma.dataSource.update({
      where: { id: reportJob.dataSource.id },
      data: { parseStatus: "failed" },
    });
    await addEvent(reportJobId, "parse_source", "error", message, {
      step_id: "parse_source",
      step_status: "failed",
      display_message: "读取问卷失败",
    });
    await updateJobStatus(reportJobId, "failed", {
      failedAt: new Date(),
      errorCode: "SOURCE_PARSE_FAILED",
      errorMessage: message,
      timings,
    });
    // 解析阶段失败时也需要把状态同步到前端，并显式发送 job.terminal，
    // 让 SSE 客户端立刻停止轮询、跳到终态。
    await liveEmitter.emit("step.updated", {
      stepId: "parse_source",
      status: "failed",
      message: "读取问卷失败",
      at: new Date().toISOString(),
    });
    await liveEmitter.emit("job.terminal", { status: "failed" });
    throw error;
  }

  // ── Step 2: Generate content (two-step: AI draft → structured content) ──
  //
  // 通用流程（不感知具体业务 Profile/Renderer）：
  //   1. profile_id 来自任务配置（template version capability 回填）。
  //   2. 调用通用 /generate-draft(-stream)，服务端按 profile 决定 draft format
  //      （markdown | json）并在事件里回传 format discriminator。
  //   3. Worker 按 format 落盘草稿（.md / .json），并记录 draftFormat。
  //   4. 调用 /generate：json 草稿传 discriminated draft body；markdown 草稿
  //      传 report_content_md。两条路径都由 format 决定，不再判断 renderer_id。

  let structuredContent: unknown;
  let qualityFromService: { status: string; warnings?: unknown[] } | undefined;
  const streamingEnabled =
    (process.env.REPORT_WORKBENCH_STREAMING_ENABLED ?? "true").toLowerCase() !==
    "false";

  // Profile 必须由任务配置提供。缺失时显式失败，绝不回退到任何硬编码
  // 业务 Profile —— 这正是 SSOT 重构要消除的康彩特例。
  if (!profileId) {
    const message = `任务 ${reportJobId} 未配置 profileId，无法路由内容生成。请确认模板版本已回填 capability 字段。`;
    await updateJobStatus(reportJobId, "generating_content");
    await addEvent(reportJobId, "generate_content", "error", message, {
      error_code: "PROFILE_NOT_CONFIGURED",
      step_id: "generate_draft",
      step_status: "failed",
      display_message: "报告内容生成失败",
    });
    await updateJobStatus(reportJobId, "content_failed", {
      failedAt: new Date(),
      errorCode: "PROFILE_NOT_CONFIGURED",
      errorMessage: message,
      timings,
    });
    await liveEmitter.emit("step.updated", {
      stepId: "generate_draft",
      status: "failed",
      message: "报告内容生成失败",
      at: new Date().toISOString(),
    });
    await liveEmitter.emit("job.terminal", { status: "content_failed" });
    throw new ContentServiceError("PROFILE_NOT_CONFIGURED", message);
  }

  // ── 防御性检查：如果 Profile 要求 valid_count，但任务未提供正整数，立即失败 ──
  const reqSnapshot = (reportJob as Record<string, unknown>).requirementsSnapshot as
    | { required_inputs?: Array<{ key: string; type: string; required: boolean }> }
    | null
    | undefined;
  const validCountRequired = reqSnapshot?.required_inputs?.some(
    (ri) => ri.key === "valid_count" && ri.required && ri.type === "integer",
  );
  if (validCountRequired && (!reportJob.validCount || !Number.isInteger(reportJob.validCount) || reportJob.validCount < 1)) {
    const message = `任务 ${reportJobId} 缺少有效样本数（valid_count），请返回任务配置页面补充。`;
    await updateJobStatus(reportJobId, "generating_content");
    await addEvent(reportJobId, "generate_content", "error", message, {
      error_code: "REQUIRED_JOB_INPUT_MISSING",
      step_id: "validate_job_inputs",
      step_status: "failed",
      display_message: "有效样本数未填写",
    });
    await updateJobStatus(reportJobId, "content_failed", {
      failedAt: new Date(),
      errorCode: "REQUIRED_JOB_INPUT_MISSING",
      errorMessage: message,
      timings,
    });
    await liveEmitter.emit("step.updated", {
      stepId: "validate_job_inputs",
      status: "failed",
      message: "有效样本数未填写",
      at: new Date().toISOString(),
    });
    await liveEmitter.emit("job.terminal", { status: "content_failed" });
    throw new ContentServiceError("REQUIRED_JOB_INPUT_MISSING", message);
  }

  let draftFormat: "markdown" | "json" | string = "markdown";
  try {
    await updateJobStatus(reportJobId, "generating_content");
    const draftPhase = "generate_draft";
    const draftStartedAt = new Date();
    await addEvent(
      reportJobId,
      "generate_content",
      "info",
      "开始生成报告内容",
      {
        step_id: draftPhase,
        step_status: "started",
        display_message: "正在生成报告草稿",
      },
    );
    await liveEmitter.emit("step.updated", {
      stepId: draftPhase,
      status: "active",
      message: "正在生成报告草稿",
      at: new Date().toISOString(),
    });

    const genStart = Date.now();

    // Step 2a: 生成草稿（通用草稿接口；format 由服务端 profile 决定）。
    let draftText = "";
    let jsonDraftObj: unknown = null;
    let repairCount = 0;

    // 草稿快照器按 format 落盘；persist 回调读取闭包中的 draftFormat。
    const draftSnap = new DraftSnapshotter({
      jobId: reportJobId,
      flushIntervalMs: 1000,
      flushThresholdBytes: 8 * 1024,
      persist: (jid, content) => saveDraftContent(jid, content, draftFormat),
    });
    snapshotter = draftSnap;

    const draftPayload = {
      questionnaire: questionnaireJson,
      profile_id: profileId,
      profile_version: profileVersion ?? undefined,
      product: reportJob.product.name,
      region: reportJob.region,
      survey_period: reportJob.surveyPeriod,
      sample_size: reportJob.validCount ?? undefined,
      service_unit: reportJob.serviceUnit ?? undefined,
      theme: reportJob.theme.name,
      key_issue_question_refs: reportJob.keyIssueQuestionRefs,
    };

    async function persistDraftUrl(): Promise<void> {
      if (draftSnap.url) {
        await prisma.reportJob.update({
          where: { id: reportJobId },
          data: {
            draftContentUrl: draftSnap.url,
            draftFormat,
            // 兼容旧预览/SSE：markdown 草稿同时写入 legacy 字段。
            ...(draftFormat === "markdown"
              ? { draftMarkdownUrl: draftSnap.url }
              : {}),
          } as Record<string, unknown>,
        });
      }
    }

    if (streamingEnabled) {
      let diagAttemptCounter = 0;
      try {
        const stream = streamDraft(CONTENT_SERVICE_URL, draftPayload, {
          internalToken: process.env.INTERNAL_TOKEN ?? "",
        });
        for await (const event of stream) {
          if (event.type === "delta") {
            // The generic endpoint supplies format on every validated delta.
            draftFormat = event.format ?? draftFormat;
            await draftSnap.append(event.text);
            await liveEmitter.emit("content.delta", {
              offset: event.offset,
              text: event.text,
              format: draftFormat,
            });
            await persistDraftUrl();
          } else if (event.type === "diagnostic") {
            draftFormat = event.format ?? draftFormat;
            // 保存每次模型原文和修复尝试为诊断产物
            const diagPayload = event.payload as Record<string, unknown> | undefined;
            const diagType = diagPayload?.type as string | undefined;
            const attemptNum = diagPayload?.attempt as number | undefined;
            if (diagType === "schema_validation_result") {
              repairCount++;
              // 记录模型调用审计事件
              await addEvent(reportJobId, "generate_draft", "info", "模型调用审计", {
                step_id: "generate_draft",
                model: diagPayload?.model ?? "unknown",
                response_format: diagPayload?.response_format ?? draftFormat,
                attempt: attemptNum,
                duration_ms: Date.now() - draftStartedAt.getTime(),
                result: diagPayload?.result ?? "unknown",
                error_count: diagPayload?.error_count ?? 0,
                error_paths: (diagPayload?.errors as Array<{ path?: string }> | undefined)?.map((e) => e.path).filter(Boolean),
              });
            }
            if (event.text && draftFormat === "json") {
              // 保存模型原始输出：attempt=0 为初始输出，attempt=N 为第 N 次修复
              const suffix = typeof attemptNum === "number" ? `attempt-${attemptNum}` : `attempt-${diagAttemptCounter++}`;
              try {
                await saveArtifact(
                  reportJobId,
                  "diagnostics",
                  `report_content.${suffix}.json.txt`,
                  Buffer.from(event.text, "utf-8"),
                );
              } catch (err) {
                await addEvent(
                  reportJobId,
                  "generate_draft",
                  "warning",
                  `诊断产物保存失败: ${err instanceof Error ? err.message : String(err)}`,
                  { step_id: "generate_draft", artifact: `report_content.${suffix}.json.txt` },
                );
              }
            }
            if (diagPayload?.errors && Array.isArray(diagPayload.errors)) {
              const errSuffix = typeof attemptNum === "number" ? `attempt-${attemptNum}` : `errors-${diagAttemptCounter}`;
              try {
                await saveArtifact(
                  reportJobId,
                  "diagnostics",
                  `schema-errors.${errSuffix}.json`,
                  Buffer.from(JSON.stringify(diagPayload.errors, null, 2), "utf-8"),
                );
              } catch (err) {
                await addEvent(
                  reportJobId,
                  "generate_draft",
                  "warning",
                  `诊断错误列表保存失败: ${err instanceof Error ? err.message : String(err)}`,
                  { step_id: "generate_draft", artifact: `schema-errors.${errSuffix}.json` },
                );
              }
            }
            await liveEmitter.emit("content.diagnostic", {
              format: draftFormat,
              text: event.text,
              offset: event.offset,
              payload: event.payload,
            });
          } else if (event.type === "completed") {
            draftFormat = event.format ?? "markdown";
            draftText = event.content;
            await draftSnap.replaceFinal(event.content);
            await persistDraftUrl();
          }
        }
      } catch (streamErr) {
        if (streamErr instanceof ContentStreamError) {
          throw new ContentServiceError(streamErr.code, streamErr.message);
        }
        throw streamErr;
      }
    } else {
      // 非流式通用路径：调用 /generate-draft，按返回的 format 落盘。
      const draftResult = await callContentServiceGenerateDraft(draftPayload);
      draftFormat = draftResult.format ?? "markdown";
      draftText =
        typeof draftResult.content === "string"
          ? draftResult.content
          : JSON.stringify(draftResult.content);
      if (draftFormat === "json" && typeof draftResult.content !== "string") {
        jsonDraftObj = draftResult.content;
      }
      await draftSnap.replaceFinal(draftText);
      await persistDraftUrl();
    }

    // JSON 草稿：解析出对象供 /generate 使用（保留原始字符串作为回退）。
    if (draftFormat === "json" && jsonDraftObj === null) {
      try {
        jsonDraftObj = JSON.parse(draftText);
      } catch {
        // 保留原始字符串；/generate 会再次解析。
      }
    }

    timings.generate_draft = (Date.now() - genStart) / 1000;

    if (!draftText && !jsonDraftObj) {
      throw new ContentServiceError(
        "DRAFT_GENERATION_FAILED",
        "AI draft generation did not produce content",
      );
    }

    // 保存已验证草稿 artifact（扩展名跟随 format）。
    const draftExt = draftFormat === "json" ? "json" : "md";
    const draftArtifactContent =
      draftFormat === "json"
        ? JSON.stringify(jsonDraftObj ?? JSON.parse(draftText), null, 2)
        : draftText;
    const draftBuffer = Buffer.from(draftArtifactContent, "utf-8");
    const finalDraftArtifact = await saveArtifact(
      reportJobId,
      "content",
      `report_content.draft.${draftExt}`,
      draftBuffer,
    );
    await prisma.reportJob.update({
      where: { id: reportJobId },
      data: {
        draftContentUrl: finalDraftArtifact.url,
        draftFormat,
        ...(draftFormat === "markdown" ? { draftMarkdownUrl: finalDraftArtifact.url } : {}),
      } as Record<string, unknown>,
    });
    await addEvent(
      reportJobId,
      draftPhase,
      "info",
      `AI draft generated (${draftFormat}), ${draftText.length || draftArtifactContent.length} chars`,
      {
        step_id: draftPhase,
        step_status: "completed",
        display_message: "报告草稿已生成",
        draft_format: draftFormat,
        repair_count: repairCount,
      },
    );
    await liveEmitter.emit("step.updated", {
      stepId: draftPhase,
      status: "completed",
      message: "报告草稿已生成",
      at: new Date().toISOString(),
    });

    // Step 2b: 构建结构化内容 / envelope（按 format 选择 /generate 入参）。
    await addEvent(
      reportJobId,
      "generate_structured",
      "info",
      "调用 /generate 构建结构化报告内容",
      {
        step_id: "generate_structured",
        step_status: "started",
        display_message: "正在构建结构化报告内容",
      },
    );
    await liveEmitter.emit("step.updated", {
      stepId: "generate_structured",
      status: "active",
      message: "正在构建结构化报告内容",
      at: new Date().toISOString(),
    });

    const baseGeneratePayload = {
      questionnaire: questionnaireJson,
      profile_id: profileId,
      profile_version: profileVersion ?? undefined,
      product: reportJob.product.name,
      region: reportJob.region,
      survey_period: reportJob.surveyPeriod,
      sample_size: reportJob.validCount ?? undefined,
      service_unit: reportJob.serviceUnit ?? undefined,
      theme: reportJob.theme.name,
    };

    let result: Awaited<ReturnType<typeof callContentServiceGenerate>>;
    if (draftFormat === "json") {
      result = await callContentServiceGenerate({
        ...baseGeneratePayload,
        draft: { format: "json", content: jsonDraftObj ?? draftText },
      });
    } else {
      result = await callContentServiceGenerate({
        ...baseGeneratePayload,
        report_content_md: draftText,
      });
    }

    structuredContent = result.content;
    qualityFromService = result.quality;
    timings.generate_content = (Date.now() - genStart) / 1000;

    // If repair ran on the success path, persist the audit trail to the
    // job event log so we can review what P0/P1/... did. The saved
    // structured_content.v1.json artifact stays clean — repair audit lives
    // ONLY in events, never inside the content JSON.
    if (result.repair && result.repair.applied) {
      await addEvent(
        reportJobId,
        "generate_content",
        "info",
        `Repair Policy 已应用：${result.repair.stages.join(", ")}（修复 ${result.repair.fixes_applied.length} 段，遗留 ${result.repair.deferred.length} 项）`,
        { repair: result.repair },
      );
    }

    // Validate: PROGRAMMATIC_MODE is not allowed
    const quality = result.quality;
    const hasProgrammaticWarning = quality?.warnings?.some(
      (w: unknown) => (w as { code?: string })?.code === "PROGRAMMATIC_MODE",
    );
    if (hasProgrammaticWarning) {
      throw new ContentServiceError(
        "PROGRAMMATIC_MODE_DETECTED",
        "检测到 PROGRAMMATIC_MODE 警告，AI 草稿生成流程不应出现此模式",
      );
    }

    // Check quality status and log warnings
    const qualityStatus = quality?.status;
    const qualityWarnings = quality?.warnings as Array<{ code: string; message: string; severity: string }> | undefined;

    if (qualityStatus === "review_required" && qualityWarnings && qualityWarnings.length > 0) {
      // Log each warning as a separate warning event with full locator fields
      for (const warning of qualityWarnings) {
        const w = warning as unknown as Record<string, unknown>;
        await addEvent(
          reportJobId,
          "generate_content",
          "warning",
          warning.message,
          {
            warning_code: warning.code,
            severity: warning.severity,
            section_number: typeof w.section_number === "string" ? w.section_number : null,
            question_ref: typeof w.question_ref === "string" ? w.question_ref : null,
            subtitle: typeof w.subtitle === "string" ? w.subtitle : null,
            paragraph_id: typeof w.paragraph_id === "string" ? w.paragraph_id : null,
            actual: typeof w.actual === "number" ? w.actual : null,
            minimum: typeof w.minimum === "number" ? w.minimum : null,
            maximum: typeof w.maximum === "number" ? w.maximum : null,
          },
        );
      }

      await addEvent(
        reportJobId,
        "generate_content",
        "warning",
        `内容生成完成，但有 ${qualityWarnings.length} 个问题需要人工复核`,
        {
          quality_status: qualityStatus,
          warning_count: qualityWarnings.length,
        },
      );
    } else {
      await addEvent(reportJobId, "generate_content", "info", `内容生成完成，耗时 ${timings.generate_content.toFixed(1)}s`, {
        quality_status: qualityStatus,
        contract_version: result.content.contract_version,
      });
    }

    // Save content JSON artifact
    const contentBuffer = Buffer.from(JSON.stringify(structuredContent, null, 2), "utf-8");
    const contentArtifact = await saveArtifact(reportJobId, "content", "structured_content.v1.json", contentBuffer);

    await prisma.reportJob.update({
      where: { id: reportJobId },
      data: { contentJsonUrl: contentArtifact.url },
    });
  } catch (error) {
    const code = error instanceof ContentServiceError ? error.code : "CONTENT_GENERATION_FAILED";
    const message = error instanceof Error ? error.message : "内容生成失败";
    const details =
      error instanceof ContentServiceError ? error.details : undefined;
    // Preserve the structured error list so Repair Policy and the UI can
    // route by stable error code instead of regex-parsing the message.
    const errors_structured =
      error instanceof ContentServiceError ? error.errorsStructured : undefined;
    const checks =
      error instanceof ContentServiceError ? error.checks : undefined;
    // Preserve the repair audit so the event log records what P0+ tried
    // even when the report still failed after repair.
    const repair =
      error instanceof ContentServiceError ? error.repair : undefined;
    await addEvent(reportJobId, "generate_content", "error", message, {
      error_code: code,
      details,
      errors_structured,
      checks,
      repair,
      step_id: "generate_draft",
      step_status: "failed",
      display_message: "报告内容生成失败",
    });
    await updateJobStatus(reportJobId, "content_failed", {
      failedAt: new Date(),
      errorCode: code,
      errorMessage: message,
      timings,
    });
    // 未验证 JSON 不写入 draftContentUrl；诊断原文如需保留，仅写 diagnostic artifact。
    try {
      if (snapshotter?.length && draftFormat !== "json") {
        await snapshotter.flush();
        if (snapshotter.url) {
          await prisma.reportJob.update({
            where: { id: reportJobId },
            data: { draftContentUrl: snapshotter.url } as Record<string, unknown>,
          });
        }
      } else if (snapshotter?.length && draftFormat === "json") {
        await saveArtifact(
          reportJobId,
          "diagnostics",
          "report_content.unvalidated.json.txt",
          Buffer.from(snapshotter.content, "utf-8"),
        );
      }
    } catch {
      // ignore
    }
    // 数据库事件已记录 step_status=failed，这里再通过 SSE 推一次 step.updated
    // 让前端立刻刷新时间轴；emitter 由外层 finally 统一关闭，本处不再 close。
    await liveEmitter.emit("step.updated", {
      stepId: "generate_draft",
      status: "failed",
      message: "报告内容生成失败",
      at: new Date().toISOString(),
    });
    await liveEmitter.emit("job.terminal", { status: "content_failed" });
    throw error;
  }

  await liveEmitter.emit("step.updated", {
    stepId: "generate_structured",
    status: "completed",
    message: "结构化内容已生成",
    at: new Date().toISOString(),
  });

  // ── Step 3: Render template ──────────────────────────────────────────────

  let outputDocxUrl: string;
  try {
    await updateJobStatus(reportJobId, "rendering_template");
    await addEvent(reportJobId, "render_template", "info", "开始渲染 Word 模板", {
      step_id: "render_template",
      step_status: "started",
      display_message: "正在填充并检查 Word 模板",
    });
    await liveEmitter.emit("step.updated", {
      stepId: "render_template",
      status: "active",
      message: "正在填充并检查 Word 模板",
      at: new Date().toISOString(),
    });

    const renderStart = Date.now();

    // 路由策略：
    //   - rendererId 为空时 → 任务未配置 renderer，拒绝执行
    //   - rendererId 有值时 → 按 renderer_id 路由到对应 renderer
    // template_type 从 structured_content.meta.template_type 读取
    if (!rendererId) {
      throw new TemplateServiceError(
        "RENDERER_NOT_CONFIGURED",
        `任务 ${reportJobId} 未配置 rendererId，无法路由模板渲染。请确认模板版本已回填 capability 字段。`,
      );
    }

    const sc = structuredContent as { meta?: { template_type?: unknown } } | undefined;
    const templateTypeFromContent =
      sc && sc.meta && typeof sc.meta.template_type === "string"
        ? (sc.meta.template_type as string)
        : null;
    const renderTemplateType =
      templateTypeFromContent || "用药体验与疗效反馈";

    const renderPayload: Record<string, unknown> = {
      content_v1: structuredContent,
      template_type: renderTemplateType,
      renderer_id: rendererId,
    };

    const renderResult = await callTemplateServiceRender(renderPayload);

    timings.render_template = (Date.now() - renderStart) / 1000;

    // Save output docx
    const docxBuffer = Buffer.from(renderResult.docx_base64, "base64");
    const docxArtifact = await saveArtifact(reportJobId, "output", "report.docx", docxBuffer);
    outputDocxUrl = docxArtifact.url;

    await prisma.reportJob.update({
      where: { id: reportJobId },
      data: { outputDocxUrl: docxArtifact.url },
    });

    await addEvent(reportJobId, "render_template", "info", `模板渲染完成，耗时 ${timings.render_template.toFixed(1)}s`, {
      step_id: "render_template",
      step_status: "completed",
      display_message: "Word 模板已生成",
    });
    // 与其他阶段保持一致：完成时也通过 SSE 立即推一次 step.updated，
    // 否则前端要等到 complete 阶段的事件才会看到 render_template 翻红 → 绿。
    await liveEmitter.emit("step.updated", {
      stepId: "render_template",
      status: "completed",
      message: "Word 模板已生成",
      at: new Date().toISOString(),
    });
  } catch (error) {
    const code = error instanceof TemplateServiceError ? error.code : "TEMPLATE_RENDER_FAILED";
    const message = error instanceof Error ? error.message : "模板渲染失败";
    const details =
      error instanceof TemplateServiceError ? error.details : undefined;
    await addEvent(reportJobId, "render_template", "error", message, {
      error_code: code,
      details,
      step_id: "render_template",
      step_status: "failed",
      display_message: "Word 模板生成失败",
    });
    await updateJobStatus(reportJobId, "template_failed", {
      failedAt: new Date(),
      errorCode: code,
      errorMessage: message,
      timings,
    });
    // 与 parse_source / generate_markdown 失败路径对称：先发 step.updated，
    // 再发 job.terminal；emitter 由外层 finally 关闭。
    await liveEmitter.emit("step.updated", {
      stepId: "render_template",
      status: "failed",
      message: "Word 模板生成失败",
      at: new Date().toISOString(),
    });
    await liveEmitter.emit("job.terminal", { status: "template_failed" });
    throw error;
  }

  // ── Step 4: Complete ─────────────────────────────────────────────────────

  timings.total = (Date.now() - pipelineStart) / 1000;
  
  // Determine final status based on quality
  const finalQualityStatus = qualityFromService?.status;
  const finalStatus = finalQualityStatus === "review_required" ? "review_required" as ReportJobStatus : "completed" as ReportJobStatus;
  
  await updateJobStatus(reportJobId, finalStatus, {
    completedAt: new Date(),
    timings,
  });
  
  const isReviewRequired = (finalStatus as string) === "review_required";
  const statusMessage = isReviewRequired 
    ? `报告已生成，但有内容问题需要人工复核，总耗时 ${timings.total.toFixed(1)}s`
    : `报告生成完成，总耗时 ${timings.total.toFixed(1)}s`;
  
  await addEvent(reportJobId, "complete", "info", statusMessage, {
    output_docx_url: outputDocxUrl,
    timings,
    final_status: finalStatus,
    step_id: "complete",
    step_status: isReviewRequired ? "warning" : "completed",
    display_message: isReviewRequired ? "报告生成完成，待人工复核" : "报告生成完成",
  });
  await liveEmitter.emit("step.updated", {
    stepId: "complete",
    status: isReviewRequired ? "warning" : "completed",
    message: isReviewRequired ? "报告生成完成，待人工复核" : "报告生成完成",
    at: new Date().toISOString(),
  });
  await liveEmitter.emit("job.terminal", { status: finalStatus });
  } finally {
    // 统一关闭 SSE 通道：无论 pipeline 成功、失败还是抛出未预期异常，
    // emitter 都要被关闭，避免 Redis 连接泄漏。
    await liveEmitter.close();
  }
}

// ── Worker ───────────────────────────────────────────────────────────────────

const QUEUE_NAME = "report-jobs";

const worker = new Worker<{ reportJobId: string }>(
  QUEUE_NAME,
  async (job) => {
    console.log(`[Worker] Processing job: ${job.data.reportJobId}`);
    try {
      await executePipeline(job);
      console.log(`[Worker] Job completed: ${job.data.reportJobId}`);
    } catch (error) {
      console.error(`[Worker] Job failed: ${job.data.reportJobId}`, error);
      throw error;
    }
  },
  {
    connection: parseRedisConnection(REDIS_URL),
    concurrency: 2,
    limiter: {
      max: 5,
      duration: 60_000,
    },
  },
);

worker.on("ready", () => {
  console.log(`[Worker] Ready. Listening on queue: ${QUEUE_NAME}`);
});

worker.on("failed", (job, error) => {
  console.error(`[Worker] Job ${job?.id} failed:`, error.message);
});

worker.on("error", (error) => {
  console.error("[Worker] Worker error:", error);
});

// Graceful shutdown
process.on("SIGINT", async () => {
  console.log("[Worker] Shutting down...");
  await worker.close();
  await prisma.$disconnect();
  process.exit(0);
});

process.on("SIGTERM", async () => {
  console.log("[Worker] Shutting down...");
  await worker.close();
  await prisma.$disconnect();
  process.exit(0);
});

console.log("[Worker] Starting report-job worker...");
