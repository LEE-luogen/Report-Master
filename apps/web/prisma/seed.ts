import "dotenv/config";
import { PrismaClient } from "@prisma/client";
import { mkdir, copyFile, access, readFile, stat } from "fs/promises";
import { join, resolve } from "path";

const prisma = new PrismaClient();

const DEV_USER_ID = "dev-system-user";

// 默认模板源文件（template-service 内置）
const DEFAULT_TEMPLATE_SOURCE = resolve(
  __dirname,
  "../../template-service/templates/efficacy-report-template.docx",
);
const DEFAULT_TEMPLATE_ID = "tpl-efficacy-default";
const DEFAULT_TEMPLATE_VERSION_ID = "tplver-efficacy-default-v1";
const DEFAULT_TEMPLATE_VERSION_ID_V2 = "tplver-efficacy-default-v2";

const KANGCAI_TEMPLATE_SOURCE = resolve(
  __dirname,
  "../../template-service/templates/kangcai-v2/template.docx",
);
const KANGCAI_TEMPLATE_ID = "tpl-kangcai-v1";
const KANGCAI_TEMPLATE_VERSION_ID = "tplver-kangcai-v1";

const DIMENSION_LIBRARY_SOURCE = resolve(
  __dirname,
  "../../content-service/data/dimension_library.json",
);

type FixedThemeEntry = {
  theme_name: string;
  dimensions: Array<{
    name: string;
    subtopics: Array<{
      question_numbers?: number[];
      subtitle: string;
    }>;
  }>;
};

type DimensionLibrary = {
  themes: FixedThemeEntry[];
};

function getStorageRoot(): string {
  const root = process.env.STORAGE_ROOT;
  if (!root) {
    throw new Error("STORAGE_ROOT environment variable is required");
  }
  return root;
}

async function exists(path: string): Promise<boolean> {
  try {
    await access(path);
    return true;
  } catch {
    return false;
  }
}

function stableThemeId(themeName: string): string {
  const hash = Array.from(themeName).reduce((acc, char) => {
    return (Math.imul(acc, 31) + char.charCodeAt(0)) >>> 0;
  }, 0);
  return `theme-fixed-${hash.toString(16).padStart(8, "0")}`;
}

// 显式的「主题 → 品种」映射表，来源为线下 Excel《固定主题-维度-分析表》。
// 主题名必须与 dimension_library.json 中的 theme_name 完全一致。
// 不允许靠主题名字符串匹配判断归属，泛主题（如「品牌知名度调研-患者」）只能显式声明。
const THEME_PRODUCT_MAP: Record<string, string> = {
  // 心达康胶囊
  "心达康胶囊的患者依从性调研问卷": "prod-xindakang",
  "心达康胶囊-药品可及性与价格敏感度调查（患者）": "prod-xindakang",
  "（心达康胶囊）用于心血瘀阻型冠心病心绞痛患者调查问卷": "prod-xindakang",
  "心达康胶囊——药品认知度调研（患者问卷）": "prod-xindakang",

  // 奥扎格雷氨丁三醇注射用浓溶液
  "治疗急性血栓性脑梗死患者调查问卷": "prod-ozagrel",
  "品牌知名度调研-患者": "prod-ozagrel",
  "认知度调研问卷-患者": "prod-ozagrel",
  "药品可及性与价格敏感度调查": "prod-ozagrel",

  // 延诺林（补中益气口服液）
  "补中益气口服液的价格敏感度调研-患者": "prod-yannuolin",
  "补中益气口服液产品满意度调研-患者": "prod-yannuolin",
  "补中益气口服液-特定疾病领域调研（体倦乏力）-患者": "prod-yannuolin",
  "补中益气口服液的用药体验与疗效反馈调研问卷-患者": "prod-yannuolin",

  // 欣宝维乐（厄贝沙坦氢氯噻嗪片）
  "厄贝沙坦氢氯噻嗪片-价格敏感度调研-患者": "prod-xinbaoweile",
  "厄贝沙坦氢氯噻嗪片-疾病认知水平-患者": "prod-xinbaoweile",
  "厄贝沙坦氢氯噻嗪片对特定疾病领域的调研（原发性高血压）-患者": "prod-xinbaoweile",
  "厄贝沙坦氢氯噻嗪片用药体验与疗效反馈-患者调查问卷": "prod-xinbaoweile",
  "厄贝沙坦氢氯噻嗪片依从性与用药习惯的调研问卷-患者": "prod-xinbaoweile",

  // 洛索洛芬钠凝胶贴膏
  "洛索洛芬钠凝胶贴膏价格敏感度调研-患者": "prod-loxoprofen",
  "洛索洛芬钠凝胶贴膏的用药体验与疗效反馈调研问卷-患者": "prod-loxoprofen",
  "洛索洛芬钠凝胶贴膏疾病认知水平-患者": "prod-loxoprofen",
  "洛索洛芬钠凝胶贴膏合理用药调查-患者": "prod-loxoprofen",
  "洛索洛芬钠凝胶贴膏品牌知名度调研-患者": "prod-loxoprofen",
  "洛索洛芬钠凝胶贴膏依从性与用药习惯-患者": "prod-loxoprofen",
  "洛索洛芬钠凝胶贴膏产品满意度调研-患者": "prod-loxoprofen",

  // 壮骨止痛胶囊
  "壮骨止痛胶囊药品认知度调研（患者）": "prod-zhuanggu",
  "壮骨止痛胶囊-用药体验及症状改善效果调研-患者": "prod-zhuanggu",
  "壮骨止痛胶囊的可及性与价格敏感度调查": "prod-zhuanggu",
  "（壮骨止痛胶囊）原发性骨质疏松领域药品需求调查（患者）": "prod-zhuanggu",
};

