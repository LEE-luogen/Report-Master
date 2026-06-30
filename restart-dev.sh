#!/usr/bin/env bash
# 完整重启「报告大师」本地开发环境
set -euo pipefail

ROOT=/Users/lee/Developer/PersonalProjects/个人研发项目/报告大师
LOGS=$ROOT/logs
mkdir -p "$LOGS"

# ── 1. 停止本项目已有进程（仅按 PID 文件，避免误杀其他项目） ──
for p in content-service template-service web worker; do
  pidfile="$LOGS/${p}.pid"
  if [ -f "$pidfile" ]; then
    pid=$(cat "$pidfile")
    if ps -p "$pid" > /dev/null 2>&1; then
      kill "$pid" 2>/dev/null || true
      sleep 1
      ps -p "$pid" > /dev/null 2>&1 && kill -9 "$pid" 2>/dev/null || true
      echo "stopped $p (PID $pid)"
    fi
    rm -f "$pidfile"
  fi
done
sleep 2

# ── 2. 检查 PostgreSQL / Redis（只探测，不重启） ──
if ! nc -zv 127.0.0.1 5432 2>&1 | grep -q -E "succeeded|open"; then
  echo "ERROR: PostgreSQL 5432 unavailable"; exit 1
fi
if ! nc -zv 127.0.0.1 6379 2>&1 | grep -q -E "succeeded|open"; then
  echo "ERROR: Redis 6379 unavailable"; exit 1
fi
echo "PG 5432 / Redis 6379: ok"

# ── 3. 滚动旧日志 ──
for f in "$LOGS"/*.log; do
  [ -f "$f" ] && mv "$f" "${f}.bak.$(date +%s)" || true
done

# ── 4. 加载 .env 并后台启动 4 个服务 ──
set -a; source "$ROOT/.env"; set +a

cd "$ROOT/apps/content-service"
nohup python3 -m uvicorn app:app --host 127.0.0.1 --port 18760 \
  > "$LOGS/content-service.log" 2>&1 &
echo $! > "$LOGS/content-service.pid"

cd "$ROOT/apps/template-service"
nohup python3 -m uvicorn app:app --host 127.0.0.1 --port 18761 \
  > "$LOGS/template-service.log" 2>&1 &
echo $! > "$LOGS/template-service.pid"

cd "$ROOT/apps/web"
nohup npm run dev > "$LOGS/web.log" 2>&1 &
echo $! > "$LOGS/web.pid"

nohup npm run worker > "$LOGS/worker.log" 2>&1 &
echo $! > "$LOGS/worker.pid"

# ── 5. 等待服务就绪 ──
echo "waiting up to 30s for services to come up..."
for i in $(seq 1 30); do
  ok_count=0
  curl -sf -m 2 http://127.0.0.1:18760/health > /dev/null 2>&1 && ok_count=$((ok_count+1))
  curl -sf -m 2 http://127.0.0.1:18761/health > /dev/null 2>&1 && ok_count=$((ok_count+1))
  curl -sf -m 2 http://127.0.0.1:3210/api/health > /dev/null 2>&1 && ok_count=$((ok_count+1))
  if [ "$ok_count" -ge 3 ]; then break; fi
  sleep 1
done

# ── 6. 实际验证 ──
echo "── health checks ──"
for url in \
  "http://127.0.0.1:3210/api/health" \
  "http://127.0.0.1:18760/health" \
  "http://127.0.0.1:18761/health"; do
  printf "%-45s " "$url"
  curl -sS -m 5 "$url" || true
  echo
done

echo "── worker readiness ──"
for i in $(seq 1 20); do
  if grep -q "Ready. Listening on queue: report-jobs" "$LOGS/worker.log" 2>/dev/null; then
    echo "worker: Ready. Listening on queue: report-jobs"
    break
  fi
  sleep 1
done

# ── 7. 报告端口 / PID / 日志 ──
echo "── summary ──"
declare -A PORTS=( [content-service]=18760 [template-service]=18761 [web]=3210 [worker]=- )
for p in content-service template-service web worker; do
  pid=$(cat "$LOGS/${p}.pid" 2>/dev/null || echo "?")
  alive="DOWN"
  if [ "$pid" != "?" ] && ps -p "$pid" > /dev/null 2>&1; then alive="UP"; fi
  printf "%-18s port=%-6s PID=%-6s status=%-4s log=%s\n" \
    "$p" "${PORTS[$p]}" "$pid" "$alive" "$LOGS/${p}.log"
done

# 可选：查看 BullMQ waiting 队列长度（不强制依赖 redis-cli）
if command -v redis-cli >/dev/null 2>&1; then
  waiting=$(redis-cli LLEN bull:report-jobs:wait 2>/dev/null || echo "?")
  echo "report-jobs waiting count: $waiting"
fi
