/**
 * 错误翻译层：把底层服务错误转换为面向非研发用户的可操作建议。
 *
 * 目的：默认界面不再直接暴露 errorCode / errorMessage。视图层调用
 * `translateError`，得到 {title, description, action, owner} 后渲染；
 * 把原始错误信息放在 `technicalDetails` 里，仅在高级模式中展示。
 */

export type DiagnosticOwner = "user" | "template_user" | "developer";

export interface DiagnosticPhase {
  /** 内部 phase 名称，如 parse_source / generate_content / render_template */
  phase?: string | null;
  /** 报告任务的当前业务状态（可选）*/
  status?: string | null;
}

export interface DiagnosticInput {
  errorCode?: string | null;
  errorMessage?: string | null;
  details?: unknown;
  phase?: string | null;
  status?: string | null;
}

export interface UserVisibleDiagnostic {
  /** 用户可见的标题，例如「模板缺少必要内容位置」*/
  title: string;
  /** 用户可见的解释，描述发生了什么问题、对生成有什么影响 */
  description: string;
  /** 用户应该做的下一步动作 */
  action: string;
  /** 该问题应该由谁处理 */
  owner: DiagnosticOwner;
  /** 仅在高级模式下展示的研发信息 */
  technicalDetails: {
    errorCode: string;
    errorMessage: string;
    phase?: string | null;
    status?: string | null;
    details?: unknown;
  };
}

const OWNER_LABELS: Record<DiagnosticOwner, string> = {
  user: "由你处理",
  template_user: "由模板配置人员处理",
  developer: "需要研发介入",
};

export function ownerLabel(owner: DiagnosticOwner): string {
  return OWNER_LABELS[owner];
}

interface ErrorRule {
  title: string;
  description: string;
  action: string;
  owner: DiagnosticOwner;
}