async function loadDimensionLibrary(): Promise<DimensionLibrary> {
  const raw = await readFile(DIMENSION_LIBRARY_SOURCE, "utf-8");
  const data = JSON.parse(raw) as DimensionLibrary;
  if (!Array.isArray(data.themes) || data.themes.length === 0) {
    throw new Error(`Dimension library has no themes: ${DIMENSION_LIBRARY_SOURCE}`);
  }
  return data;
}

async function seedFixedThemes(): Promise<Map<string, string>> {
  const library = await loadDimensionLibrary();
  const themeIdByName = new Map<string, string>();

  await prisma.reportTheme.updateMany({
    where: { id: { in: ["theme-efficacy", "theme-adherence"] } },
    data: { status: "inactive" },
  });

  for (const theme of library.themes) {
    const id = stableThemeId(theme.theme_name);
    const productId = THEME_PRODUCT_MAP[theme.theme_name];
    if (!productId) {
      throw new Error(`固定主题未配置品种归属: ${theme.theme_name}`);
    }
    themeIdByName.set(theme.theme_name, id);
    await prisma.reportTheme.upsert({
      where: { id },
      update: {
        name: theme.theme_name,
        description: "固定主题维护表同步的问卷调研主题",
        dimensionSchema: { dimensions: theme.dimensions } as never,
        status: "active",
        productId,
      },
      create: {
        id,
        name: theme.theme_name,
        description: "固定主题维护表同步的问卷调研主题",
        dimensionSchema: { dimensions: theme.dimensions } as never,
        status: "active",
        productId,
      },
    });
  }

  console.log(
    `  Fixed themes: ${themeIdByName.size} from ${DIMENSION_LIBRARY_SOURCE}`,
  );
  return themeIdByName;
}

