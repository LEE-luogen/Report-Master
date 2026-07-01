import { requireEnv } from "@/server/env";
import type { ReportJobInputV1 } from "@/server/report-jobs/schema";

export interface ContentGeneratePayload {
  contract_version: "report-job-input-v1";
  title?: string;
  theme_id: string;
  product_id: string;
  region: string;
  survey_period: string;
  key_issue_question_refs: string[];
  service_unit?: string;
  valid_count?: number;
  data_source: {
    questionnaire_json: unknown;
  };
}

export interface ContentGenerateResult {
  structured_content: unknown;
  quality: { status: string; checks?: unknown[] };
  contract_version: string;
}

export async function generateContent(
  payload: ContentGeneratePayload,
): Promise<ContentGenerateResult> {
  const baseUrl = requireEnv("CONTENT_SERVICE_URL");
  const res = await fetch(`${baseUrl}/generate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = (await res.json()) as {
    data?: ContentGenerateResult;
    error?: { code: string; message: string; details?: unknown[] };
    request_id?: string;
  };
  if (!res.ok || !data.data) {
    throw new ContentServiceError(
      data.error?.code || "CONTENT_GENERATION_FAILED",
      data.error?.message || "内容服务生成失败",
      data.error?.details || [],
    );
  }
  return data.data;
}

export class ContentServiceError extends Error {
  constructor(
    public readonly code: string,
    message: string,
    public readonly details: unknown[] = [],
  ) {
    super(message);
    this.name = "ContentServiceError";
  }
}

export interface QuestionnaireOption {
  label: string;
  text: string;
  count: string | number;
  pct: string;
}

export interface QuestionnaireItem {
  number: number;
  question: string;
  options: QuestionnaireOption[];
  total?: string | number | null;
}

export interface ParsedQuestionnaire {
  sheet?: string;
  question_count: number;
  questions: QuestionnaireItem[];
  sample_size_detection?: {
    status: "consistent" | "variable" | "missing";
    detected_value: number | null;
    totals: number[];
    questions_with_total: number;
    questions_without_total: number;
  };
}

export async function parseQuestionnaire(
  questionnaireXlsxBase64: string,
): Promise<ParsedQuestionnaire> {
  const baseUrl = requireEnv("CONTENT_SERVICE_URL");
  const res = await fetch(`${baseUrl}/parse-questionnaire`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ questionnaire_xlsx_base64: questionnaireXlsxBase64 }),
  });
  const data = (await res.json()) as {
    data?: { questionnaire: ParsedQuestionnaire };
    error?: { code: string; message: string; details?: unknown[] };
  };
  if (!res.ok || !data.data) {
    throw new ContentServiceError(
      data.error?.code || "SOURCE_PARSE_FAILED",
      data.error?.message || "问卷解析失败",
      data.error?.details || [],
    );
  }
  return data.data.questionnaire;
}
