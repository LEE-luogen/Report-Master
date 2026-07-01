#!/usr/bin/env bash
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/dev-common.sh"

assert_canonical_root
show_identity
verify_runtime_import

for item in "Web:3000:http://127.0.0.1:3000/" "content-service:18760:http://127.0.0.1:18760/health" "template-service:18761:http://127.0.0.1:18761/health"; do
  name="${item%%:*}"; rest="${item#*:}"; port="${rest%%:*}"; url="${rest#*:}"
  pid="$(lsof -tiTCP:"$port" -sTCP:LISTEN 2>/dev/null | head -1 || true)"
  if test -n "$pid"; then
    cwd="$(process_cwd "$pid")"
    if curl -fsS --max-time 2 "$url" >/dev/null 2>&1; then health=OK; else health=异常; fi
    echo "$name: PID=$pid health=$health cwd=$cwd"
  else
    echo "$name: 未运行"
  fi
done

if test -f "$RUNTIME_DIR/worker.pid" && kill -0 "$(cat "$RUNTIME_DIR/worker.pid")" 2>/dev/null; then
  echo "worker: PID=$(cat "$RUNTIME_DIR/worker.pid") cwd=$(process_cwd "$(cat "$RUNTIME_DIR/worker.pid")")"
else
  echo "worker: 未运行或不是由标准脚本启动"
fi
