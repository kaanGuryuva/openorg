#!/bin/bash
# Waits until a herdr agent has finished its current brief, then prints its state.
# Usage: wait-agent.sh <name> [timeout-minutes, default 30]
# Run it as a background shell right after `herdr agent prompt`; the shell
# exits the moment the agent is idle, done or blocked, so the caller is told
# at once. No screen-text counting ("TASK DONE"): only the agent's state.
name="$1"; mins="${2:-30}"
[ -z "$name" ] && { echo "usage: wait-agent.sh <name> [minutes]"; exit 2; }
# 1. See it start (a brief can take a moment to land). If it never shows
#    "working" within 60 s it may already have finished; go on to step 2.
herdr agent wait "$name" --until working --timeout 60000 >/dev/null 2>&1
# 2. Wait for it to stop: idle, done or blocked (herdr's default set).
#    An agy worker that hands a long command (docker build, e2e) to its own
#    background task shows idle/done while that task runs; its footer then
#    says "running". Keep waiting while it does.
deadline=$(( $(date +%s) + mins * 60 ))
footer_busy() {
  # agy reports idle for a moment between its own steps; while it works its
  # footer reads "esc to cancel" (idle: "? for shortcuts").
  herdr agent read "$name" --source visible 2>/dev/null | tail -8 | grep -qiE 'running|esc to cancel'
}
while :; do
  left=$(( deadline - $(date +%s) ))
  [ "$left" -le 0 ] && break
  herdr agent wait "$name" --timeout $((left * 1000)) >/dev/null 2>&1 || break
  state=$(herdr agent get "$name" | jq -r .result.agent.agent_status)
  if [ "$state" != "blocked" ] && footer_busy; then
    sleep 15   # a background task is still running; look again
    continue
  fi
  echo "$name: $state"
  [ "$state" = "blocked" ] && exit 3
  exit 0
done
echo "$name: still working after ${mins} min (timeout)"; exit 1