async function seedDefaultTemplate() {
  if (!(await exists(DEFAULT_TEMPLATE_SOURCE))) {
    console.warn(`  Default template source not found, skip: ${DEFAULT_TEMPLATE_SOURCE}`);
    return;
  }

  const existingTpl = await prisma.template.findUnique({
    where: { id: DEFAULT_TEMPLATE_ID },
  });
  const existingTplVer = await prisma.templateVersion.findUnique({
    where: { id: DEFAULT_TEMPLATE_VERSION_ID },
  });

  // 拷贝模板文件到 STORAGE_ROOT/templates/（即使模板已存在也要确保文件可用）
  const storageRoot = getStorageRoot();
  const targetDir = join(storageRoot, "templates");
  await mkdir(targetDir, { recursive: true });
  const targetPath = join(targetDir, `${DEFAULT_TEMPLATE_ID}-v1.docx`);
  if (!(await exists(targetPath)) && (await exists(DEFAULT_TEMPLATE_SOURCE))) {
    await copyFile(DEFAULT_TEMPLATE_SOURCE, targetPath);
  }

  // 调用 template-service /scan 拿到 24 个占位符
  const templateServiceUrl = process.env.TEMPLATE_SERVICE_URL;
  type ScanPlaceholder = {
    key: string;
    type: string;
    occurrences: number;
    binding_path?: string;
    required?: boolean;
    fallback_policy?: string;
    status?: string;
  };
  let scannedPlaceholders: ScanPlaceholder[] = [];
  let scanManifest: Record<string, unknown> | null = null;
  if (templateServiceUrl) {
    try {
      const res = await fetch(`${templateServiceUrl}/scan`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ template_id: "efficacy-v1", template_version: "1" }),
      });
      const data = (await res.json()) as { data?: { placeholders?: ScanPlaceholder[] } & Record<string, unknown> };
      if (res.ok && data.data?.placeholders) {
        scannedPlaceholders = data.data.placeholders;
        scanManifest = data.data;
        console.log(`  Scanned ${scannedPlaceholders.length} placeholders from template-service`);
      } else {
        console.warn(`  template-service /scan returned ${res.status}; placeholders left empty`);
      }
    } catch (err) {
      console.warn(`  template-service /scan unreachable, placeholders left empty: ${err instanceof Error ? err.message : err}`);
    }
  } else {
    console.warn(`  TEMPLATE_SERVICE_URL not set, skip placeholder scan`);
  }

  // Defensive capability for existing template — always use the latest known capability
  const defaultCapability = {
    template_id: "efficacy-v1",
    template_version: "1.0.0",
    accepts: {
      profile_id: "fix-jlk-patient-questionnaire",
      profile_version_range: ">=1.0.0,<2.0.0",
      content_schema: "fix-jlk-content-v1",
    },
    renderer_id: "fix-jlk-efficacy-docx-v1",
    required_fields: [
      "overview", "background", "objectives",
      "dimensions", "dimensions.questions.table",
      "dimensions.questions.insights",
      "summary.overall", "summary.strengths",
      "summary.gaps", "summary.recommendations",
      "summary.outlook", "key_issue_items", "attachments",
    ],
    required_content_paths: [
      "/content/overview", "/content/background", "/content/objectives",
      "/content/dimensions", "/content/summary",
    ],
    input_requirements: [
      {
        key: "key_issue_question_refs",
        type: "question_refs",
        required: true,
        min_items: 2,
        max_items: 2,
      },
    ],
    supported_chart_types: ["pie", "bar"],
    required_template_parts: [
      "cover_textboxes", "prototype_library", "dimension_repeat_anchor",
    ],
    description: "Fix-JLK 患者问卷报告模板；基于 efficacy-v1 渲染器",
  };

  // Template record — upsert so we can fill routing fields even when it already exists
  await prisma.template.upsert({
    where: { id: DEFAULT_TEMPLATE_ID },
    update: {
      name: "患者问卷报告默认模板",
      description: "系统内置的患者问卷报告模板，支持「用药体验与疗效反馈」「依从性与用药习惯」两类主题。",
      status: "published",
    },
    create: {
      id: DEFAULT_TEMPLATE_ID,
      name: "患者问卷报告默认模板",
      description: "系统内置的患者问卷报告模板，支持「用药体验与疗效反馈」「依从性与用药习惯」两类主题。",
      status: "published",
      createdById: DEV_USER_ID,
    },
  });

  // TemplateVersion record — upsert to fill routing fields on re-run
  await prisma.templateVersion.upsert({
    where: { id: DEFAULT_TEMPLATE_VERSION_ID },
    update: {
      status: "archived",
      fileUrl: `file://${targetPath}`,
      manifest: (scanManifest ?? {
        template_id: "efficacy-v1",
        template_type: "patient-questionnaire-report",
        source: "builtin",
      }) as never,
      placeholderSchema: {
        contract_version: "template-placeholder-v1",
        template_type: "patient-questionnaire-report",
        placeholders: scannedPlaceholders,
      } as never,
      // Fill routing fields on re-run
      profileId: "fix-jlk-patient-questionnaire",
      profileVersion: "1.0.0",
      contentSchema: "fix-jlk-content-v1",
      rendererId: "fix-jlk-efficacy-docx-v1",
      capability: defaultCapability as never,
    },
    create: {
      id: DEFAULT_TEMPLATE_VERSION_ID,
      templateId: DEFAULT_TEMPLATE_ID,
      version: 1,
      fileUrl: `file://${targetPath}`,
      status: "archived",
      preflightStatus: "passed",
      publishedAt: new Date(),
      manifest: (scanManifest ?? {
        template_id: "efficacy-v1",
        template_type: "patient-questionnaire-report",
        source: "builtin",
      }) as never,
      placeholderSchema: {
        contract_version: "template-placeholder-v1",
        template_type: "patient-questionnaire-report",
        placeholders: scannedPlaceholders,
      } as never,
      profileId: "fix-jlk-patient-questionnaire",
      profileVersion: "1.0.0",
      contentSchema: "fix-jlk-content-v1",
      rendererId: "fix-jlk-efficacy-docx-v1",
      capability: defaultCapability as never,
    },
  });

  // 将 currentVersion 指向 v1
  await prisma.template.update({
    where: { id: DEFAULT_TEMPLATE_ID },
    data: { currentVersionId: DEFAULT_TEMPLATE_VERSION_ID },
  });

  // ---------------------------------------------------------------------
  // v2 TemplateVersion: same template, breaking change to the contract
  // (disclaimer removed, q\d+ / 第N段 guards enforced, dimension labels
  // normalised). v2 lives as a sibling version of v1; v1 history is
  // preserved. The default registry in apps/web/report-contracts/
  // registry/profiles.json now points default_version to 2.0.0, so
  // new tasks will route to v2.
  // ---------------------------------------------------------------------

  const v2TemplatePath = resolve(
    __dirname,
    "../../template-service/templates/efficacy-v2/template.docx",
  );
  // Defensive: refuse to seed v2 if the docx is missing. The seed
  // would otherwise publish a TemplateVersion pointing at a file the
  // platform cannot render. AGENTS.md §3.2.7 forbids silent
  // skip-and-warn here.
  const v2Stat = await stat(v2TemplatePath).catch(() => null);
  if (!v2Stat || !v2Stat.isFile()) {
    throw new Error(
      `v2 template asset missing: ${v2TemplatePath}. ` +
        `Refusing to seed TemplateVersion ${DEFAULT_TEMPLATE_VERSION_ID_V2} ` +
        `without a real docx; the platform would never be able to render it.`,
    );
  }

  // Capability for v2 — key_issue_items stays at exactly 2 (per v1
  // contract; v2 doesn't relax it).
  const v2Capability = {
    template_id: "efficacy-v2",
    template_version: "2.0.0",
    accepts: {
      profile_id: "fix-jlk-patient-questionnaire",
      profile_version_range: ">=2.0.0,<3.0.0",
      content_schema: "fix-jlk-content-v2",
    },
    renderer_id: "fix-jlk-efficacy-docx-v2",
    required_fields: [
      "preface", "project_background", "result_analysis",
      "result_analysis.overview_charts", "result_analysis.dimensions",
      "summary.key_issue_items", "summary.key_issue_analysis",
      "summary.overall_analysis", "summary.recommendations",
    ],
    required_content_paths: [
      "/meta/report_title", "/meta/product", "/meta/region",
      "/sections/preface/content", "/sections/project_background/content",
      "/sections/result_analysis/intro", "/sections/result_analysis/dimensions",
      "/sections/summary/key_issue_items",
    ],
    input_requirements: [
      {
        key: "key_issue_question_refs",
        type: "question_refs",
        required: true,
        min_items: 2,
        max_items: 2,
      },
    ],
    supported_chart_types: ["pie", "bar"],
    required_template_parts: [
      "cover_textboxes", "prototype_library", "dimension_repeat_anchor",
    ],
    description: "Fix-JLK 患者问卷报告 v2 模板；v2 删除 disclaimer，强制 q\\d+ / 第N段 守卫，规范维度名称。",
  };

  await prisma.templateVersion.upsert({
    where: { id: DEFAULT_TEMPLATE_VERSION_ID_V2 },
    update: {
      status: "published",
      fileUrl: `file://${v2TemplatePath}`,
      manifest: {
        template_id: "efficacy-v2",
        template_type: "patient-questionnaire-report",
        source: "builtin",
        synced_from: null,
      } as never,
      placeholderSchema: {
        contract_version: "template-placeholder-v1",
        template_type: "patient-questionnaire-report",
        placeholders: [],
      } as never,
      profileId: "fix-jlk-patient-questionnaire",
      profileVersion: "2.0.0",
      contentSchema: "fix-jlk-content-v2",
      rendererId: "fix-jlk-efficacy-docx-v2",
      capability: v2Capability as never,
    },
    create: {
      id: DEFAULT_TEMPLATE_VERSION_ID_V2,
      templateId: DEFAULT_TEMPLATE_ID,
      version: 2,
      fileUrl: `file://${v2TemplatePath}`,
      status: "published",
      preflightStatus: "passed",
      publishedAt: new Date(),
      manifest: {
        template_id: "efficacy-v2",
        template_type: "patient-questionnaire-report",
        source: "builtin",
        synced_from: null,
      } as never,
      placeholderSchema: {
        contract_version: "template-placeholder-v1",
        template_type: "patient-questionnaire-report",
        placeholders: [],
      } as never,
      profileId: "fix-jlk-patient-questionnaire",
      profileVersion: "2.0.0",
      contentSchema: "fix-jlk-content-v2",
      rendererId: "fix-jlk-efficacy-docx-v2",
      capability: v2Capability as never,
    },
  });

  // v2 is the new default per apps/web/report-contracts/registry/
  // profiles.json. v1 history is preserved.
  await prisma.template.update({
    where: { id: DEFAULT_TEMPLATE_ID },
    data: { currentVersionId: DEFAULT_TEMPLATE_VERSION_ID_V2 },
  });

  // 写入 Placeholder 行（idempotent via upsert-like delete-then-create）
  if (scannedPlaceholders.length > 0) {
    // 先删除旧的占位符再写入，保证幂等
    await prisma.placeholder.deleteMany({
      where: { templateVersionId: DEFAULT_TEMPLATE_VERSION_ID },
    });
    for (const p of scannedPlaceholders) {
      await prisma.placeholder.create({
        data: {
          templateVersionId: DEFAULT_TEMPLATE_VERSION_ID,
          key: p.key,
          type: p.type,
          occurrences: p.occurrences ?? 1,
          required: p.required ?? false,
          bindingPath: p.binding_path ?? null,
          fallbackPolicy: p.fallback_policy ?? "fail",
        },
      });
    }
  }

  const actionLabel = existingTplVer ? "updated" : "created";
  console.log(`  Default template: ${DEFAULT_TEMPLATE_ID} (${actionLabel}, ${scannedPlaceholders.length} placeholders)`);
}

