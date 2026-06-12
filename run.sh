#!/usr/bin/env bash
# run.sh — start the video-autopilot Telegram bot
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

PYTHON="${PYTHON:-python3}"
LOG_DIR="$SCRIPT_DIR/logs"
mkdir -p "$LOG_DIR"

echo "[run.sh] starting bot at $(date)"
exec "$PYTHON" telegram_bot.py "$@"
