#!/bin/zsh
# 让同一局域网内的手机/电脑访问本机前端。
# 默认 0.0.0.0:4173；后端仍由 serve.mjs 代理到 127.0.0.1:8000。
set -euo pipefail
cd "$(dirname "$0")"

export PATH="/Users/rxm/.nvm/versions/node/v22.23.2/bin:$PATH"
export HOST="${HOST:-0.0.0.0}"
export PORT="${PORT:-4173}"
export TAGSOUL_BACKEND="${TAGSOUL_BACKEND:-http://127.0.0.1:8000}"

exec node serve.mjs
