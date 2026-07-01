#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

for script in dev-common.sh dev-up.sh dev-down.sh dev-status.sh; do
  test -f "$ROOT/scripts/$script"
  bash -n "$ROOT/scripts/$script"
done

rg -q 'BASH_SOURCE' "$ROOT/scripts/dev-common.sh"
rg -q '\.worktrees' "$ROOT/scripts/dev-common.sh"
rg -q 'jskc_runtime.__file__' "$ROOT/scripts/dev-common.sh"
rg -q 'prisma migrate deploy' "$ROOT/scripts/dev-up.sh"
rg -q '/health' "$ROOT/scripts/dev-up.sh"
rg -q 'PORT=3000 NODE_ENV=development npm run dev' "$ROOT/scripts/dev-up.sh"
rg -Fq 'cd "$PROJECT_ROOT/apps/web"; nohup' "$ROOT/scripts/dev-up.sh"
rg -Fq '停止 ${name}（PID ${pid}）' "$ROOT/scripts/dev-down.sh"
rg -q 'scripts/dev-up.sh' "$ROOT/start-dev.sh"
rg -q 'scripts/dev-down.sh' "$ROOT/restart-dev.sh"

if rg -q 'pkill|killall' "$ROOT/scripts/dev-"*.sh; then
  echo "禁止使用宽泛的 pkill/killall" >&2
  exit 1
fi

echo "dev scripts: OK"