async function seedKangcaiTemplate() {
  if (!(await exists(KANGCAI_TEMPLATE_SOURCE))) {
    console.warn(`  Kangcai template source not found, skip: ${KANGCAI_TEMPLATE_SOURCE}`);
    return;
  }

  const existingTplVer = await prisma.templateVersion.findUnique({
    where: { id: KANGCAI_TEMPLATE_VERSION_ID },
  });

  // Copy template file to STORAGE_ROOT/templates/
  const storageRoot = getStorageRoot();
  const targetDir = join(storageRoot, "templates");
  await mkdir(targetDir, { recursive: true });
  const targetPath = join(targetDir, `${KANGCAI_TEMPLATE_ID}-v1.docx`);
  if (!(await exists(targetPath)) && (await exists(KANGCAI_TEMPLATE_SOURCE))) {
    await copyFile(KANGCAI_TEMPLATE_SOURCE, targetPath);
  }

  // Scan via template-service using the kangcai renderer
  const templateServiceUrl = process.env.TEMPLATE_SERVICE_URL;
  type ScanPlaceholder = {
    key: string;
    type: string;
    occurrences: number;
    binding_path?: string;
    required?: boolean;
    fallback_policy?: string;
  };
  let scannedPlaceholders: ScanPlaceholder[] = [];
  let scanManifest: Record<string, unknown> | null = null;
  if (templateServiceUrl) {
    try {
      const res = await fetch(`${templateServiceUrl}/scan`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ renderer_id: "kangcai-docx-v2", template_version: "2" }),
      });
      const data = (await res.json()) as { data?: { placeholders?: ScanPlaceholder[] } & Record<string, unknown> };
      if (res.ok && data.data?.placeholders) {
        scannedPlaceholders = data.data.placeholders;
        scanManifest = data.data;
        console.log(`  Scanned ${scannedPlaceholders.length} placeholders from Kangcai template`);
      } else {
        console.warn(`  template-service /scan for Kangcai returned ${res.status}; placeholders left empty`);
      }
    } catch (err) {
      console.warn(`  template-service /scan unreachable, Kangcai placeholders left empty: ${err instanceof Error ? err.message : err}`);
    }
  } else {
    console.warn(`  TEMPLATE_SERVICE_URL not set, skip Kangcai placeholder scan`);
  }

  const kangcaiCapability = {
    template_id: "kangcai-v2",
    template_version: "2.0.0",
    accepts: {
      profile_id: "jiangsu-kangcai-patient-questionnaire",
      profile_version_range: ">=2.0.0,<3.0.0",
      content_schema: "jiangsu-kangcai-content-v2",
    },
    renderer_id: "kangcai-docx-v2",
    required_fields: [
      "overview", "background", "objectives", "dimensions",
      "dimensions.questions.table", "dimensions.questions.insights",
      "summary.overall", "summary.strengths", "summary.gaps",
      "summary.recommendations", "summary.outlook",
    ],
    required_content_paths: [
      "/content/overview", "/content/background", "/content/objectives",
      "/content/dimensions", "/content/summary",
    ],
    input_requirements: [
      {
        key: "key_issue_question_refs",
        type: "question_refs",
        required: false,
        min_items: 0,
        max_items: 0,
      },
    ],
    supported_chart_types: [],
    required_template_parts: [
      "cover_textboxes", "prototype_library", "dimension_repeat_anchor",
    ],
    description: "江苏康彩患者问卷报告模板；使用原型块克隆渲染方式",
  };

  await prisma.template.upsert({
    where: { id: KANGCAI_TEMPLATE_ID },
    update: {
      name: "江苏康彩患者问卷报告模板",
      description: "江苏康彩患者问卷调研分析报告模板，不含重点问题与图表。",
      status: "published",
    },
    create: {
      id: KANGCAI_TEMPLATE_ID,
      name: "江苏康彩患者问卷报告模板",
      description: "江苏康彩患者问卷调研分析报告模板，不含重点问题与图表。",
      status: "published",
      createdById: DEV_USER_ID,
    },
  });

  await prisma.templateVersion.upsert({
    where: { id: KANGCAI_TEMPLATE_VERSION_ID },
    update: {
      fileUrl: `file://${targetPath}`,
      manifest: (scanManifest ?? {
        template_id: "kangcai-v2",
        template_type: "kangcai-patient-questionnaire",
        source: "builtin",
      }) as never,
      placeholderSchema: {
        contract_version: "template-placeholder-v1",
        template_type: "kangcai-patient-questionnaire",
        placeholders: scannedPlaceholders,
      } as never,
      profileId: "jiangsu-kangcai-patient-questionnaire",
      profileVersion: "2.0.0",
      contentSchema: "jiangsu-kangcai-content-v2",
      rendererId: "kangcai-docx-v2",
      capability: kangcaiCapability as never,
    },
    create: {
      id: KANGCAI_TEMPLATE_VERSION_ID,
      templateId: KANGCAI_TEMPLATE_ID,
      version: 1,
      fileUrl: `file://${targetPath}`,
      status: "published",
      preflightStatus: "passed",
      publishedAt: new Date(),
      manifest: (scanManifest ?? {
        template_id: "kangcai-v2",
        template_type: "kangcai-patient-questionnaire",
        source: "builtin",
      }) as never,
      placeholderSchema: {
        contract_version: "template-placeholder-v1",
        template_type: "kangcai-patient-questionnaire",
        placeholders: scannedPlaceholders,
      } as never,
      profileId: "jiangsu-kangcai-patient-questionnaire",
      profileVersion: "2.0.0",
      contentSchema: "jiangsu-kangcai-content-v2",
      rendererId: "kangcai-docx-v2",
      capability: kangcaiCapability as never,
    },
  });

  await prisma.template.update({
    where: { id: KANGCAI_TEMPLATE_ID },
    data: { currentVersionId: KANGCAI_TEMPLATE_VERSION_ID },
  });

  if (scannedPlaceholders.length > 0) {
    await prisma.placeholder.deleteMany({
      where: { templateVersionId: KANGCAI_TEMPLATE_VERSION_ID },
    });
    for (const p of scannedPlaceholders) {
      await prisma.placeholder.create({
        data: {
          templateVersionId: KANGCAI_TEMPLATE_VERSION_ID,
          key: p.key,
          type: p.type,
          occurrences: p.occurrences ?? 1,
          required: p.required ?? false,
          bindingPath: p.binding_path ?? null,
          fallbackPolicy: p.fallback_policy ?? "fail",
        },
      });
    }
  }

  const actionLabel = existingTplVer ? "updated" : "created";
  console.log(`  Kangcai template: ${KANGCAI_TEMPLATE_ID} (${actionLabel}, ${scannedPlaceholders.length} placeholders)`);
}

