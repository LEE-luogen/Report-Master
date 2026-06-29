/**
 * 报告业务字段目录：把内部字段路径翻译成业务用户能理解的章节/字段名。
 *
 * 默认场景是「患者问卷调研报告」(`patient-questionnaire-report`)。
 * 当前实现保持轻量：用一张静态映射表把 manifest 中的占位符 / payload path
 * 映射到中文业务条目；后续接 `ReportSkillDefinition` 时可以替换数据源。
 */

export interface BusinessFieldDef {
  /** 业务条目 id */
  id: string;
  /** 用户看到的业务名称 */
  label: string;
  /** 简短说明，告诉用户这个位置会填什么 */
  description: string;
  /** 是否必需 */
  required: boolean;
  /** 对应的底层占位符 token（可能多个，比如同名字段在不同章节出现） */
  placeholders: string[];
  /** 对应的内部 payload 路径，仅在高级模式展示 */
  internalPaths: string[];
}

export const PATIENT_QUESTIONNAIRE_FIELDS: BusinessFieldDef[] = [
  {
    id: "report_title",
    label: "报告标题",
    description: "报告封面与页眉显示的标题。",
    required: true,
    placeholders: ["{{field.report_title}}", "{{field.header_text}}"],
    internalPaths: ["report_title", "header_text"],
  },
  {
    id: "product",
    label: "品种名称",
    description: "调研涉及的药品 / 产品名称。",
    required: true,
    placeholders: ["{{field.meta.product}}"],
    internalPaths: ["meta.product"],
  },
  {
    id: "region",
    label: "调研地区",
    description: "调研所在的省 / 市。",
    required: true,
    placeholders: ["{{field.meta.region}}"],
    internalPaths: ["meta.region"],
  },
  {
    id: "survey_period",
    label: "调研时间",
    description: "调研起止时间，显示为「YYYY年MM月DD日-YYYY年MM月DD日」。",
    required: true,
    placeholders: ["{{field.meta.survey_period_display}}"],
    internalPaths: ["meta.survey_period_display"],
  },
  {
    id: "sample_size",
    label: "样本量",
    description: "本次调研的有效样本数。",
    required: true,
    placeholders: ["{{field.meta.sample_size}}"],
    internalPaths: ["meta.sample_size"],
  },
  {
    id: "service_unit",
    label: "服务商信息",
    description: "提供服务的单位名称及报告日期。",
    required: true,
    placeholders: ["{{field.service.unit}}", "{{field.service.date}}"],
    internalPaths: ["service.unit", "service.date"],
  },
  {
    id: "preface",
    label: "前言",
    description: "报告开头的整体引言段落。",
    required: true,
    placeholders: ["{{block.preface}}"],
    internalPaths: ["preface"],
  },
  {
    id: "project_background",
    label: "项目背景",
    description: "项目立项与调研背景说明。",
    required: true,
    placeholders: ["{{block.project_background}}"],
    internalPaths: ["project_background"],
  },
  {
    id: "project_execution",
    label: "项目执行说明",
    description: "调研执行流程、方式与时间安排。",
    required: true,
    placeholders: ["{{block.project_execution}}"],
    internalPaths: ["project_execution.lines"],
  },
  {
    id: "questionnaire_note",
    label: "问卷说明",
    description: "问卷设计与问题清单的说明段落。",
    required: true,
    placeholders: ["{{block.questionnaire_note}}"],
    internalPaths: [
      "questionnaire_note.intro",
      "questionnaire_note.items",
      "questionnaire_note.closing",
    ],
  },
  {
    id: "result_analysis",
    label: "问卷结果分析",
    description: "按维度展开的问卷结果分析章节。",
    required: true,
    placeholders: [
      "{{block.result_analysis.intro}}",
      "{{repeat.result_sections}}",
      "{{media.overview_pie}}",
      "{{media.overview_bar}}",
    ],
    internalPaths: [
      "result_analysis.intro",
      "result_analysis.overview_charts",
      "result_analysis.sections",
    ],
  },
  {
    id: "key_issue",
    label: "重点问题分析",
    description: "围绕 2 道重点问题展开的分析段落与图表。",
    required: true,
    placeholders: ["{{repeat.key_issue_items}}"],
    internalPaths: ["summary.key_issue_items"],
  },
  {
    id: "overall_summary",
    label: "调研结果总结",
    description: "综合结论与整体分析。",
    required: true,
    placeholders: ["{{block.summary.overall_analysis}}"],
    internalPaths: ["summary.overall_analysis"],
  },
  {
    id: "recommendations",
    label: "建议",
    description: "面向后续工作的可执行建议。",
    required: true,
    placeholders: ["{{block.summary.recommendations}}"],
    internalPaths: ["summary.recommendations"],
  },
  {
    id: "attachments",
    label: "附件",
    description: "附录中的问卷题目清单与附件文件信息。",
    required: true,
    placeholders: [
      "{{repeat.attachment_questions}}",
      "{{field.attachments.attachment1_name}}",
      "{{field.attachments.attachment2_name}}",
      "{{field.attachments.attachment2_filename}}",
    ],
    internalPaths: [
      "attachments.attachment1_name",
      "attachments.attachment1_questions",
      "attachments.attachment2_name",
    ],
  },
  {
    id: "disclaimer",
    label: "免责声明",
    description: "报告末尾的固定免责说明。",
    required: false,
    placeholders: ["{{block.disclaimer.items}}"],
    internalPaths: ["disclaimer.items"],
  },
];

