#!/bin/bash
# Brain maintenance entry point for launchd and manual runs.
set -u
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
export BRAIN_LOGGER_RUNNING=1
export PYTHONDONTWRITEBYTECODE=1
# launchd's default soft limit is 256; the model CLI can exceed that.
ulimit -n 4096 2>/dev/null || true
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
exec python3 "$SCRIPT_DIR/maintain.py" "$@"
