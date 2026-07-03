/**
 * Preview Builder 注册机制。
 *
 * 通用 Workbench 预览不再硬编码任何业务 Profile。每个 Profile 注册一个
 * Preview Builder：
 *
 *   - finalFromContent(content):  把已完成任务的 structured content / envelope
 *     转换为 PreviewBlock（终态预览）。
 *   - draftFromJson(draft):       把已校验 JSON 草稿转换为 PreviewBlock。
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
  /** 从已校验 JSON 草稿构建预览；无法解析返回 null。 */
  draftFromJson(
    draft: unknown,
    mode: "draft" | "partial",
  ): WorkbenchPreview | null;
}

interface AnyRec {
  [k: string]: unknown;
}

const KANGCAI_TOP_LEVEL_SECTIONS = [
  "报告概述",
  "调研基本信息",
  "样本统计与关键分析",
  "总结",
] as const;
const KANGCAI_SUMMARY_SECTIONS = [
  "总体评价",
  "核心优势",
  "存在不足",
  "针对性建议",
  "未来展望",
] as const;

export const kangcaiPresentationContract = {
  topLevelSections: [...KANGCAI_TOP_LEVEL_SECTIONS],
  summarySections: [...KANGCAI_SUMMARY_SECTIONS],
};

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

function createPreview(mode: "draft" | "partial" | "final") {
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
  return { blocks, outline, pushHeading, pushParagraph, mode };
}

function validateKangcaiDraftShape(root: AnyRec): boolean {
  const top = Object.keys(root).sort();
  const allowed = [
    "background",
    "meta",
    "objectives",
    "overview",
    "question_analysis",
    "summary",
  ];
  if (top.length !== allowed.length || top.some((k, i) => k !== allowed[i])) {
    return false;
  }
  const qa = asRecord(root.question_analysis);
  const summary = asRecord(root.summary);
  if (!asRecord(root.meta) || typeof root.overview !== "string") return false;
  if (!Array.isArray(root.background) || !Array.isArray(root.objectives)) return false;
  if (!qa || !summary) return false;
  for (const itemRaw of Object.values(qa)) {
    const item = asRecord(itemRaw);
    if (!item) return false;
    if (typeof item.intro !== "string") return false;
    if (!Array.isArray(item.category_labels) || !Array.isArray(item.insights)) return false;
  }
  return (
    typeof summary.overall === "string" &&
    Array.isArray(summary.strengths) &&
    Array.isArray(summary.gaps) &&
    Array.isArray(summary.recommendations) &&
    Array.isArray(summary.outlook)
  );
}

