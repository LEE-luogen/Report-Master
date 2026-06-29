import { randomUUID } from "crypto";

export function newRequestId(): string {
  return `req_${randomUUID().replaceAll("-", "").slice(0, 16)}`;
}

export function ok(data: unknown, requestId: string) {
  return Response.json({ data, request_id: requestId });
}

export function fail(params: {
  status: number;
  code: string;
  message: string;
  requestId: string;
  details?: unknown[];
}) {
  return Response.json(
    {
      error: {
        code: params.code,
        message: params.message,
        details: params.details ?? [],
      },
      request_id: params.requestId,
    },
    { status: params.status },
  );
}
