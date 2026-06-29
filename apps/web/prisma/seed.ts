import "dotenv/config";
import { PrismaClient } from "@prisma/client";
import { mkdir, copyFile, access, readFile } from "fs/promises";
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

  const existing = await prisma.template.findUnique({
    where: { id: DEFAULT_TEMPLATE_ID },
  });
  if (existing) {
    console.log(`  Default template already exists: ${DEFAULT_TEMPLATE_ID}`);
    return;
  }

  // 拷贝模板文件到 STORAGE_ROOT/templates/
  const storageRoot = getStorageRoot();
  const targetDir = join(storageRoot, "templates");
  await mkdir(targetDir, { recursive: true });
  const targetPath = join(targetDir, `${DEFAULT_TEMPLATE_ID}-v1.docx`);
  await copyFile(DEFAULT_TEMPLATE_SOURCE, targetPath);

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

  // Template record
  await prisma.template.create({
    data: {
      id: DEFAULT_TEMPLATE_ID,
      name: "患者问卷报告默认模板",
      description: "系统内置的患者问卷报告模板，支持「用药体验与疗效反馈」「依从性与用药习惯」两类主题。",
      status: "published",
      createdById: DEV_USER_ID,
    },
  });

  // TemplateVersion record
  await prisma.templateVersion.create({
    data: {
      id: DEFAULT_TEMPLATE_VERSION_ID,
      templateId: DEFAULT_TEMPLATE_ID,
      version: 1,
      fileUrl: `file://${targetPath}`,
      status: "published",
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
    },
  });

  // 将 currentVersion 指向 v1
  await prisma.template.update({
    where: { id: DEFAULT_TEMPLATE_ID },
    data: { currentVersionId: DEFAULT_TEMPLATE_VERSION_ID },
  });

  // 写入 Placeholder 行
  if (scannedPlaceholders.length > 0) {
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

  console.log(`  Default template: ${DEFAULT_TEMPLATE_ID} (file://${targetPath}, ${scannedPlaceholders.length} placeholders)`);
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