const ERROR_RULES: Record<string, ErrorRule> = {
  SOURCE_PARSE_FAILED: {
    title: "问卷文件无法识别",
    description:
      "系统无法从你上传的 Excel 中读取题目、选项或样本量，可能不是标准「问卷选项统计」格式。",
    action: "请下载问卷格式示例，按示例整理表头和题目编号后重新上传。",
    owner: "user",
  },
  INVALID_QUESTIONNAIRE_FORMAT: {
    title: "问卷文件格式不符合要求",
    description:
      "上传的 Excel 缺少「题目 / 选型 / 样本量 / 占比」表头，或没有识别到题目和选项。",
    action: "请按问卷选项统计格式整理文件（首行：题目 | 选型 | A | B | … | 总计），再重新上传。",
    owner: "user",
  },
  INVALID_FILE_TYPE: {
    title: "文件类型不支持",
    description: "只支持 .xlsx 格式的问卷选项统计文件。",
    action: "请将文件另存为 .xlsx 后重新上传。",
    owner: "user",
  },
  CONTENT_PREFLIGHT_FAILED: {
    title: "报告内容预检未通过",
    description:
      "系统在生成报告内容前检查到内容规则不满足要求，例如重点问题段落、综合分析或建议段落不完整。",
    action: "请检查问卷是否包含所需的重点问题，或联系实施人员核对内容规则后重试生成。",
    owner: "template_user",
  },
  CONTENT_GENERATION_FAILED: {
    title: "报告内容生成失败",
    description: "内容服务在生成结构化报告内容时出错，可能是问卷数据不完整或服务异常。",
    action: "请稍后重试。如多次失败，请联系研发人员查看诊断包。",
    owner: "developer",
  },
  TEMPLATE_PREFLIGHT_FAILED: {
    title: "模板检查未通过",
    description: "Word 模板缺少必要的填充位置，或存在无法识别的标记，无法用于生成报告。",
    action: "请前往「模板体检」页面查看每一项需要修复的位置，并按提示修改 Word 模板后重新上传。",
    owner: "template_user",
  },
  TEMPLATE_RENDER_FAILED: {
    title: "Word 模板填充失败",
    description: "系统在把报告内容写入 Word 模板时失败，模板可能存在异常结构。",
    action: "请联系模板配置人员重新检查模板，或使用其他已通过检查的模板。",
    owner: "template_user",
  },
  TEMPLATE_SCAN_FAILED: {
    title: "模板扫描失败",
    description: "系统无法扫描你上传的 Word 模板。",
    action: "请确认上传的是 .docx 文件，并且未损坏；如果反复失败，请联系研发人员。",
    owner: "template_user",
  },
  OUTPUT_VALIDATION_FAILED: {
    title: "报告文件检查未通过",
    description: "生成的 Word 文件未通过完整性检查，可能模板结构有问题。",
    action: "请联系模板配置人员检查模板，再尝试重新生成。",
    owner: "template_user",
  },
  MISSING_PLACEHOLDER: {
    title: "模板缺少必要的填充位置",
    description: "Word 模板里找不到系统需要填充的某个内容位置。",
    action: "请按模板体检结果，在 Word 模板中补齐对应位置后重新上传。",
    owner: "template_user",
  },
  INVALID_PLACEHOLDER: {
    title: "模板含有无法识别的标记",
    description: "Word 中存在不符合标准格式的双花括号标记，系统无法理解。",
    action: "请按模板体检建议，把异常标记替换为系统支持的标记后重新上传。",
    owner: "template_user",
  },
  DUPLICATE_SINGLETON: {
    title: "模板中存在重复的填充位置",
    description: "某个只允许出现一次的填充位置在模板中出现了多次。",
    action: "请保留一次该填充位置，删除多余的位置后重新上传模板。",
    owner: "template_user",
  },
  MISSING_PAYLOAD_PATH: {
    title: "报告内容缺少必要字段",
    description: "本次生成的报告内容缺少模板要求的必填章节或字段。",
    action:
      "请检查问卷数据和报告类型是否匹配；如果反复失败，请联系实施人员检查模板的必填字段。",
    owner: "template_user",
  },
  INVALID_PAYLOAD_TYPE: {
    title: "报告内容字段类型不符",
    description: "报告内容中某个字段的格式与模板要求不一致。",
    action: "请联系实施人员核对模板填充规则，确认字段类型后重新生成。",
    owner: "template_user",
  },
  TEMPLATE_TYPE_MISMATCH: {
    title: "模板类型与报告内容不匹配",
    description: "所选模板的报告类型与本次生成的内容类型不一致。",
    action: "请选择与报告类型匹配的模板，或联系模板配置人员调整模板类型。",
    owner: "template_user",
  },
  MISSING_CHART_PART: {
    title: "模板缺少图表样式",
    description: "Word 模板缺少系统渲染图表所需的图表样式部件。",
    action: "请使用系统提供的基础模板另存为新模板，再修改正文内容，避免破坏图表结构。",
    owner: "template_user",
  },
  MISSING_BLOCK_BOUNDARY: {
    title: "模板的循环区域不完整",
    description: "模板中重复区域的起止书签缺失，无法识别要重复填充的范围。",
    action: "请按模板体检建议，在 Word 中补齐对应书签后重新上传。",
    owner: "template_user",
  },
  INVALID_BLOCK_BOUNDARY: {
    title: "模板的循环区域定义异常",
    description: "重复区域的书签出现重复、反向或互相交叉的情况。",
    action: "请确认每个重复区域只保留一对书签，并且互相不交叉。",
    owner: "template_user",
  },
  INVALID_CHART_MODE: {
    title: "图表填充模式不支持",
    description: "系统不支持当前模板对该图表所声明的填充模式。",
    action: "请联系模板配置人员调整图表填充模式后重试。",
    owner: "template_user",
  },
  QUEUE_NOT_CONFIGURED: {
    title: "异步任务队列未就绪",
    description: "服务端未配置 Redis 队列，无法把生成任务交给后台执行。",
    action: "请联系研发人员检查服务部署。",
    owner: "developer",
  },
  REPORT_JOB_REFERENCE_INVALID: {
    title: "任务引用对象不存在",
    description: "本次生成所需的品种、主题、模板或问卷文件已不存在。",
    action: "请重新选择品种、模板和问卷文件后再提交。",
    owner: "user",
  },
  VALIDATION_ERROR: {
    title: "提交的数据不完整",
    description: "本次提交缺少必填字段或字段格式不正确。",
    action: "请回到表单检查每一项必填项是否已填写。",
    owner: "user",
  },
};

const DEFAULT_RULE: ErrorRule = {
  title: "生成过程中发生未知问题",
  description: "系统在生成过程中遇到未识别的错误，无法继续。",
  action: "请稍后重试。如果反复失败，请联系研发人员查看诊断包。",
  owner: "developer",
};

export function translateError(input: DiagnosticInput): UserVisibleDiagnostic {
  const code = input.errorCode ?? "";
  const rule = ERROR_RULES[code] ?? DEFAULT_RULE;
  return {
    title: rule.title,
    description: rule.description,
    action: rule.action,
    owner: rule.owner,
    technicalDetails: {
      errorCode: code || "UNKNOWN",
      errorMessage: input.errorMessage ?? "",
      phase: input.phase ?? null,
      status: input.status ?? null,
      details: input.details ?? null,
    },
  };
}

/**
 * 工程内部状态 → 业务进度文案。供报告详情页和列表使用。
 */
export const BUSINESS_STATUS_LABELS: Record<string, string> = {
  draft: "草稿",
  queued: "等待生成",
  parsing: "读取问卷",
  generating_content: "生成报告内容",
  content_failed: "生成失败",
  rendering_template: "填充 Word 模板",
  template_failed: "生成失败",
  validating: "检查报告文件",
  completed: "已完成",
  failed: "生成失败",
  cancelled: "已取消",
  review_required: "已生成，待人工复核",
};

export const BUSINESS_PHASE_LABELS: Record<string, string> = {
  parse_source: "读取问卷",
  generate_content: "生成报告内容",
  render_template: "填充 Word 模板",
  validate_output: "检查报告文件",
  complete: "完成",
  error: "出错",
};
