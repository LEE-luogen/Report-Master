/**
 * Preview Builder 注册机制。
 *
 * 通用 Workbench 预览不再硬编码任何业务 Profile。每个 Profile 注册一个
 * Preview Builder：
 *
 *   - finalFromContent(content):  把已完成任务的 structured content / envelope
 *     转换为 PreviewBlock（终态预览）。
 *   - draftFromJson(draft):       把生成中的 JSON 草稿转换为 PreviewBlock
 *     （运行中 / 失败保留的 partial 预览）。
 *
 * Builder 通过 ``profile_id + profile_version`` 选择，找不到精确版本时回退到
 * ``content_schema``，再回退到 profile_id。JSON 解析失败由调用方降级处理，
 * Builder 自身遇到结构异常时返回 null，让调用方产出可诊断的 degraded 预览。
 */
import {
  buildFinalPreview as buildFixJlkFinalPreview,
} from "./preview";
import type { PreviewBlock, WorkbenchPreview } from "./types";

export interface PreviewBuilderSelector {
  profileId?: string | null;
  profileVersion?: string | null;
  contentSchema?: string | null;
}

export interface PreviewBuilder {
  /** 从终态 structured content / envelope 构建最终预览；无法解析返回 null。 */
  finalFromContent(content: unknown): WorkbenchPreview | null;
  /** 从生成中的 JSON 草稿构建预览；无法解析返回 null。 */
  draftFromJson(
    draft: unknown,
    mode: "draft" | "partial",
  ): WorkbenchPreview | null;
}

interface AnyRec {
  [k: string]: unknown;
}

