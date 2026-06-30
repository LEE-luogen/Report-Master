#!/bin/zsh
# 报告大师本地开发环境启动脚本
set -e

ROOT=/Users/lee/Developer/PersonalProjects/个人研发项目/报告大师
LOGS=$ROOT/logs

set -a
source "$ROOT/.env"
set +a

mkdir -p "$LOGS"

cd "$ROOT/apps/content-service"
nohup python3 -m uvicorn app:app --host 127.0.0.1 --port 18760 > "$LOGS/content-service.log" 2>&1 &
echo $! > "$LOGS/content-service.pid"

cd "$ROOT/apps/template-service"
nohup python3 -m uvicorn app:app --host 127.0.0.1 --port 18761 > "$LOGS/template-service.log" 2>&1 &
echo $! > "$LOGS/template-service.pid"

cd "$ROOT/apps/web"
nohup npm run dev > "$LOGS/web.log" 2>&1 &
echo $! > "$LOGS/web.pid"

nohup npm run worker > "$LOGS/worker.log" 2>&1 &
echo $! > "$LOGS/worker.pid"

echo "PIDs:"
cat "$LOGS"/*.pid
