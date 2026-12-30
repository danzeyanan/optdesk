#!/usr/bin/env bash
# OptDesk Unified Launcher: One command to launch Web Studio & Live Watch.
set -e

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"

PORT="${1:-8765}"
SLUG="${2:-live-btube}"
THREAD="${3:-$SLUG}"

URL="http://127.0.0.1:${PORT}/?slug=${SLUG}&thread=${THREAD}"

PY="python3"
if [ -f "$DIR/.venv/bin/python" ]; then
  PY="$DIR/.venv/bin/python"
elif [ -f "$DIR/.venv-314/bin/python" ]; then
  PY="$DIR/.venv-314/bin/python"
fi

echo "======================================================================"
echo "  OptDesk 运筹优化与智能工作台 · Web Studio & Live Watch"
echo "----------------------------------------------------------------------"
echo "  [智能工作舱] 题面拖拽导入 + 本地双语词法检索 (BM25 + FTS5) + 自适应建模"
echo "  [核心求解器] Routing / Scheduling / Microgrid / Tube / Polyomino / BinPack"
echo "  [独立验证器] 独立物理与数学重算校验 (Numbers Truth)"
echo "----------------------------------------------------------------------"
echo "  访问地址: ${URL}"
echo "  退出服务: 请按 Ctrl+C"
echo "======================================================================"

# Try to open browser if in desktop environment
if command -v xdg-open >/dev/null 2>&1; then
  xdg-open "$URL" >/dev/null 2>&1 &
elif command -v open >/dev/null 2>&1; then
  open "$URL" >/dev/null 2>&1 &
fi

HOST="${OPTDESK_HOST:-127.0.0.1}"
exec "$PY" "$DIR/scripts/optdesk_watch.py" --slug "$SLUG" --thread-id "$THREAD" --host "$HOST" --port "$PORT" --no-browser
