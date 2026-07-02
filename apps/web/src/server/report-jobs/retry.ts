export const RETRYABLE_STATUSES = new Set([
  "failed",
  "content_failed",
  "template_failed",
]);

export function isRetryableStatus(status: string): boolean {
  return RETRYABLE_STATUSES.has(status);
}

export function ensureRetryRequestId(
  current: string | null,
  create: () => string,
): string {
  return current ?? create();
}

export interface RetrySourceJob {
  id: string;
  title: string;
  themeId: string;
  productId: string;
  templateVersionId: string;
  dataSourceId: string;
  region: string;
  surveyPeriod: string;
  keyIssueQuestionRefs: string[];
  serviceUnit?: string | null;
  validCount?: number | null;
  outputFormat: string;
  remark?: string | null;
  createdById: string;
  profileId?: string | null;
  profileVersion?: string | null;
  contentSchema?: string | null;
  rendererId?: string | null;
  jobInputs?: Record<string, unknown> | null;
  requirementsSnapshot?: Record<string, unknown> | null;
}

export function buildRetryCreateInput(
  source: RetrySourceJob,
  requestId: string,
) {
  return {
    title: source.title,
    themeId: source.themeId,
    productId: source.productId,
    templateVersionId: source.templateVersionId,
    dataSourceId: source.dataSourceId,
    region: source.region,
    surveyPeriod: source.surveyPeriod,
    keyIssueQuestionRefs: source.keyIssueQuestionRefs,
    serviceUnit: source.serviceUnit ?? undefined,
    validCount: source.validCount ?? undefined,
    outputFormat: source.outputFormat,
    remark: source.remark ?? undefined,
    createdById: source.createdById,
    profileId: source.profileId ?? undefined,
    profileVersion: source.profileVersion ?? undefined,
    contentSchema: source.contentSchema ?? undefined,
    rendererId: source.rendererId ?? undefined,
    jobInputs: source.jobInputs ?? undefined,
    requirementsSnapshot: source.requirementsSnapshot ?? undefined,
    retryOfJobId: source.id,
    retryRequestId: requestId,
    status: "queued" as const,
  };
}
