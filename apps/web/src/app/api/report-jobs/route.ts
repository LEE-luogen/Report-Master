import { ZodError } from "zod";

import { prisma } from "@/server/db";
import { fail, newRequestId, ok } from "@/server/http";
import {
  createReportJob,
  ensureReportJobReferences,
  listReportJobsPaginated,
} from "@/server/report-jobs/repository";
import {
  type ReportJobInput,
  type ReportJobInputV1,
  type ReportJobInputV2,
  ReportJobInputSchema,
} from "@/server/report-jobs/schema";
import { reportJobReferenceErrors } from "@/server/report-jobs/reference-validation";
import {
  getReportJobQueue,
  isQueueConfigured,
} from "@/server/queue/report-jobs";
import { buildRequirements } from "@/server/report-profiles/requirements";
import { validateDynamicInputs } from "@/server/report-profiles/input-validation";
import type { TemplateCapability } from "@/server/report-profiles/types";

const DEV_CREATED_BY_ID = "dev-system-user";

function zodDetails(
  error: ZodError,
): Array<{ path: string; message: string }> {
  return error.issues.map((issue) => ({
    path: issue.path.join("."),
    message: issue.message,
  }));
}

async function readAndValidate(
  body: unknown,
): Promise<
  | { ok: true; data: ReportJobInput }
  | { ok: false; response: Response }
> {
  const requestId = newRequestId();
  try {
    const parsed = ReportJobInputSchema.parse(body);
    return { ok: true, data: parsed };
  } catch (error) {
    if (error instanceof ZodError) {
      return {
        ok: false,
        response: fail({
          status: 422,
          code: "VALIDATION_ERROR",
          message: "请求参数校验失败",
          requestId,
          details: zodDetails(error),
        }),
      };
    }
    return {
      ok: false,
      response: fail({
        status: 500,
        code: "UNKNOWN_ERROR",
        message: "请求体解析失败",
        requestId,
      }),
    };
  }
}

/**
 * Handle v1 input: validate references, resolve routing fields from template version capability,
 * and convert to job creation params.
 */
async function handleV1Input(
  data: ReportJobInputV1,
  requestId: string,
  templateVersion?: Awaited<ReturnType<typeof prisma.templateVersion.findUnique>>,
) {
  const refs = await ensureReportJobReferences(data);
  const refErrors = reportJobReferenceErrors(refs);
  if (refErrors.length > 0) {
    return {
      ok: false as const,
      response: fail({
        status: 400,
        code: "REPORT_JOB_REFERENCE_INVALID",
        message: "任务引用对象校验失败",
        requestId,
        details: refErrors,
      }),
    };
  }

  // Load template version if not passed in (to get routing fields)
  if (!templateVersion) {
    templateVersion = await prisma.templateVersion.findUnique({
      where: { id: data.template_version_id },
    });
  }

  // Resolve routing fields from template version
  const tv = templateVersion as
    | { profileId?: string | null; profileVersion?: string | null; contentSchema?: string | null; rendererId?: string | null; capability?: TemplateCapability | null }
    | null
    | undefined;
  const profileId = tv?.profileId ?? null;
  const profileVersion = tv?.profileVersion ?? null;
  const contentSchema = tv?.contentSchema ?? null;
  const rendererId = tv?.rendererId ?? null;

  return {
    ok: true as const,
    params: {
      title:
        data.title ||
        `${(refs as { product?: { name?: string } }).product?.name ?? ""}-${(refs as { theme?: { name?: string } }).theme?.name ?? ""}报告`,
      themeId: data.theme_id,
      productId: data.product_id,
      templateVersionId: data.template_version_id,
      dataSourceId: data.data_source_id,
      region: data.region,
      surveyPeriod: data.survey_period,
      keyIssueQuestionRefs: data.key_issue_question_refs,
      serviceUnit: data.service_unit,
      validCount: data.valid_count,
      outputFormat: data.output_format,
      remark: data.remark,
      createdById: DEV_CREATED_BY_ID,
      // Routing fields resolved from template version capability
      profileId: profileId ?? undefined,
      profileVersion: profileVersion ?? undefined,
      contentSchema: contentSchema ?? undefined,
      rendererId: rendererId ?? undefined,
      jobInputs: { key_issue_question_refs: data.key_issue_question_refs } as Record<string, unknown>,
    },
  };
}

/**
 * Handle v2 input: load capability, build requirements, validate dynamic inputs.
 */
