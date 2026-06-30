/**
 * structured_content.v1.json → 稳定 PreviewBlock 转换。
 *
 * 设计要点：
 *  - 锚点 ID 保持稳定：section-preface / section-project-background /
 *    section-4.x / question-q01 / paragraph-4.1-0-0 / section-5.1 等；
 *  - 不渲染 Word 页眉、字体、分页或图表，只输出可读结构；
 *  - 失败保护：缺字段就返回空预览，不抛异常；
 *  - 同时提供一个简单的 Markdown 渲染器，用于生成中的草稿展示。
 */
import type { PreviewBlock, WorkbenchPreview } from "./types";

interface AnyRec {
  [k: string]: unknown;
}

function asRecord(v: unknown): AnyRec | null {
  return v && typeof v === "object" ? (v as AnyRec) : null;
}

function asString(v: unknown): string {
  return typeof v === "string" ? v : "";
}

function asNumber(v: unknown): number | null {
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

/**
 * 从 structured_content.v1.json 构建最终预览。
 *
 * 当结构不完整时回退为空预览。返回值的 blocks 顺序代表渲染顺序。
 */
export function buildFinalPreview(content: unknown): WorkbenchPreview {
  const root = asRecord(content);
  if (!root) return emptyPreview("内容预览，最终排版以 Word 文件为准");

  const sections = asRecord(root.sections);
  if (!sections) return emptyPreview("内容预览，最终排版以 Word 文件为准");

  const blocks: PreviewBlock[] = [];
  const outline: WorkbenchPreview["outline"] = [];

  function pushHeading(
    id: string,
    text: string,
    level: 1 | 2 | 3 | 4,
  ): void {
    blocks.push({ type: "heading", id, level, text });
    outline.push({ id, text, level });
  }
  function pushParagraph(id: string, text: string): void {
    const t = text.trim();
    if (!t) return;
    blocks.push({ type: "paragraph", id, text: t });
  }
  function pushTable(
    id: string,
    columns: string[],
    rows: Array<Array<string | number>>,
  ): void {
    blocks.push({ type: "table", id, columns, rows });
  }

  // 1. 前言
  const preface = asRecord(sections.preface);
  if (preface && Array.isArray(preface.content)) {
    pushHeading("section-preface", "前言", 2);
    (preface.content as unknown[]).forEach((p, i) => {
      pushParagraph(`paragraph-preface-${i}`, asString(p));
    });
  }

  // 2. 项目背景
  const project = asRecord(sections.project_background);
  if (project && Array.isArray(project.content)) {
    pushHeading("section-project-background", "项目背景", 2);
    (project.content as unknown[]).forEach((p, i) => {
      pushParagraph(`paragraph-project-background-${i}`, asString(p));
    });
  }

  // 3. 问卷结果分析
  const result = asRecord(sections.result_analysis);
  if (result) {
    pushHeading("section-result-analysis", "问卷结果分析", 2);
    const intro = asString(result.intro);
    if (intro) {
      pushParagraph("paragraph-result-analysis-intro", intro);
    }
    const dims = Array.isArray(result.dimensions)
      ? (result.dimensions as unknown[])
      : [];
    dims.forEach((dimRaw, dimIdx) => {
      const dim = asRecord(dimRaw);
      if (!dim) return;
      const sectionNumber = asString(dim.section_number) || `4.${dimIdx + 1}`;
      const dimAnchor = `section-${sectionNumber}`;
      pushHeading(
        dimAnchor,
        `${sectionNumber} ${asString(dim.title) || "维度"}`,
        3,
      );
      const dimIntro = asString(dim.intro);
      if (dimIntro) {
        pushParagraph(
          `paragraph-${sectionNumber}-intro`,
          dimIntro,
        );
      }
      const items = Array.isArray(dim.items) ? (dim.items as unknown[]) : [];
      items.forEach((itemRaw, itemIdx) => {
        const item = asRecord(itemRaw);
        if (!item) return;
        const qref = asString(item.question_ref);
        const subtitle = asString(item.subtitle);
        const subAnchor = qref ? `question-${qref}` : `paragraph-${sectionNumber}-${itemIdx}`;
        pushHeading(subAnchor, subtitle || qref || "题目", 4);
        const question = asString(item.question);
        if (question) {
          pushParagraph(`paragraph-${sectionNumber}-${itemIdx}-q`, question);
        }
        const table = asRecord(item.table);
        if (table) {
          const cols = Array.isArray(table.columns)
            ? (table.columns as unknown[]).map(asString)
            : [];
          const rows = Array.isArray(table.rows)
            ? (table.rows as unknown[]).map((row) => {
                if (!Array.isArray(row)) return [];
                return (row as unknown[]).map((cell): string | number => {
                  const n = asNumber(cell);
                  if (n !== null) return n;
                  return asString(cell);
                });
              })
            : [];
          if (cols.length > 0 && rows.length > 0) {
            pushTable(
              `table-${sectionNumber}-${itemIdx}`,
              cols,
              rows,
            );
          }
        }
        const analysis = asString(item.analysis);
        if (analysis) {
          pushParagraph(
            `paragraph-${sectionNumber}-${itemIdx}-0`,
            analysis,
          );
        }
      });
    });
  }

  // 4. 调研结果
  const summary = asRecord(sections.summary);
  if (summary) {
    pushHeading("section-summary", "调研结果", 2);

    const keyAnalysis = Array.isArray(summary.key_issue_analysis)
      ? (summary.key_issue_analysis as unknown[])
      : [];
    if (keyAnalysis.length > 0) {
      pushHeading("section-5.1", "5.1 问卷重点问题分析", 3);
      keyAnalysis.forEach((p, i) => {
        pushParagraph(`paragraph-5.1-${i}`, asString(p));
      });
    }

    const overall = Array.isArray(summary.overall_analysis)
      ? (summary.overall_analysis as unknown[])
      : [];
    if (overall.length > 0) {
      pushHeading("section-5.2", "5.2 调研结果总结", 3);
      overall.forEach((p, i) => {
        pushParagraph(`paragraph-5.2-${i}`, asString(p));
      });
    }

    const recs = Array.isArray(summary.recommendations)
      ? (summary.recommendations as unknown[])
      : [];
    if (recs.length > 0) {
      pushHeading("section-5.3", "5.3 建议", 3);
      recs.forEach((p, i) => {
        pushParagraph(`paragraph-5.3-${i}`, asString(p));
      });
    }
  }

  return {
    mode: "final",
    blocks,
    draftMarkdown: null,
    draftFormat: null,
    outline,
    notice: "内容预览，最终排版以 Word 文件为准",
  };
}

export function emptyPreview(notice: string): WorkbenchPreview {
  return {
    mode: "empty",
    blocks: [],
    draftMarkdown: null,
    draftFormat: null,
    outline: [],
    notice,
  };
}

/**
 * 可诊断的降级预览：JSON 解析失败或结构不符合预期时返回，
 * 绝不静默显示空报告。mode=degraded 让前端能区分「尚未开始」与
 * 「读到了内容但无法解析」。
 */
export function degradedPreview(notice: string): WorkbenchPreview {
  return {
    mode: "degraded",
    blocks: [],
    draftMarkdown: null,
    draftFormat: null,
    outline: [],
    notice,
  };
}

/**
 * 把生成中的 Markdown 草稿转换为最小化的 PreviewBlock 序列。
 *
 * - 仅识别 #、##、###、#### 标题与普通段落；
 * - 忽略 YAML front matter；
 * - 表格 / 列表保持为原始段落文本，让客户端用 <pre> 之类的方式呈现。
 *   这里不做更复杂的解析，因为草稿尚未稳定。
 */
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
      draftFormat: "markdown",
      outline,
      notice:
        mode === "partial"
          ? "以下为生成失败前已收到的部分草稿，最终内容以 Word 文件为准"
          : "AI 草稿生成中，最终内容以 Word 文件为准",
    };
  }
  // 去掉 YAML front matter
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
    blocks.push({
      type: "paragraph",
      id: `draft-p-${pCounter++}`,
      text,
    });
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
    draftFormat: "markdown",
    outline,
    notice:
      mode === "partial"
        ? "以下为生成失败前已收到的部分草稿，最终内容以 Word 文件为准"
        : "AI 草稿生成中，最终内容以 Word 文件为准",
  };
}

/**
 * 把 Worker 写入的 reviewIssue payload 转换为锚点 ID。
 * 优先级：paragraph_id > question_ref > section_number。
 */
export function resolveReviewAnchor(input: {
  paragraphId: string | null;
  questionRef: string | null;
  sectionNumber: string | null;
}, blockIds: Set<string>): string | null {
  if (input.paragraphId) {
    // paragraphId 已经按 paragraph-4.1-0-0 形式写入
    if (blockIds.has(input.paragraphId)) return input.paragraphId;
  }
  if (input.questionRef) {
    const id = `question-${input.questionRef}`;
    if (blockIds.has(id)) return id;
  }
  if (input.sectionNumber) {
    const id = `section-${input.sectionNumber}`;
    if (blockIds.has(id)) return id;
  }
  return null;
}
