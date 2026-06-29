import { mkdir, readFile, rm, writeFile } from "fs/promises";
import { dirname, join } from "path";

import { requireEnv } from "@/server/env";

export interface StoredArtifact {
  url: string;
  mime: string;
  size: number;
}

export function getStorageRoot(): string {
  return requireEnv("STORAGE_ROOT");
}

export async function saveArtifact(
  jobId: string,
  phase: string,
  filename: string,
  buffer: Buffer,
): Promise<StoredArtifact> {
  const root = getStorageRoot();
  const dir = join(root, "jobs", jobId, phase);
  await mkdir(dir, { recursive: true });
  const path = join(dir, filename);
  await writeFile(path, buffer);
  return {
    url: `file://${path}`,
    mime: guessMime(filename),
    size: buffer.length,
  };
}

export async function readArtifact(pathOrUrl: string): Promise<Buffer> {
  const path = pathOrUrl.startsWith("file://")
    ? pathOrUrl.slice("file://".length)
    : pathOrUrl;
  return readFile(path);
}

/**
 * 物理删除任务目录 `STORAGE_ROOT/jobs/{jobId}`。
 *
 * 行为约定（与方案保持一致）：
 *   - 目录不存在时按删除成功处理；
 *   - 其它错误抛出，由调用方决定是否回滚软删除标记；
 *   - 仅删除该任务自己的目录，不会触碰共享的数据源 / 模板等。
 */
export async function deleteJobDirectory(jobId: string): Promise<void> {
  if (!jobId || jobId.includes("/") || jobId.includes("..") || jobId.includes("\\")) {
    throw new Error(`Invalid jobId for deletion: ${jobId}`);
  }
  const root = getStorageRoot();
  const dir = join(root, "jobs", jobId);
  await rm(dir, { recursive: true, force: true });
}

function guessMime(filename: string): string {
  if (filename.endsWith(".docx")) return "application/vnd.openxmlformats-officedocument.wordprocessingml.document";
  if (filename.endsWith(".json")) return "application/json";
  if (filename.endsWith(".xlsx")) return "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
  return "application/octet-stream";
}
