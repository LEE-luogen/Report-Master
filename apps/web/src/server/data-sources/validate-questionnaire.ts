import JSZip from "jszip";

/**
 * 验证上传的 Excel 是否为「问卷选项统计」标准格式。
 *
 * 标准格式（参考 samples/01-2.问卷选项统计-壮骨认知患者-北京.xlsx）：
 *   - 首行：题目 | 选型 | A | B | C | D | E | ... | 总计
 *   - 每题 3 行：题目文本 / 选项标签（A.xxx） / 样本量 / 占比
 *
 * 校验项：
 *   1. 是 .xlsx (PK ZIP)
 *   2. 含 sheet1.xml
 *   3. 文本（sharedStrings + inlineStr）中包含「题目」「选型/选项」「样本量」「占比」关键词
 *   4. 至少一个题号（1.、2. 等）和一个选项（A.、B. 等）
 */
export interface QuestionnaireValidationResult {
  ok: boolean;
  errors: string[];
  warnings: string[];
  meta?: {
    textCount: number;
    detectedQuestionMarkers: number;
  };
}

const REQUIRED_KEYWORDS = ["题目", "样本量", "占比"];
const ALTERNATIVE_KEYWORDS = [["选型", "选项"]];

function extractTexts(xml: string): string[] {
  return Array.from(xml.matchAll(/<t[^>]*>([\s\S]*?)<\/t>/g)).map((m) =>
    decodeXmlEntities(m[1]),
  );
}

export async function validateQuestionnaireXlsx(
  buffer: Buffer,
): Promise<QuestionnaireValidationResult> {
  const errors: string[] = [];
  const warnings: string[] = [];

  if (buffer.length < 4 || buffer[0] !== 0x50 || buffer[1] !== 0x4b) {
    errors.push("文件不是有效的 .xlsx 格式（缺少 ZIP 头）");
    return { ok: false, errors, warnings };
  }

  let zip: JSZip;
  try {
    zip = await JSZip.loadAsync(buffer);
  } catch {
    errors.push("文件无法解压，可能已损坏或不是合法 .xlsx 文件");
    return { ok: false, errors, warnings };
  }

  const sheetFile = zip.file(/^xl\/worksheets\/sheet1\.xml$/i)[0];
  if (!sheetFile) {
    errors.push("文件结构异常：未找到工作表 sheet1.xml");
    return { ok: false, errors, warnings };
  }

  // 合并 sharedStrings + sheet1 中所有 <t> 文本
  const texts: string[] = [];
  const sharedFile = zip.file(/^xl\/sharedStrings\.xml$/i)[0];
  if (sharedFile) {
    texts.push(...extractTexts(await sharedFile.async("string")));
  }
  const sheetXml = await sheetFile.async("string");
  texts.push(...extractTexts(sheetXml));

  const joined = texts.join("\n");

  for (const kw of REQUIRED_KEYWORDS) {
    if (!joined.includes(kw)) {
      errors.push(`未找到关键字「${kw}」，可能不是问卷选项统计格式`);
    }
  }
  for (const group of ALTERNATIVE_KEYWORDS) {
    if (!group.some((kw) => joined.includes(kw))) {
      errors.push(
        `未找到关键字「${group.join(" / ")}」之一，可能不是问卷选项统计格式`,
      );
    }
  }

  const questionMarkerRe = /^\s*\d+\s*[\.、]/;
  const questionMarkers = texts.filter((t) => questionMarkerRe.test(t));
  if (questionMarkers.length === 0) {
    errors.push("未识别到任何题目（题目文本应以 1.、2. 等编号开头）");
  } else if (questionMarkers.length < 2) {
    warnings.push(
      `仅识别到 ${questionMarkers.length} 个题目，问卷题目数量似乎过少`,
    );
  }

  const optionMarkerRe = /^[A-F][\.、]/;
  const optionMarkers = texts.filter((t) => optionMarkerRe.test(t));
  if (optionMarkers.length === 0) {
    errors.push("未识别到任何选项（如 A.xxx、B.xxx），格式不符合要求");
  }

  return {
    ok: errors.length === 0,
    errors,
    warnings,
    meta: {
      textCount: texts.length,
      detectedQuestionMarkers: questionMarkers.length,
    },
  };
}

function decodeXmlEntities(s: string): string {
  return s
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&quot;/g, '"')
    .replace(/&apos;/g, "'")
    .replace(/&amp;/g, "&");
}
