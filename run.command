#!/bin/zsh
set -e
cd "${0:A:h}"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
PY="${HUB_PYTHON:-$HOME/.venvs/main/bin/python}"
if [[ ! -x "$PY" ]]; then PY=python3; fi
PORT="${HUB_PORT:-8765}"
URL="http://127.0.0.1:$PORT"
hub_service_responds() {
  local listener
  # An ongoing audio job can delay an HTTP health check on older versions.
  listener="$(lsof -nP -t -iTCP@127.0.0.1:"$PORT" -sTCP:LISTEN 2>/dev/null | head -n 1)"
  if [[ -n "$listener" ]] && ps -p "$listener" -o command= | grep -Fq -- '-m uvicorn backend.main:app --host 127.0.0.1'; then
    return 0
  fi
  curl --noproxy '127.0.0.1' --silent --fail --max-time 3 "$URL/api/v1/health" | grep -q deepagents
}
if hub_service_responds; then
  echo "会后行动台已启动  $URL"
  if [[ -z "$HUB_NO_OPEN" ]]; then open "$URL/"; fi
  exit 0
fi
if [[ ! -f web/dist/index.html ]]; then
  (cd web && npm run build)
fi
echo "会后行动台  $URL"
echo "保持此窗口开启，按 Control + C 可停止服务。"
if [[ -z "$HUB_NO_OPEN" ]]; then
  (for attempt in {1..25}; do
     if hub_service_responds; then open "$URL/"; break; fi
     sleep 1
  done) &
fi
exec "$PY" -m uvicorn backend.main:app --host 127.0.0.1 --port "$PORT" --no-access-log
