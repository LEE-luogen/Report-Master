#!/usr/bin/env bash
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/dev-common.sh"

assert_canonical_root
for name in worker web template content; do
  file="$RUNTIME_DIR/$name.pid"
  if test -f "$file"; then
    pid="$(cat "$file")"
    info "停止 ${name}（PID ${pid}）"
    stop_pid "$pid"
    rm -f "$file"
  fi
done
stop_port 3000
stop_port 18761
stop_port 18760
info "全部服务已停止"
