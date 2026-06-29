import "dotenv/config";
import { Worker, Job } from "bullmq";
import { PrismaClient, ReportJobStatus, ReportJobEventLevel } from "@prisma/client";
import { readFile, mkdir, writeFile } from "fs/promises";
import { join, dirname } from "path";

import {
  ContentStreamError,
  DraftSnapshotter,
  LiveStreamEmitter,
  saveDraftMarkdown,
  streamReportContentMarkdown,
} from "./stream";

// ── Env ──────────────────────────────────────────────────────────────────────

function requireEnv(key: string): string {
  const value = process.env[key];
  if (!value) throw new Error(`Missing env: ${key}`);
  return value;
}

const REDIS_URL = requireEnv("REDIS_URL");
const DATABASE_URL = requireEnv("DATABASE_URL");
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

interface MarkdownGenerateResult {
  report_content_md: string;
  timings?: Record<string, number>;
}

async function generateReportContentMarkdown(payload: {
  questionnaire: unknown;
  product: string;
  region: string;
  survey_period: string;
  sample_size?: number;
  service_unit?: string;
  theme?: string;
  key_issue_question_refs?: string[];
}): Promise<MarkdownGenerateResult> {
  const res = await fetch(`${CONTENT_SERVICE_URL}/generate-markdown`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${process.env.INTERNAL_TOKEN || ""}`,
    },
    body: JSON.stringify(payload),
  });
  const data = (await res.json()) as {
    data?: MarkdownGenerateResult;
    error?: { code: string; message: string; details?: unknown[] };
  };
  if (!res.ok || !data.data) {
    const err = data.error;
    throw new ContentServiceError(
      err?.code || "MARKDOWN_GENERATION_FAILED",
      err?.message || "AI markdown 生成失败",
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
  report_content_md: string;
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

  await updateJobStatus(reportJobId, "parsing", { startedAt: new Date() });
  await addEvent(reportJobId, "parse_source", "info", "开始解析数据源", {
    step_id: "parse_source",
    step_status: "started",
    display_message: "正在读取并解析问卷",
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
    throw error;
  }

  // ── Step 2: Generate content (two-step: AI markdown → structured content) ──

  let structuredContent: unknown;
  let qualityFromService: { status: string; warnings?: unknown[] } | undefined;
  const streamingEnabled =
    (process.env.REPORT_WORKBENCH_STREAMING_ENABLED ?? "true").toLowerCase() !==
    "false";
  const liveEmitter = new LiveStreamEmitter(reportJobId, REDIS_URL);
  let snapshotter: DraftSnapshotter | null = null;
  try {
    await updateJobStatus(reportJobId, "generating_content");
    await addEvent(
      reportJobId,
      "generate_content",
      "info",
      "开始生成报告内容",
      {
        step_id: "generate_markdown",
        step_status: "started",
        display_message: "正在生成报告草稿",
      },
    );
    await liveEmitter.emit("step.updated", {
      stepId: "generate_markdown",
      status: "active",
      message: "正在生成报告草稿",
      at: new Date().toISOString(),
    });

    const genStart = Date.now();

    // Step 2a: Generate report_content_md via AI (streaming)
    snapshotter = new DraftSnapshotter({
      jobId: reportJobId,
      flushIntervalMs: 1000,
      flushThresholdBytes: 8 * 1024,
      persist: saveDraftMarkdown,
    });

    let reportContentMd = "";
    if (streamingEnabled) {
      try {
        const stream = streamReportContentMarkdown(
          CONTENT_SERVICE_URL,
          {
            questionnaire: questionnaireJson,
            product: reportJob.product.name,
            region: reportJob.region,
            survey_period: reportJob.surveyPeriod,
            sample_size: reportJob.validCount ?? undefined,
            service_unit: reportJob.serviceUnit ?? undefined,
            theme: reportJob.theme.name,
            key_issue_question_refs: reportJob.keyIssueQuestionRefs,
          },
          { internalToken: process.env.INTERNAL_TOKEN ?? "" },
        );
        for await (const event of stream) {
          if (event.type === "delta") {
            await snapshotter.append(event.text);
            await liveEmitter.emit("content.delta", {
              offset: event.offset,
              text: event.text,
            });
            if (snapshotter.url) {
              await prisma.reportJob.update({
                where: { id: reportJobId },
                data: { draftMarkdownUrl: snapshotter.url },
              });
            }
          } else if (event.type === "completed") {
            reportContentMd = event.content;
            await snapshotter.replaceFinal(event.content);
            if (snapshotter.url) {
              await prisma.reportJob.update({
                where: { id: reportJobId },
                data: { draftMarkdownUrl: snapshotter.url },
              });
            }
          }
        }
      } catch (streamErr) {
        if (streamErr instanceof ContentStreamError) {
          throw new ContentServiceError(streamErr.code, streamErr.message);
        }
        throw streamErr;
      }
    } else {
      const mdResult = await generateReportContentMarkdown({
        questionnaire: questionnaireJson,
        product: reportJob.product.name,
        region: reportJob.region,
        survey_period: reportJob.surveyPeriod,
        sample_size: reportJob.validCount ?? undefined,
        service_unit: reportJob.serviceUnit ?? undefined,
        theme: reportJob.theme.name,
        key_issue_question_refs: reportJob.keyIssueQuestionRefs,
      });
      reportContentMd = mdResult.report_content_md;
      await snapshotter.replaceFinal(reportContentMd);
      if (snapshotter.url) {
        await prisma.reportJob.update({
          where: { id: reportJobId },
          data: { draftMarkdownUrl: snapshotter.url },
        });
      }
      timings.generate_markdown = mdResult.timings?.generate_markdown_total ?? 0;
    }

    timings.generate_markdown =
      timings.generate_markdown ?? (Date.now() - genStart) / 1000;

    if (!reportContentMd) {
      throw new ContentServiceError(
        "MARKDOWN_GENERATION_FAILED",
        "AI markdown 生成未产出内容",
      );
    }

    const mdBuffer = Buffer.from(reportContentMd, "utf-8");
    await saveArtifact(reportJobId, "content", "report_content.md", mdBuffer);
    await addEvent(
      reportJobId,
      "generate_markdown",
      "info",
      `AI markdown 生成完成，长度 ${reportContentMd.length} 字符`,
      {
        step_id: "generate_markdown",
        step_status: "completed",
        display_message: "报告草稿已生成",
      },
    );
    await liveEmitter.emit("step.updated", {
      stepId: "generate_markdown",
      status: "completed",
      message: "报告草稿已生成",
      at: new Date().toISOString(),
    });

    // Step 2b: build structured content
    await addEvent(
      reportJobId,
      "generate_structured",
      "info",
      "调用 /generate 构建 structured_content",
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
    const result = await callContentServiceGenerate({
      questionnaire: questionnaireJson,
      report_content_md: reportContentMd,
      product: reportJob.product.name,
      region: reportJob.region,
      survey_period: reportJob.surveyPeriod,
      sample_size: reportJob.validCount ?? undefined,
      service_unit: reportJob.serviceUnit ?? undefined,
      theme: reportJob.theme.name,
    });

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
        "检测到 PROGRAMMATIC_MODE 警告，AI markdown 生成流程不应出现此模式",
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
      step_id: "generate_markdown",
      step_status: "failed",
      display_message: "报告内容生成失败",
    });
    await updateJobStatus(reportJobId, "content_failed", {
      failedAt: new Date(),
      errorCode: code,
      errorMessage: message,
      timings,
    });
    // Persist whatever draft we had so the user can see partial content.
    try {
      if (snapshotter) await snapshotter.flush();
      if (snapshotter?.url) {
        await prisma.reportJob.update({
          where: { id: reportJobId },
          data: { draftMarkdownUrl: snapshotter.url },
        });
      }
    } catch {
      // ignore
    }
    await liveEmitter.emit("job.terminal", { status: "content_failed" });
    await liveEmitter.close();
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

    // 注意：template-service 当前只支持内置模板（template_id=efficacy-v1），
    // 通过 manifest 内置 docx 渲染；不需要传 template_docx_base64。
    // template_type 必须命中 manifest.payload_template_types：
    //   - "用药体验与疗效反馈"
    //   - "依从性与用药习惯"
    // 优先用 structured_content.meta.template_type；否则从 templateVersion.manifest 取
    const sc = structuredContent as { meta?: { template_type?: unknown } } | undefined;
    const templateTypeFromContent =
      sc && sc.meta && typeof sc.meta.template_type === "string"
        ? (sc.meta.template_type as string)
        : null;
    const manifest = reportJob.templateVersion.manifest as Record<string, unknown> | null;
    const templateTypeFromManifest =
      manifest && typeof manifest.template_type === "string"
        ? (manifest.template_type as string)
        : null;
    // Use content meta.template_type if present; otherwise fall back to the default.
    // NOTE: templateTypeFromManifest is the template *identifier* (e.g. "patient-questionnaire-report"),
    // NOT a payload_template_type. Do NOT use it here — the template-service preflight expects
    // one of payload_template_types ("用药体验与疗效反馈" | "依从性与用药习惯").
    const renderTemplateType =
      templateTypeFromContent || "用药体验与疗效反馈";

    const renderResult = await callTemplateServiceRender({
      content_v1: structuredContent,
      template_id: "efficacy-v1",
      template_type: renderTemplateType,
    });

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
    await liveEmitter.emit("job.terminal", { status: "template_failed" });
    await liveEmitter.close();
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
  await liveEmitter.close();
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
