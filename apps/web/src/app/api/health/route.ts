import { newRequestId, ok } from "@/server/http";

export async function GET() {
  const requestId = newRequestId();
  return ok({ status: "ok", service: "web-api" }, requestId);
}