async function backfillMissingCapabilities() {
  // Any published template version that still lacks capability gets a safe
  // fallback so that the UI can display it. We infer the profile from the file
  // name; everything else defaults to the Fix-JLK capability.
  const published = await prisma.templateVersion.findMany({
    where: { status: "published" },
  });
  const versions = published.filter((v) => v.capability === null);

  if (versions.length === 0) return;

  const fixJlkCapability = {
    template_id: "efficacy-v1",
    template_version: "1.0.0",
    accepts: {
      profile_id: "fix-jlk-patient-questionnaire",
      profile_version_range: ">=1.0.0,<2.0.0",
      content_schema: "fix-jlk-content-v1",
    },
    renderer_id: "fix-jlk-efficacy-docx-v1",
    required_fields: [
      "overview", "background", "objectives",
      "dimensions", "dimensions.questions.table",
      "dimensions.questions.insights",
      "summary.overall", "summary.strengths",
      "summary.gaps", "summary.recommendations",
      "summary.outlook", "key_issue_items", "attachments",
    ],
    required_content_paths: [
      "/content/overview", "/content/background", "/content/objectives",
      "/content/dimensions", "/content/summary",
    ],
    input_requirements: [
      {
        key: "key_issue_question_refs",
        type: "question_refs",
        required: true,
        min_items: 2,
        max_items: 2,
      },
    ],
    supported_chart_types: ["pie", "bar"],
    required_template_parts: [
      "cover_textboxes", "prototype_library", "dimension_repeat_anchor",
    ],
    description: "Fix-JLK 患者问卷报告模板；基于 efficacy-v1 渲染器",
  };

  const kangcaiCapability = {
    template_id: "kangcai-v2",
    template_version: "2.0.0",
    accepts: {
      profile_id: "jiangsu-kangcai-patient-questionnaire",
      profile_version_range: ">=2.0.0,<3.0.0",
      content_schema: "jiangsu-kangcai-content-v2",
    },
    renderer_id: "kangcai-docx-v2",
    required_fields: [
      "overview", "background", "objectives", "dimensions",
      "dimensions.questions.table", "dimensions.questions.insights",
      "summary.overall", "summary.strengths", "summary.gaps",
      "summary.recommendations", "summary.outlook",
    ],
    required_content_paths: [
      "/content/overview", "/content/background", "/content/objectives",
      "/content/dimensions", "/content/summary",
    ],
    input_requirements: [
      {
        key: "key_issue_question_refs",
        type: "question_refs",
        required: false,
        min_items: 0,
        max_items: 0,
      },
    ],
    supported_chart_types: [],
    required_template_parts: [
      "cover_textboxes", "prototype_library", "dimension_repeat_anchor",
    ],
    description: "江苏康彩患者问卷报告模板；使用原型块克隆渲染方式",
  };

  for (const v of versions) {
    const isKangcai =
      v.fileUrl.toLowerCase().includes("kangcai") ||
      (v.manifest as Record<string, unknown> | null)?.template_id === "kangcai-v2";
    const cap = isKangcai ? kangcaiCapability : fixJlkCapability;
    await prisma.templateVersion.update({
      where: { id: v.id },
      data: {
        profileId: cap.accepts.profile_id,
        profileVersion: cap.accepts.profile_version_range.includes("2.0.0") ? "2.0.0" : "1.0.0",
        contentSchema: cap.accepts.content_schema,
        rendererId: cap.renderer_id,
        capability: cap as never,
      },
    });
  }

  console.log(`  Backfilled capabilities for ${versions.length} published template version(s)`);
}

