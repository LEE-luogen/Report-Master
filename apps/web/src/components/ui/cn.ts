/**
 * 共享 className 工具：拼接条件类名。
 *
 * 接受任意值：仅当值为非空字符串时才拼接。
 */
export function cn(...parts: Array<unknown>): string {
  return parts.filter((p): p is string => typeof p === "string" && p.length > 0).join(" ");
}
