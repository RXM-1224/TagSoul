#!/bin/bash
# 一键启动 TagSoul 网页联调：确认后端 / 预检 / 启动前端 / 打开浏览器。
#
#   ./start-demo.sh              # 启动并打开本机页面；默认同时监听局域网
#   ./start-demo.sh --no-open    # 只启动，不打开浏览器
#   TAGSOUL_BACKEND=http://127.0.0.1:8001 ./start-demo.sh
#   HOST=127.0.0.1 ./start-demo.sh   # 只允许本机访问
#
# 后端由 Mac LaunchAgent com.tagsoul.advisor.api 管理；这里只做健康检查和拉起。
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
FRONTEND="$ROOT/tagsoul-web-frontend B"
BACKEND="${TAGSOUL_BACKEND:-http://127.0.0.1:8000}"
PORT="${PORT:-4173}"
HOST="${HOST:-0.0.0.0}"
LAN_IP="$(ipconfig getifaddr en0 2>/dev/null || true)"
OPEN_BROWSER=1
if [ "${1:-}" = "--no-open" ]; then OPEN_BROWSER=0; fi

if [ ! -d "$FRONTEND/dist" ]; then
  echo "找不到前端 dist：$FRONTEND/dist" >&2
  exit 1
fi

echo "== 后端 =="
if ! curl -fsS --max-time 3 "$BACKEND/readyz" >/dev/null 2>&1; then
  echo "后端未就绪，尝试拉起 LaunchAgent com.tagsoul.advisor.api …"
  launchctl kickstart -k "gui/$(id -u)/com.tagsoul.advisor.api" 2>/dev/null || true
  for _ in $(seq 1 30); do
    if curl -fsS --max-time 2 "$BACKEND/readyz" >/dev/null 2>&1; then break; fi
    sleep 1
  done
fi
if ! curl -fsS --max-time 5 "$BACKEND/readyz" >/dev/null 2>&1; then
  echo "后端仍不可用：$BACKEND/readyz" >&2
  echo "检查：launchctl print gui/$(id -u)/com.tagsoul.advisor.api" >&2
  echo "      tail -50 ~/Library/Application\\ Support/TagSoul\\ Advisor/logs/api.stderr.log" >&2
  exit 1
fi
echo "后端就绪：$BACKEND"

echo "== 联调预检 =="
cd "$FRONTEND"
if command -v node >/dev/null 2>&1; then
  node check-backend.mjs "$BACKEND"
else
  python3 check_backend.py "$BACKEND"
fi

if lsof -nP -iTCP:"$PORT" -sTCP:LISTEN >/dev/null 2>&1; then
  echo "端口 $PORT 已有服务，直接打开页面。"
  if [ -n "$LAN_IP" ]; then echo "局域网：http://$LAN_IP:$PORT"; fi
  if [ "$OPEN_BROWSER" = 1 ]; then open "http://127.0.0.1:$PORT"; fi
  exit 0
fi

echo "== 前端 =="
echo "打开：http://127.0.0.1:$PORT"
if [ -n "$LAN_IP" ]; then echo "局域网：http://$LAN_IP:$PORT"; fi
if [ "$OPEN_BROWSER" = 1 ]; then
  ( sleep 1.5; open "http://127.0.0.1:$PORT" ) &
fi
exec env TAGSOUL_BACKEND="$BACKEND" HOST="$HOST" PORT="$PORT" node serve.mjs
