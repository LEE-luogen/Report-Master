/**
 * UI 组件库聚合导出。
 *
 * 设计原则：
 * - 共享视觉 token / 圆角 / 颜色 / 字号；
 * - 不耦合业务逻辑；
 * - 仅基础 a11y 能力（焦点环、role、aria）。
 */
export { Button } from "./button";
export type { ButtonProps } from "./button";
export { TextInput, Select, Textarea, FormField } from "./form";
export { StatusBadge, statusToTone } from "./status-badge";
export { Notice } from "./notice";
export { Dialog } from "./dialog";
export { EmptyState, Skeleton } from "./empty";
export { Stepper } from "./stepper";
export type { StepItem } from "./stepper";
export { UploadZone } from "./upload-zone";
export type { UploadStatus } from "./upload-zone";
export { cn } from "./cn";
