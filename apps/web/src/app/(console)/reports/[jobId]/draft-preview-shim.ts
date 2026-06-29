"use client";

/**
 * 草稿预览（客户端版本）。
 *
 * 与 server/report-workspace/preview.ts 的 buildDraftPreview 保持完全一致逻辑，
 * 这里复制到客户端是为了避免在 client component 中拉入 server-only 文件。
 */
import type { PreviewBlock, WorkbenchPreview } from "@/server/report-workspace/types";

export function buildDraftPreview(
  markdown: string,
  mode: "draft" | "partial",
): WorkbenchPreview {
  const blocks: PreviewBlock[] = [];
  const outline: WorkbenchPreview["outline"] = [];
  if (!markdown) {
    return {
      mode,
      blocks,
      draftMarkdown: markdown,
      outline,
      notice:
        mode === "partial"
          ? "以下为生成失败前已收到的部分草稿，最终内容以 Word 文件为准"
          : "AI 草稿生成中，最终内容以 Word 文件为准",
    };
  }
  let body = markdown;
  if (body.startsWith("---")) {
    const end = body.indexOf("\n---", 3);
    if (end >= 0) {
      body = body.slice(end + 4).replace(/^\s+/, "");
    }
  }
  const lines = body.split(/\r?\n/);
  let paragraphBuffer: string[] = [];
  let pCounter = 0;
  function flush() {
    if (paragraphBuffer.length === 0) return;
    const text = paragraphBuffer.join("\n").trim();
    paragraphBuffer = [];
    if (!text) return;
    blocks.push({ type: "paragraph", id: `draft-p-${pCounter++}`, text });
  }
  let hCounter = 0;
  for (const raw of lines) {
    const line = raw.trimEnd();
    const headingMatch = /^(#{1,4})\s+(.+)$/.exec(line);
    if (headingMatch) {
      flush();
      const level = headingMatch[1].length as 1 | 2 | 3 | 4;
      const text = headingMatch[2].trim();
      const id = `draft-h-${hCounter++}`;
      blocks.push({ type: "heading", id, level, text });
      outline.push({ id, text, level });
      continue;
    }
    if (line.trim() === "") {
      flush();
      continue;
    }
    paragraphBuffer.push(line);
  }
  flush();
  return {
    mode,
    blocks,
    draftMarkdown: markdown,
    outline,
    notice:
      mode === "partial"
        ? "以下为生成失败前已收到的部分草稿，最终内容以 Word 文件为准"
        : "AI 草稿生成中，最终内容以 Word 文件为准",
  };
}
