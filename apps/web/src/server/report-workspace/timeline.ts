/**
 * 时间轴映射：把 ReportJob.status + 事件 phase/level + 新事件 payload
 * 收敛到统一的六步真实时间轴。
 *
 * 设计要点：
 *  - 旧任务（没有 step_id payload）通过 status/phase/level 推导，
 *    禁止解析中文 message；
 *  - 新事件 payload.step_id / step_status / display_message
 *    可以无损覆盖；
 *  - 时间轴顺序固定，不允许根据演示需要插入/删除节点；
 *  - 失败情况：把对应步骤标记为 failed，下游步骤保持 pending。
 */
import type {
  WorkbenchStepId,
  WorkbenchStepStatus,
  WorkbenchTimelineStep,
} from "./types";

interface JobEventLike {
  id: string;
  phase: string;
  level: "info" | "warning" | "error";
  message: string;
  payload: unknown;
  createdAt: Date;
}

interface JobLike {
  status: string;
  startedAt: Date | null;
  completedAt: Date | null;
  failedAt: Date | null;
}

const STEP_ORDER: WorkbenchStepId[] = [
  "wait",
  "parse_source",
  "generate_draft",
  "generate_structured",
  "render_template",
  "complete",
];

const STEP_DEFS: Record<
  WorkbenchStepId,
  { name: string; description: string }
> = {
  wait: { name: "等待执行", description: "任务已入队，等待 Worker 开始处理" },
  parse_source: {
    name: "读取并解析问卷",
    description: "读取 Excel 问卷，提取题目、选项与有效样本数",
  },
  generate_draft: {
    name: "分析数据并生成报告草稿",
    description: "调用大模型按章节结构生成报告草稿（Markdown 或 JSON）",
  },
  generate_structured: {
    name: "构建结构化报告内容",
    description: "把草稿转换为结构化内容契约，并进行质检",
  },
  render_template: {
    name: "填充并检查 Word 模板",
    description: "把结构化内容填入 Word 模板并做最终检查",
  },
  complete: {
    name: "报告完成 / 待人工复核",
    description: "输出可下载的 Word 文件",
  },
};

/** 旧 phase → step_id 映射；旧任务事件缺乏 payload.step_id 时使用。 */
const PHASE_TO_STEP: Record<string, WorkbenchStepId> = {
  parse_source: "parse_source",
  // legacy: 旧任务用 generate_markdown，新任务统一用 generate_draft。
  generate_markdown: "generate_draft",
  generate_draft: "generate_draft",
  generate_content: "generate_structured",
  generate_structured: "generate_structured",
  render_template: "render_template",
  validate_output: "render_template",
  complete: "complete",
};

const STATUS_TO_ACTIVE_STEP: Record<string, WorkbenchStepId> = {
  queued: "wait",
  parsing: "parse_source",
  generating_content: "generate_draft",
  rendering_template: "render_template",
  validating: "render_template",
};

const STATUS_TERMINAL_OK = new Set([
  "completed",
  "review_required",
]);

const STATUS_TERMINAL_FAILED: Record<string, WorkbenchStepId> = {
  // 通用失败 → 时间轴上落到当前步骤。具体值在 reduceEvents 时再修正。
  failed: "parse_source",
  content_failed: "generate_draft",
  template_failed: "render_template",
};

type StepMutableState = {
  status: WorkbenchStepStatus;
  startedAt: Date | null;
  completedAt: Date | null;
  message: string | null;
};

function emptyState(): Record<WorkbenchStepId, StepMutableState> {
  const out = {} as Record<WorkbenchStepId, StepMutableState>;
  for (const s of STEP_ORDER) {
    out[s] = {
      status: "pending",
      startedAt: null,
      completedAt: null,
      message: null,
    };
  }
  return out;
}

interface NewEventPayload {
  step_id?: unknown;
  step_status?: unknown;
  display_message?: unknown;
}

function readNewPayload(
  payload: unknown,
): { stepId: WorkbenchStepId | null; stepStatus: WorkbenchStepStatus | null; displayMessage: string | null } {
  if (!payload || typeof payload !== "object") {
    return { stepId: null, stepStatus: null, displayMessage: null };
  }
  const p = payload as NewEventPayload;
  // legacy 别名：旧事件 payload.step_id 仍是 generate_markdown。
  const rawStepId =
    typeof p.step_id === "string"
      ? p.step_id === "generate_markdown"
        ? "generate_draft"
        : p.step_id
      : null;
  const stepId =
    rawStepId && (STEP_ORDER as string[]).includes(rawStepId)
      ? (rawStepId as WorkbenchStepId)
      : null;
  const ss = typeof p.step_status === "string" ? p.step_status : null;
  const stepStatus: WorkbenchStepStatus | null =
    ss === "started"
      ? "active"
      : ss === "completed"
      ? "completed"
      : ss === "warning"
      ? "warning"
      : ss === "failed"
      ? "failed"
      : null;
  const displayMessage =
    typeof p.display_message === "string" && p.display_message.length > 0
      ? p.display_message
      : null;
  return { stepId, stepStatus, displayMessage };
}