async function main() {
  console.log("Seeding database...");

  // Create default user
  const user = await prisma.user.upsert({
    where: { email: "dev@report-master.local" },
    update: {},
    create: {
      id: DEV_USER_ID,
      name: "开发者",
      email: "dev@report-master.local",
      role: "admin",
    },
  });
  console.log(`  User: ${user.id}`);

  // Create products first (without defaultThemeId) so that ReportTheme.productId FK is satisfied
  // 先清理旧产品（命名已换：原 prod-irbesartan/prod-buzhongyiqi 替换为新的 prod-xinbaoweile/prod-yannuolin）
  const OBSOLETE_PRODUCT_IDS = ["prod-irbesartan", "prod-buzhongyiqi"];
  // 先把指向旧产品的 themes 解除引用，避免外键阻断
  await prisma.reportTheme.updateMany({
    where: { productId: { in: OBSOLETE_PRODUCT_IDS } },
    data: { productId: null },
  });
  // 如果旧产品没有被 reportJob 引用则直接删除
  for (const obsoleteId of OBSOLETE_PRODUCT_IDS) {
    const jobCount = await prisma.reportJob.count({ where: { productId: obsoleteId } });
    if (jobCount === 0) {
      await prisma.product.deleteMany({ where: { id: obsoleteId } });
    } else {
      console.warn(`  Skip delete obsolete product ${obsoleteId}: still referenced by ${jobCount} report job(s)`);
    }
  }
  const products = [
    {
      id: "prod-xindakang",
      name: "心达康胶囊",
      alias: "心达康",
      category: "中成药",
      themeName: "心达康胶囊的患者依从性调研问卷",
    },
    {
      id: "prod-ozagrel",
      name: "奥扎格雷氨丁三醇注射用浓溶液",
      alias: "奥扎格雷",
      category: "注射剂",
      themeName: "治疗急性血栓性脑梗死患者调查问卷",
    },
    {
      id: "prod-yannuolin",
      name: "延诺林",
      alias: "补中益气口服液",
      category: "中成药",
      themeName: "补中益气口服液的用药体验与疗效反馈调研问卷-患者",
    },
    {
      id: "prod-xinbaoweile",
      name: "欣宝维乐",
      alias: "厄贝沙坦氢氯噻嗪片",
      category: "降压药",
      themeName: "厄贝沙坦氢氯噻嗪片用药体验与疗效反馈-患者调查问卷",
    },
    {
      id: "prod-loxoprofen",
      name: "洛索洛芬钠凝胶贴膏",
      alias: "洛索洛芬",
      category: "外用镇痛贴膏",
      themeName: "洛索洛芬钠凝胶贴膏的用药体验与疗效反馈调研问卷-患者",
    },
    {
      id: "prod-zhuanggu",
      name: "壮骨止痛胶囊",
      alias: "壮骨止痛",
      category: "中成药",
      themeName: "壮骨止痛胶囊-用药体验及症状改善效果调研-患者",
    },
  ];

  for (const p of products) {
    await prisma.product.upsert({
      where: { id: p.id },
      update: {
        name: p.name,
        alias: p.alias,
        category: p.category,
      },
      create: {
        id: p.id,
        name: p.name,
        alias: p.alias,
        category: p.category,
      },
    });
  }
  console.log(`  Products: ${products.length}`);

  // Now seed themes (they reference productId which already exists)
  const themeIdByName = await seedFixedThemes();

  // Backfill defaultThemeId on products
  for (const p of products) {
    const defaultThemeId = themeIdByName.get(p.themeName);
    if (defaultThemeId) {
      await prisma.product.update({
        where: { id: p.id },
        data: { defaultThemeId },
      });
    }
  }

  await seedDefaultTemplate();
  await seedKangcaiTemplate();
  await backfillMissingCapabilities();

  console.log("Seed complete.");
}

main()
  .catch((e) => {
    console.error(e);
    process.exit(1);
  })
  .finally(async () => {
    await prisma.$disconnect();
  });
