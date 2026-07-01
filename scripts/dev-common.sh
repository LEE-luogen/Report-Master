#!/usr/bin/env bash

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
RUNTIME_DIR="${REPORT_MASTER_RUNTIME_DIR:-$PROJECT_ROOT/.runtime/report-master}"

die() { echo "错误：$*" >&2; exit 1; }
info() { echo "[report-master] $*"; }

assert_canonical_root() {
  case "$PROJECT_ROOT" in
    */.worktrees/*) die "禁止从 worktree 启动正式开发环境：$PROJECT_ROOT" ;;
  esac
  test -d "$PROJECT_ROOT/.git" || die "项目根目录无效：$PROJECT_ROOT"
}

require_file() { test -f "$1" || die "缺少文件：$1"; }
require_command() { command -v "$1" >/dev/null 2>&1 || die "缺少命令：$1"; }

process_cwd() {
  local raw
  raw="$(lsof -a -p "$1" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p' | head -1)"
  "$PROJECT_ROOT/.venv/bin/python" -c \
    'import codecs,sys; print(codecs.decode(sys.argv[1], "unicode_escape").encode("latin1").decode("utf-8"))' \
    "$raw"
}

assert_owned_pid() {
  local pid="$1" cwd
  cwd="$(process_cwd "$pid")"
  case "$cwd" in
    "$PROJECT_ROOT"|"$PROJECT_ROOT"/*) return 0 ;;
    *) die "PID $pid 不属于当前项目（cwd=${cwd:-未知}），拒绝终止" ;;
  esac
}

stop_pid() {
  local pid="$1"
  kill -0 "$pid" 2>/dev/null || return 0
  assert_owned_pid "$pid"
  kill "$pid"
  local i
  for i in 1 2 3 4 5; do
    kill -0 "$pid" 2>/dev/null || return 0
    sleep 1
  done
  kill -9 "$pid"
}

stop_port() {
  local port="$1" pid
  for pid in $(lsof -tiTCP:"$port" -sTCP:LISTEN 2>/dev/null || true); do
    info "停止端口 $port 的旧进程 PID $pid"
    stop_pid "$pid"
  done
}

verify_runtime_import() {
  local imported
  imported="$($PROJECT_ROOT/.venv/bin/python -c 'import jskc_runtime; print(jskc_runtime.__file__)')" || \
    die "无法导入 jskc_runtime"
  case "$imported" in
    "$PROJECT_ROOT"/packages/jskc-runtime/*) ;;
    *) die "jskc_runtime 来自错误目录：$imported" ;;
  esac
  info "jskc_runtime=$imported"
}

wait_http() {
  local name="$1" url="$2" i
  for i in $(seq 1 40); do
    if curl -fsS --max-time 2 "$url" >/dev/null 2>&1; then
      info "$name 已就绪：$url"
      return 0
    fi
    sleep 1
  done
  die "$name 启动失败；请查看 $RUNTIME_DIR 下的日志"
}

show_identity() {
  info "root=$PROJECT_ROOT"
  info "branch=$(git -C "$PROJECT_ROOT" branch --show-current)"
  info "HEAD=$(git -C "$PROJECT_ROOT" rev-parse --short HEAD)"
}