async function handleV2Input(
  data: ReportJobInputV2,
  requestId: string,
) {
  // Load template version with capability
  const templateVersion = await prisma.templateVersion.findUnique({
    where: { id: data.template_version_id },
    include: { template: true },
  });

  if (!templateVersion) {
    return {
      ok: false as const,
      response: fail({
        status: 404,
        code: "TEMPLATE_VERSION_NOT_FOUND",
        message: `模板版本 ${data.template_version_id} 不存在`,
        requestId,
      }),
    };
  }

  if (templateVersion.status !== "published") {
    return {
      ok: false as const,
      response: fail({
        status: 400,
        code: "TEMPLATE_NOT_PUBLISHED",
        message: "模板版本未发布，禁止创建生成任务",
        requestId,
      }),
    };
  }

  const capability = (templateVersion as unknown as { capability: TemplateCapability | null }).capability;
  if (!capability) {
    return {
      ok: false as const,
      response: fail({
        status: 400,
        code: "TEMPLATE_CAPABILITY_INVALID",
        message: "模板版本缺少能力声明（capability）",
        requestId,
      }),
    };
  }

  // Build requirements
  const reqResult = buildRequirements(data.template_version_id, capability);
  if (!reqResult.ok) {
    return {
      ok: false as const,
      response: fail({
        status: 400,
        code: reqResult.error.code,
        message: reqResult.error.message,
        requestId,
      }),
    };
  }

  // Validate dynamic inputs against requirements
  const inputs = (data.inputs ?? {}) as Record<string, unknown>;
  const inputErrors = validateDynamicInputs(
    inputs,
    capability.input_requirements ?? [],
  );
  if (inputErrors.length > 0) {
    return {
      ok: false as const,
      response: fail({
        status: 422,
        code: "DYNAMIC_INPUT_INVALID",
        message: "动态输入校验失败",
        requestId,
        details: inputErrors,
      }),
    };
  }

  // Validate data source exists
  const dataSource = await prisma.dataSource.findUnique({
    where: { id: data.data_source_id },
  });
  if (!dataSource) {
    return {
      ok: false as const,
      response: fail({
        status: 400,
        code: "REPORT_JOB_REFERENCE_INVALID",
        message: "数据源不存在",
        requestId,
        details: [{ path: "data_source_id", message: "数据源不存在" }],
      }),
    };
  }

  // Extract theme/product from inputs or use defaults
  const themeId = (inputs.theme_id as string) ?? "";
  const productId = (inputs.product_id as string) ?? "";

  // Validate theme/product if provided
  if (themeId) {
    const theme = await prisma.reportTheme.findUnique({ where: { id: themeId } });
    if (!theme) {
      return {
        ok: false as const,
        response: fail({
          status: 400,
          code: "REPORT_JOB_REFERENCE_INVALID",
          message: "主题不存在",
          requestId,
          details: [{ path: "theme_id", message: "主题不存在" }],
        }),
      };
    }
  }

  const requirements = reqResult.requirements;
  const keyIssueRefs = (inputs.key_issue_question_refs as string[]) ?? [];

  return {
    ok: true as const,
    params: {
      title:
        data.title ?? `${requirements.profile.display_name}报告`,
      themeId,
      productId,
      templateVersionId: data.template_version_id,
      dataSourceId: data.data_source_id,
      region: (inputs.region as string) ?? "",
      surveyPeriod: (inputs.survey_period as string) ?? "",
      keyIssueQuestionRefs: keyIssueRefs,
      serviceUnit: inputs.service_unit as string | undefined,
      validCount: inputs.valid_count as number | undefined,
      outputFormat: data.output_format,
      createdById: DEV_CREATED_BY_ID,
      profileId: requirements.profile.id,
      profileVersion: requirements.profile.version,
      contentSchema: capability.accepts.content_schema,
      rendererId: requirements.renderer_id,
      jobInputs: inputs,
      requirementsSnapshot: requirements as unknown as Record<string, unknown>,
    },
  };
}

export async function GET(request: Request) {
  const requestId = newRequestId();
  const url = new URL(request.url);
  const sp = url.searchParams;
  const result = await listReportJobsPaginated(DEV_CREATED_BY_ID, {
    title: sp.get("title") ?? undefined,
    themeId: sp.get("theme_id") ?? undefined,
    productId: sp.get("product_id") ?? undefined,
    status: sp.get("status") ?? undefined,
    page: sp.get("page") ? Number(sp.get("page")) : undefined,
    pageSize: sp.get("page_size") ? Number(sp.get("page_size")) : undefined,
  });
  return ok(result, requestId);
}

export async function POST(request: Request) {
  const requestId = newRequestId();

  if (!isQueueConfigured()) {
    return fail({
      status: 503,
      code: "QUEUE_NOT_CONFIGURED",
      message: "REDIS_URL 未配置，无法创建异步任务",
      requestId,
    });
  }

  let raw: unknown;
  try {
    raw = await request.json();
  } catch {
    return fail({
      status: 400,
      code: "INVALID_JSON",
      message: "请求体不是合法的 JSON",
      requestId,
    });
  }

  const parsed = await readAndValidate(raw);
  if (!parsed.ok) {
    return parsed.response;
  }

  const data = parsed.data;
  let result;

  if (data.contract_version === "report-job-input-v1") {
    result = await handleV1Input(data, requestId);
  } else {
    result = await handleV2Input(data, requestId);
  }

  if (!result.ok) {
    return result.response;
  }

  const job = await createReportJob(result.params);

  const queue = getReportJobQueue();
  await queue.add(
    "report.generate",
    { reportJobId: job.id },
    { jobId: job.id },
  );

  return ok(job, requestId);
}