function asRecord(v: unknown): AnyRec | null {
  return v && typeof v === "object" && !Array.isArray(v) ? (v as AnyRec) : null;
}
function asString(v: unknown): string {
  return typeof v === "string" ? v : "";
}
function asArray(v: unknown): unknown[] {
  return Array.isArray(v) ? v : [];
}
function asNumber(v: unknown): number | null {
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

// ── Kangcai v2 Preview Builder ────────────────────────────────────────────
//
// 终态读取 envelope（root.content：overview/background/objectives/dimensions/
// summary）；运行中读取 JSON 草稿（report-content-input：overview/background/
// objectives/question_analysis/summary）。

function kangcaiBuildFromEnvelope(content: unknown): WorkbenchPreview | null {
  const root = asRecord(content);
  if (!root) return null;
  // envelope 顶层有 content，草稿没有；用它区分两种输入。
  const c = asRecord(root.content);
  if (!c) return null;

  const blocks: PreviewBlock[] = [];
  const outline: WorkbenchPreview["outline"] = [];
  const pushHeading = (id: string, text: string, level: 1 | 2 | 3 | 4) => {
    blocks.push({ type: "heading", id, level, text });
    outline.push({ id, text, level });
  };
  const pushParagraph = (id: string, text: string) => {
    const t = text.trim();
    if (t) blocks.push({ type: "paragraph", id, text: t });
  };

  // 报告标题 + 基本信息
  const meta = asRecord(c.report_meta) ?? asRecord(root.meta) ?? {};
  const themeRec = asRecord(c.theme) ?? {};
  const title =
    asString(meta.theme) || asString(themeRec.theme) || "江苏康彩患者问卷调研报告";
  pushHeading("section-title", title, 1);
  const infoBits = [
    asString(meta.region) ? `地区：${asString(meta.region)}` : "",
    asString(meta.product) ? `产品：${asString(meta.product)}` : "",
    asString(meta.survey_period) ? `调研期间：${asString(meta.survey_period)}` : "",
    asNumber(meta.valid_count) !== null ? `有效样本：${asNumber(meta.valid_count)}` : "",
    asString(meta.service_provider) ? `服务提供方：${asString(meta.service_provider)}` : "",
  ].filter(Boolean);
  if (infoBits.length) pushParagraph("paragraph-survey-info", infoBits.join("　"));

  // 概述 / 前言
  const overview = asString(c.overview);
  if (overview) {
    pushHeading("section-overview", "概述", 2);
    pushParagraph("paragraph-overview-0", overview);
  }

  // 项目背景
  const background = asArray(c.background);
  if (background.length) {
    pushHeading("section-background", "项目背景", 2);
    background.forEach((p, i) => pushParagraph(`paragraph-background-${i}`, asString(p)));
  }

  // 调研目标
  const objectives = asArray(c.objectives);
  if (objectives.length) {
    pushHeading("section-objectives", "调研目标", 2);
    objectives.forEach((p, i) => pushParagraph(`paragraph-objectives-${i}`, asString(p)));
  }

  // 维度章节
  const dimensions = asArray(c.dimensions);
  if (dimensions.length) {
    pushHeading("section-result-analysis", "问卷结果分析", 2);
    dimensions.forEach((dimRaw, dimIdx) => {
      const dim = asRecord(dimRaw);
      if (!dim) return;
      const sectionNumber = `4.${dimIdx + 1}`;
      const dimAnchor = `section-${sectionNumber}`;
      pushHeading(
        dimAnchor,
        `${sectionNumber} ${asString(dim.dimension_name) || "维度"}`,
        3,
      );
      const dimIntro = asString(dim.intro);
      if (dimIntro) pushParagraph(`paragraph-${sectionNumber}-intro`, dimIntro);
      asArray(dim.questions).forEach((qRaw, qIdx) => {
        const q = asRecord(qRaw);
        if (!q) return;
        const qref = asString(q.ref);
        const subtitle = asString(q.analysis_title) || asString(q.question_text);
        const subAnchor = qref ? `question-${qref}` : `paragraph-${sectionNumber}-${qIdx}`;
        pushHeading(subAnchor, subtitle || qref || "题目", 4);
        const qtext = asString(q.question_text);
        if (qtext) pushParagraph(`paragraph-${sectionNumber}-${qIdx}-q`, qtext);
        const intro = asString(q.intro);
        if (intro) pushParagraph(`paragraph-${sectionNumber}-${qIdx}-intro`, intro);
        // 数据表：table_header + rows[{category,criteria,count,pct}]
        const header = asArray(q.table_header).map(asString);
        const rows = asArray(q.rows)
          .map((rowRaw) => {
            const row = asRecord(rowRaw);
            if (!row) return null;
            const count = asNumber(row.count);
            return [
              asString(row.category),
              asString(row.criteria),
              count !== null ? count : asString(row.count),
              asString(row.pct),
            ] as Array<string | number>;
          })
          .filter((r): r is Array<string | number> => r !== null);
        if (header.length > 0 && rows.length > 0) {
          blocks.push({
            type: "table",
            id: `table-${sectionNumber}-${qIdx}`,
            columns: header,
            rows,
          });
        }
        // 分析内容（insights）
        asArray(q.insights).forEach((ins, insIdx) => {
          pushParagraph(`paragraph-${sectionNumber}-${qIdx}-${insIdx}`, asString(ins));
        });
      });
    });
  }

  // 总结与建议
  const summary = asRecord(c.summary);
  if (summary) {
    pushHeading("section-summary", "调研结果", 2);
    const overall = asString(summary.overall);
    if (overall) {
      pushHeading("section-5.1", "5.1 总体评价", 3);
      pushParagraph("paragraph-5.1-0", overall);
    }
    const renderTitledList = (
      items: unknown[],
      sectionId: string,
      title: string,
      bodyKey: "body" | "actions",
    ) => {
      if (!items.length) return;
      pushHeading(`section-${sectionId}`, `${sectionId} ${title}`, 3);
      items.forEach((itRaw, i) => {
        const it = asRecord(itRaw);
        if (!it) return;
        const t = asString(it.title);
        if (bodyKey === "actions") {
          const actions = asArray(it.actions).map(asString).filter(Boolean);
          pushParagraph(
            `paragraph-${sectionId}-${i}`,
            [t, actions.join("；")].filter(Boolean).join("："),
          );
        } else {
          pushParagraph(
            `paragraph-${sectionId}-${i}`,
            [t, asString(it.body)].filter(Boolean).join("："),
          );
        }
      });
    };
    renderTitledList(asArray(summary.strengths), "5.2", "主要优势", "body");
    renderTitledList(asArray(summary.gaps), "5.3", "待改进点", "body");
    renderTitledList(asArray(summary.recommendations), "5.4", "建议", "actions");
    renderTitledList(asArray(summary.outlook), "5.5", "展望", "body");
  }

  if (blocks.length === 0) return null;
  return {
    mode: "final",
    blocks,
    draftMarkdown: null,
    draftFormat: null,
    outline,
    notice: "内容预览，最终排版以 Word 文件为准",
  };
}

function kangcaiBuildFromJsonDraft(
  draft: unknown,
  mode: "draft" | "partial",
): WorkbenchPreview | null {
  const root = asRecord(draft);
  if (!root) return null;
  // 草稿没有 envelope 的 content 包裹；必须含 question_analysis 才认为是 v2 草稿。
  const qa = asRecord(root.question_analysis);
  const hasDraftShape =
    qa !== null ||
    typeof root.overview === "string" ||
    Array.isArray(root.background);
  if (!hasDraftShape) return null;

  const blocks: PreviewBlock[] = [];
  const outline: WorkbenchPreview["outline"] = [];
  const pushHeading = (id: string, text: string, level: 1 | 2 | 3 | 4) => {
    blocks.push({ type: "heading", id, level, text });
    outline.push({ id, text, level });
  };
  const pushParagraph = (id: string, text: string) => {
    const t = text.trim();
    if (t) blocks.push({ type: "paragraph", id, text: t });
  };

  const meta = asRecord(root.meta) ?? {};
  const title = asString(meta.theme) || "江苏康彩患者问卷调研报告（草稿）";
  pushHeading("section-title", title, 1);

  const overview = asString(root.overview);
  if (overview) {
    pushHeading("section-overview", "概述", 2);
    pushParagraph("paragraph-overview-0", overview);
  }
  const background = asArray(root.background);
  if (background.length) {
    pushHeading("section-background", "项目背景", 2);
    background.forEach((p, i) => pushParagraph(`paragraph-background-${i}`, asString(p)));
  }
  const objectives = asArray(root.objectives);
  if (objectives.length) {
    pushHeading("section-objectives", "调研目标", 2);
    objectives.forEach((p, i) => pushParagraph(`paragraph-objectives-${i}`, asString(p)));
  }
  if (qa) {
    pushHeading("section-result-analysis", "问卷结果分析（草稿）", 2);
    Object.keys(qa)
      .sort()
      .forEach((qref) => {
        const item = asRecord(qa[qref]);
        if (!item) return;
        pushHeading(`question-${qref}`, qref, 4);
        const intro = asString(item.intro);
        if (intro) pushParagraph(`paragraph-${qref}-intro`, intro);
        asArray(item.insights).forEach((ins, i) =>
          pushParagraph(`paragraph-${qref}-${i}`, asString(ins)),
        );
      });
  }
  const summary = asRecord(root.summary);
  if (summary) {
    pushHeading("section-summary", "调研结果（草稿）", 2);
    const overall = asString(summary.overall);
    if (overall) pushParagraph("paragraph-summary-overall", overall);
  }

  if (blocks.length <= 1) return null; // 只有标题，视为不可用
  return {
    mode,
    blocks,
    draftMarkdown: null,
    draftFormat: "json",
    outline,
    notice:
      mode === "partial"
        ? "以下为生成失败前已收到的部分草稿，最终内容以 Word 文件为准"
        : "AI 草稿生成中，最终内容以 Word 文件为准",
  };
}

const kangcaiV2Builder: PreviewBuilder = {
  finalFromContent: kangcaiBuildFromEnvelope,
  draftFromJson: kangcaiBuildFromJsonDraft,
};

// ── Fix-JLK Preview Builder（root.sections 结构）────────────────────────────
const fixJlkBuilder: PreviewBuilder = {
  finalFromContent(content) {
    const preview = buildFixJlkFinalPreview(content);
    return preview.mode === "final" ? preview : null;
  },
  // Fix-JLK 草稿是 markdown，不走 JSON builder。
  draftFromJson() {
    return null;
  },
};

// ── Registry ───────────────────────────────────────────────────────────────
const BY_PROFILE_VERSION: Record<string, PreviewBuilder> = {
  "jiangsu-kangcai-patient-questionnaire@2.0.0": kangcaiV2Builder,
  "fix-jlk-patient-questionnaire@1.0.0": fixJlkBuilder,
};
const BY_CONTENT_SCHEMA: Record<string, PreviewBuilder> = {
  "jiangsu-kangcai-content-v2": kangcaiV2Builder,
  "fix-jlk-content-v1": fixJlkBuilder,
};
const BY_PROFILE: Record<string, PreviewBuilder> = {
  "jiangsu-kangcai-patient-questionnaire": kangcaiV2Builder,
  "fix-jlk-patient-questionnaire": fixJlkBuilder,
};

/**
 * 选择 Preview Builder：profile_id+version → content_schema → profile_id。
 * 找不到时返回 null，调用方回退到通用（Fix-JLK root.sections / markdown）逻辑。
 */
export function selectPreviewBuilder(
  selector: PreviewBuilderSelector,
): PreviewBuilder | null {
  const { profileId, profileVersion, contentSchema } = selector;
  if (profileId && profileVersion) {
    const b = BY_PROFILE_VERSION[`${profileId}@${profileVersion}`];
    if (b) return b;
  }
  if (contentSchema) {
    const b = BY_CONTENT_SCHEMA[contentSchema];
    if (b) return b;
  }
  if (profileId) {
    const b = BY_PROFILE[profileId];
    if (b) return b;
  }
  return null;
}
