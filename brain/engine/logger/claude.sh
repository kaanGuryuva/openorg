#!/bin/bash
# Stop-hook entry point for the Claude Code daily logger.
#
# Answers the hook immediately and does the actual summarising in a detached
# background process, so logging never adds latency to a turn. Always exits 0 —
# a logging problem must not be able to interrupt a session.
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"

DIR="$(cd "$(dirname "$0")" && pwd)"
PAYLOAD=$(cat)

# Old wiring: the project's wrapper set BRAIN_DIR. New wiring (one user-level
# hook): find the project from the payload's cwd; outside any project, do
# nothing.
if [ -z "${BRAIN_DIR:-}" ]; then
  CWD=$(printf '%s' "$PAYLOAD" | python3 -c 'import json,sys
try: print(json.load(sys.stdin).get("cwd") or "")
except Exception: print("")' 2>/dev/null)
    BRAIN_DIR=$(python3 "$(dirname "$0")/../where.py" --at "$CWD" --field memory 2>/dev/null)
  if [ -z "$BRAIN_DIR" ]; then
    echo '{}'
    exit 0
  fi
  export BRAIN_DIR
fi
# Log file: the machine-local state folder.
LOGFILE=$(python3 -c 'import sys; sys.path.insert(0, sys.argv[1]); import where; print(where.state_path(sys.argv[2], "logger-claude.log"))' "$(dirname "$0")/.." "$BRAIN_DIR" 2>/dev/null)
[ -n "$LOGFILE" ] || LOGFILE="$HOME/.local/state/openorg/logger-claude.log"
mkdir -p "$(dirname "$LOGFILE")" 2>/dev/null
if [ -n "${BRAIN_LOGGER_DRYRUN:-}" ]; then
  echo "$BRAIN_DIR"
  exit 0
fi

printf '%s' "$PAYLOAD" | nohup python3 "$DIR/claude.py" \
  >/dev/null 2>>"$LOGFILE" &
disown 2>/dev/null

echo '{}'
exit 0