export type BusinessFieldStatus = "recognized" | "needs_confirm" | "needs_fix";

export interface BusinessFieldEntry extends BusinessFieldDef {
  status: BusinessFieldStatus;
  /** 在模板中识别到的占位符 token 列表（实际出现的） */
  matchedPlaceholders: string[];
  /** 该业务字段定义中模板里缺失的占位符 token */
  missingPlaceholders: string[];
  /** 总出现次数 */
  occurrences: number;
  /** 给用户的下一步动作建议 */
  hint: string;
}

interface ScannedPlaceholder {
  key: string;
  occurrences?: number | null;
  bindingPath?: string | null;
}

export function classifyBusinessFields(
  scanned: ScannedPlaceholder[],
  catalog: BusinessFieldDef[] = PATIENT_QUESTIONNAIRE_FIELDS,
): {
  entries: BusinessFieldEntry[];
  unknownPlaceholders: ScannedPlaceholder[];
} {
  const seenKeys = new Set<string>();
  const byKey = new Map<string, ScannedPlaceholder>();
  for (const p of scanned) {
    byKey.set(p.key, p);
  }

  const entries: BusinessFieldEntry[] = catalog.map((def) => {
    const matched: string[] = [];
    const missing: string[] = [];
    let occurrences = 0;
    for (const ph of def.placeholders) {
      const found = byKey.get(ph);
      if (found) {
        matched.push(ph);
        occurrences += found.occurrences ?? 1;
        seenKeys.add(ph);
      } else {
        missing.push(ph);
      }
    }
    let status: BusinessFieldStatus;
    let hint: string;
    if (matched.length === def.placeholders.length) {
      status = "recognized";
      hint = "已识别，可以直接使用。";
    } else if (matched.length === 0) {
      if (def.required) {
        status = "needs_fix";
        hint = "请在 Word 模板中补齐对应位置后重新上传。";
      } else {
        status = "needs_confirm";
        hint = "可选项暂未在模板中出现，如不需要可忽略。";
      }
    } else {
      // 部分识别：仍按业务必需性决定是否阻塞
      if (def.required) {
        status = "needs_fix";
        hint =
          "已识别部分位置，但模板中还缺：" +
          missing.join("、") +
          "，请补齐后重新上传。";
      } else {
        status = "needs_confirm";
        hint =
          "已识别部分位置，模板中还缺：" +
          missing.join("、") +
          "，如不需要可忽略。";
      }
    }
    return {
      ...def,
      status,
      matchedPlaceholders: matched,
      missingPlaceholders: missing,
      occurrences,
      hint,
    };
  });

  const unknown = scanned.filter((p) => !seenKeys.has(p.key));
  return { entries, unknownPlaceholders: unknown };
}