export function buildTimeline(
  job: JobLike,
  events: JobEventLike[],
): WorkbenchTimelineStep[] {
  const state = emptyState();

  // 1. 「等待执行」默认完成（任务一旦入库即视为已等待完毕）。
  state.wait.status = "completed";
  state.wait.startedAt = null;
  state.wait.completedAt = job.startedAt ?? null;

  // 2. 重放事件 — 优先使用新 payload，否则按 phase/level 推导。
  for (const ev of events) {
    const { stepId, stepStatus, displayMessage } = readNewPayload(ev.payload);
    const effectiveStep =
      stepId ?? PHASE_TO_STEP[ev.phase] ?? null;
    if (!effectiveStep) continue;
    const slot = state[effectiveStep];
    const effectiveStatus: WorkbenchStepStatus | null =
      stepStatus ??
      (ev.level === "error"
        ? "failed"
        : ev.level === "warning"
        ? "warning"
        : null);
    if (effectiveStatus === "active") {
      if (slot.status === "pending") slot.status = "active";
      slot.startedAt ??= ev.createdAt;
    } else if (effectiveStatus === "completed") {
      slot.status = "completed";
      slot.startedAt ??= ev.createdAt;
      slot.completedAt = ev.createdAt;
    } else if (effectiveStatus === "warning") {
      // 不覆盖已 failed / completed
      if (slot.status !== "failed") slot.status = "warning";
      slot.startedAt ??= ev.createdAt;
    } else if (effectiveStatus === "failed") {
      slot.status = "failed";
      slot.startedAt ??= ev.createdAt;
      slot.completedAt = ev.createdAt;
    } else {
      // info 旧事件：把对应步骤标记为 active（若仍是 pending）。
      if (slot.status === "pending") slot.status = "active";
      slot.startedAt ??= ev.createdAt;
    }
    if (displayMessage) slot.message = displayMessage;
  }

  // 3. 根据 job.status 对当前活动步骤做最后纠正。
  const status = job.status;
  if (STATUS_TERMINAL_OK.has(status)) {
    // 终态：把所有未完成的非 wait 步骤标记为 completed。
    for (const s of STEP_ORDER) {
      if (state[s].status === "pending" || state[s].status === "active") {
        state[s].status = "completed";
        state[s].startedAt ??= job.startedAt;
        state[s].completedAt ??= job.completedAt;
      }
    }
    if (status === "review_required") {
      state.complete.status = "warning";
    } else {
      state.complete.status = "completed";
    }
    state.complete.completedAt ??= job.completedAt;
  } else if (status in STATUS_TERMINAL_FAILED) {
    // 失败：把第一个 failed 步骤之后的步骤标记为 pending（不可用）。
    let failedStep: WorkbenchStepId | null = null;
    for (const s of STEP_ORDER) {
      if (state[s].status === "failed") {
        failedStep = s;
        break;
      }
    }
    if (!failedStep) {
      // 旧任务可能只在 job.errorCode 中体现失败，没有 failed 事件。
      const guessed = STATUS_TERMINAL_FAILED[status];
      state[guessed].status = "failed";
      state[guessed].completedAt = job.failedAt;
      failedStep = guessed;
    }
    // 失败步骤之前的 active 全部视为 completed。
    let seenFailed = false;
    for (const s of STEP_ORDER) {
      if (s === failedStep) {
        seenFailed = true;
        continue;
      }
      if (!seenFailed) {
        if (state[s].status === "active") {
          state[s].status = "completed";
        }
      } else {
        state[s].status = "pending";
        state[s].startedAt = null;
        state[s].completedAt = null;
      }
    }
  } else if (status === "queued") {
    state.wait.status = "active";
    state.wait.completedAt = null;
  } else {
    // 运行中：把当前 status 对应的步骤标记为 active。
    const active = STATUS_TO_ACTIVE_STEP[status];
    if (active && state[active].status === "pending") {
      state[active].status = "active";
      state[active].startedAt ??= job.startedAt;
    }
    // 已经过的步骤如果还是 pending 但 status 已往后走，应当 completed
    if (active) {
      const activeIdx = STEP_ORDER.indexOf(active);
      for (let i = 0; i < activeIdx; i++) {
        const s = STEP_ORDER[i];
        if (state[s].status === "pending" || state[s].status === "active") {
          state[s].status = "completed";
          state[s].startedAt ??= job.startedAt;
        }
      }
    }
  }

  return STEP_ORDER.map((id, idx) => ({
    id,
    order: idx + 1,
    name: STEP_DEFS[id].name,
    description: STEP_DEFS[id].description,
    status: state[id].status,
    startedAt: state[id].startedAt ? state[id].startedAt.toISOString() : null,
    completedAt: state[id].completedAt ? state[id].completedAt.toISOString() : null,
    message: state[id].message,
  }));
}

/**
 * 工具：判断当前任务是否仍在运行（用于决定是否需要 SSE / 轮询）。
 */
export function isRunningStatus(status: string): boolean {
  return ![
    "completed",
    "review_required",
    "failed",
    "content_failed",
    "template_failed",
    "cancelled",
  ].includes(status);
}
