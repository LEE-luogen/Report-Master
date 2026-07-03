#!/usr/bin/env bash
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/dev-common.sh"

assert_canonical_root
require_command curl
require_command lsof
require_command npm
require_file "$PROJECT_ROOT/apps/web/.env"
require_file "$PROJECT_ROOT/apps/content-service/.env"
test -x "$PROJECT_ROOT/.venv/bin/python" || die "缺少 .venv，请先在项目根目录创建 Python 虚拟环境"
mkdir -p "$RUNTIME_DIR"
show_identity

info "同步本地 jskc-runtime"
"$PROJECT_ROOT/.venv/bin/pip" install --no-build-isolation --no-deps -e "$PROJECT_ROOT/packages/jskc-runtime" >/dev/null
info "同步本地 fix-jlk-runtime"
"$PROJECT_ROOT/.venv/bin/pip" install --no-build-isolation --no-deps -e "$PROJECT_ROOT/packages/fix-jlk-runtime" >/dev/null
verify_runtime_import

if test "${1:-}" = "--check"; then
  info "启动前检查通过"
  exit 0
fi

info "生成 Prisma Client 并应用数据库迁移"
(cd "$PROJECT_ROOT/apps/web" && npm run prisma:generate >/dev/null && npx prisma migrate deploy)

stop_port 18760
stop_port 18761
stop_port 3000
if test -f "$RUNTIME_DIR/worker.pid"; then stop_pid "$(cat "$RUNTIME_DIR/worker.pid")"; fi
if test -f "$PROJECT_ROOT/logs/worker.pid"; then stop_pid "$(cat "$PROJECT_ROOT/logs/worker.pid")"; fi

info "启动 content-service"
(cd "$PROJECT_ROOT/apps/content-service"; nohup /bin/zsh -lc 'set -a; source .env; source ../web/.env; set +a; exec ../../.venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 18760' >"$RUNTIME_DIR/content.log" 2>&1 & echo $! >"$RUNTIME_DIR/content.pid")
info "启动 template-service"
(cd "$PROJECT_ROOT/apps/template-service"; nohup /bin/zsh -lc 'set -a; source ../web/.env; set +a; exec ../../.venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 18761' >"$RUNTIME_DIR/template.log" 2>&1 & echo $! >"$RUNTIME_DIR/template.pid")
wait_http content-service http://127.0.0.1:18760/health
wait_http template-service http://127.0.0.1:18761/health

info "同步模板种子数据"
(cd "$PROJECT_ROOT/apps/web" && npm run prisma:seed >/dev/null)

info "启动 worker 与 Web"
(cd "$PROJECT_ROOT/apps/web"; nohup npm run worker >"$RUNTIME_DIR/worker.log" 2>&1 & echo $! >"$RUNTIME_DIR/worker.pid")
(cd "$PROJECT_ROOT/apps/web"; nohup env PORT=3000 NODE_ENV=development npm run dev >"$RUNTIME_DIR/web.log" 2>&1 & echo $! >"$RUNTIME_DIR/web.pid")
wait_http Web http://127.0.0.1:3000/

"$SCRIPT_DIR/dev-status.sh"
