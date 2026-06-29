import { ZodError } from "zod";

import { fail, newRequestId, ok } from "@/server/http";
import {
  createReportJob,
  ensureReportJobReferences,
  listReportJobsPaginated,
} from "@/server/report-jobs/repository";
import {
  type ReportJobInputV1,
  ReportJobInputSchema,
} from "@/server/report-jobs/schema";
import { reportJobReferenceErrors } from "@/server/report-jobs/reference-validation";
import {
  getReportJobQueue,
  isQueueConfigured,
} from "@/server/queue/report-jobs";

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
  | { ok: true; data: ReportJobInputV1 }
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

  const refs = await ensureReportJobReferences(parsed.data);
  const refErrors = reportJobReferenceErrors(refs);
  if (refErrors.length > 0) {
    return fail({
      status: 400,
      code: "REPORT_JOB_REFERENCE_INVALID",
      message: "任务引用对象校验失败",
      requestId,
      details: refErrors,
    });
  }

  const job = await createReportJob({
    title:
      parsed.data.title ||
      `${refs.product?.name ?? ""}-${refs.theme?.name ?? ""}报告`,
    themeId: parsed.data.theme_id,
    productId: parsed.data.product_id,
    templateVersionId: parsed.data.template_version_id,
    dataSourceId: parsed.data.data_source_id,
    region: parsed.data.region,
    surveyPeriod: parsed.data.survey_period,
    keyIssueQuestionRefs: parsed.data.key_issue_question_refs,
    serviceUnit: parsed.data.service_unit,
    validCount: parsed.data.valid_count,
    outputFormat: parsed.data.output_format,
    remark: parsed.data.remark,
    createdById: DEV_CREATED_BY_ID,
  });

  const queue = getReportJobQueue();
  await queue.add(
    "report.generate",
    { reportJobId: job.id },
    { jobId: job.id },
  );

  return ok(job, requestId);
}
