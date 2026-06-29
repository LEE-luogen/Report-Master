import { requireEnv } from "@/server/env";

export interface TemplateScanPayload {
  template_docx_base64: string;
  template_type?: string;
}

export interface TemplateScanResult {
  contract_version: string;
  template_type: string;
  placeholders: Array<{
    key: string;
    type: string;
    occurrences: number;
    required?: boolean;
    binding_path?: string;
  }>;
}

export async function scanTemplate(
  payload: TemplateScanPayload,
): Promise<TemplateScanResult> {
  const baseUrl = requireEnv("TEMPLATE_SERVICE_URL");
  const res = await fetch(`${baseUrl}/scan`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = (await res.json()) as {
    data?: TemplateScanResult;
    error?: { code: string; message: string; details?: unknown[] };
    request_id?: string;
  };
  if (!res.ok || !data.data) {
    throw new TemplateServiceError(
      data.error?.code || "TEMPLATE_SCAN_FAILED",
      data.error?.message || "模板扫描失败",
      data.error?.details || [],
    );
  }
  return data.data;
}

export interface TemplateRenderPayload {
  structured_content: unknown;
  template_docx_base64: string;
  template_type: string;
}

export interface TemplateRenderResult {
  output_docx_base64: string;
}

export async function renderTemplate(
  payload: TemplateRenderPayload,
): Promise<TemplateRenderResult> {
  const baseUrl = requireEnv("TEMPLATE_SERVICE_URL");
  const res = await fetch(`${baseUrl}/render`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = (await res.json()) as {
    data?: TemplateRenderResult;
    error?: { code: string; message: string; details?: unknown[] };
    request_id?: string;
  };
  if (!res.ok || !data.data) {
    throw new TemplateServiceError(
      data.error?.code || "TEMPLATE_RENDER_FAILED",
      data.error?.message || "模板渲染失败",
      data.error?.details || [],
    );
  }
  return data.data;
}

export class TemplateServiceError extends Error {
  constructor(
    public readonly code: string,
    message: string,
    public readonly details: unknown[] = [],
  ) {
    super(message);
    this.name = "TemplateServiceError";
  }
}