// ── Kangcai v2 Preview Builder ────────────────────────────────────────────
function kangcaiBuildFromEnvelope(content: unknown): WorkbenchPreview | null {
  const root = asRecord(content);
  if (!root) return null;
  const c = asRecord(root.content);
  if (!c) return null;

  const { blocks, outline, pushHeading, pushParagraph } = createPreview("final");
  const meta = asRecord(c.report_meta) ?? asRecord(root.meta) ?? {};
  const themeRec = asRecord(c.theme) ?? {};
  const title =
    asString(meta.theme) || asString(themeRec.theme) || "江苏康彩患者问卷调研报告";
  pushHeading("section-title", title, 1);

  pushHeading("section-overview", "报告概述", 2);
  pushParagraph("paragraph-overview-0", asString(c.overview));

  pushHeading("section-basic-info", "调研基本信息", 2);
  asArray(c.background).forEach((p, i) =>
    pushParagraph(`paragraph-background-${i}`, asString(p)),
  );
  asArray(c.objectives).forEach((p, i) =>
    pushParagraph(`paragraph-objectives-${i}`, asString(p)),
  );
  const surveyInfo = asRecord(c.survey_info);
  if (surveyInfo) {
    const validCount = asNumber(surveyInfo.valid_count) ?? asNumber(meta.valid_count);
    const infoBits = [
      asString(surveyInfo.region) || asString(meta.region)
        ? `地区：${asString(surveyInfo.region) || asString(meta.region)}`
        : "",
      asString(surveyInfo.product) || asString(meta.product)
        ? `产品：${asString(surveyInfo.product) || asString(meta.product)}`
        : "",
      asString(surveyInfo.survey_period) || asString(meta.survey_period)
        ? `调研期间：${asString(surveyInfo.survey_period) || asString(meta.survey_period)}`
        : "",
      validCount !== null ? `有效样本：${validCount}` : "",
      asString(surveyInfo.service_provider) || asString(meta.service_provider)
        ? `服务商：${asString(surveyInfo.service_provider) || asString(meta.service_provider)}`
        : "",
    ].filter(Boolean);
    if (infoBits.length) pushParagraph("paragraph-survey-info", infoBits.join("　"));
  }

  pushHeading("section-sample-analysis", "样本统计与关键分析", 2);
  asArray(c.dimensions).forEach((dimRaw, dimIdx) => {
    const dim = asRecord(dimRaw);
    if (!dim) return;
    const sectionNumber = `4.${dimIdx + 1}`;
    pushHeading(
      `section-${sectionNumber}`,
      `${sectionNumber} ${asString(dim.dimension_name) || "维度"}`,
      3,
    );
    pushParagraph(`paragraph-${sectionNumber}-intro`, asString(dim.intro));
    asArray(dim.questions).forEach((qRaw, qIdx) => {
      const q = asRecord(qRaw);
      if (!q) return;
      const qref = asString(q.ref);
      const subtitle = asString(q.analysis_title) || asString(q.question_text);
      const subAnchor = qref ? `question-${qref}` : `paragraph-${sectionNumber}-${qIdx}`;
      pushHeading(subAnchor, subtitle || qref || "题目", 4);
      pushParagraph(`paragraph-${sectionNumber}-${qIdx}-q`, asString(q.question_text));
      pushParagraph(`paragraph-${sectionNumber}-${qIdx}-intro`, asString(q.intro));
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
      asArray(q.insights).forEach((ins, insIdx) => {
        pushParagraph(`paragraph-${sectionNumber}-${qIdx}-${insIdx}`, asString(ins));
      });
    });
  });

  const summary = asRecord(c.summary);
  pushHeading("section-summary", "总结", 2);
  if (summary) {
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
    renderTitledList(asArray(summary.strengths), "5.2", "核心优势", "body");
    renderTitledList(asArray(summary.gaps), "5.3", "存在不足", "body");
    renderTitledList(asArray(summary.recommendations), "5.4", "针对性建议", "actions");
    renderTitledList(asArray(summary.outlook), "5.5", "未来展望", "body");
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
  if (!root || !validateKangcaiDraftShape(root)) return null;
  const qa = asRecord(root.question_analysis)!;
  const summary = asRecord(root.summary)!;

  const { blocks, outline, pushHeading, pushParagraph } = createPreview(mode);
  const meta = asRecord(root.meta) ?? {};
  const title = asString(meta.theme) || "江苏康彩患者问卷调研报告（草稿）";
  pushHeading("section-title", title, 1);

  pushHeading("section-overview", "报告概述", 2);
  pushParagraph("paragraph-overview-0", asString(root.overview));

  pushHeading("section-basic-info", "调研基本信息", 2);
  asArray(root.background).forEach((p, i) =>
    pushParagraph(`paragraph-background-${i}`, asString(p)),
  );
  asArray(root.objectives).forEach((p, i) =>
    pushParagraph(`paragraph-objectives-${i}`, asString(p)),
  );
  const infoBits = [
    asString(meta.region) ? `地区：${asString(meta.region)}` : "",
    asString(meta.product) ? `产品：${asString(meta.product)}` : "",
    asString(meta.survey_period) ? `调研期间：${asString(meta.survey_period)}` : "",
    asNumber(meta.valid_count) !== null ? `有效样本：${asNumber(meta.valid_count)}` : "",
    asString(meta.service_provider) ? `服务商：${asString(meta.service_provider)}` : "",
  ].filter(Boolean);
  if (infoBits.length) pushParagraph("paragraph-survey-info", infoBits.join("　"));

  pushHeading("section-sample-analysis", "样本统计与关键分析", 2);
  Object.keys(qa)
    .sort()
    .forEach((qref) => {
      const item = asRecord(qa[qref]);
      if (!item) return;
      pushHeading(`question-${qref}`, qref, 4);
      pushParagraph(`paragraph-${qref}-intro`, asString(item.intro));
      asArray(item.insights).forEach((ins, i) =>
        pushParagraph(`paragraph-${qref}-${i}`, asString(ins)),
      );
    });

  pushHeading("section-summary", "总结", 2);
  const overall = asString(summary.overall);
  if (overall) {
    pushHeading("section-5.1", "5.1 总体评价", 3);
    pushParagraph("paragraph-5.1-0", overall);
  }
  const renderDraftList = (
    items: unknown[],
    sectionId: string,
    title: string,
    bodyKey: "body" | "actions",
  ) => {
    pushHeading(`section-${sectionId}`, `${sectionId} ${title}`, 3);
    items.forEach((itRaw, i) => {
      const it = asRecord(itRaw);
      if (!it) return;
      if (bodyKey === "actions") {
        pushParagraph(
          `paragraph-${sectionId}-${i}`,
          [asString(it.title), asArray(it.actions).map(asString).join("；")]
            .filter(Boolean)
            .join("："),
        );
      } else {
        pushParagraph(
          `paragraph-${sectionId}-${i}`,
          [asString(it.title), asString(it.body)].filter(Boolean).join("："),
        );
      }
    });
  };
  renderDraftList(asArray(summary.strengths), "5.2", "核心优势", "body");
  renderDraftList(asArray(summary.gaps), "5.3", "存在不足", "body");
  renderDraftList(asArray(summary.recommendations), "5.4", "针对性建议", "actions");
  renderDraftList(asArray(summary.outlook), "5.5", "未来展望", "body");

  if (blocks.length <= 1) return null;
  return {
    mode,
    blocks,
    draftMarkdown: null,
    draftFormat: "json",
    outline,
    notice:
      mode === "partial"
        ? "以下为已通过校验的 JSON 草稿预览，最终内容以 Word 文件为准"
        : "AI 草稿已通过结构校验，最终内容以 Word 文件为准",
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
  draftFromJson() {
    return null;
  },
};

// ── Registry ───────────────────────────────────────────────────────────────
const BY_PROFILE_VERSION: Record<string, PreviewBuilder> = {
  "jiangsu-kangcai-patient-questionnaire@2.0.0": kangcaiV2Builder,
  "fix-jlk-patient-questionnaire@1.0.0": fixJlkBuilder,
  // v2 envelope uses the same `root.sections` shape as v1, so the
  // existing builder can render v2 previews. v2 contract is enforced
  // upstream by fix-jlk-runtime (no disclaimer field, q\d+ guard).
  "fix-jlk-patient-questionnaire@2.0.0": fixJlkBuilder,
};
const BY_CONTENT_SCHEMA: Record<string, PreviewBuilder> = {
  "jiangsu-kangcai-content-v2": kangcaiV2Builder,
  "fix-jlk-content-v1": fixJlkBuilder,
  "fix-jlk-content-v2": fixJlkBuilder,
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
