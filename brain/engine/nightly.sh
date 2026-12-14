#!/bin/bash
# The one nightly job: runs each project's maintenance in turn.
#   launchd: <label_prefix>.maintain, 04:00 (full run)
#            <label_prefix>.maintain-day, 13:00: nightly.sh --day
#   (label_prefix: identity in org/settings.json)
#   Day run: only projects whose unprocessed raw logs pass DAY_MIN_RAW
#   characters; no weekly tidy, no taste. (A flag, not the clock: a 04:00
#   run that launchd starts late after sleep is still the full run.)
#   by hand: nightly.sh [project-dir ...]   (default: every project with a Brain)
#
# Each project keeps writing to its own raw/launchd-maintain.log, because
# ops/status.sh, health.sh and the /brain pane read outcomes from there. So a
# failure is reported per project, and this script exits 0: a non-zero exit
# here would mark every project as failed in ops/status.sh.
set -u
# The organisation's root is two levels above this script (<root>/brain/engine).
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
WORK="$ROOT/work"
DAY=0
[ "${1:-}" = "--day" ] && { DAY=1; shift; }
# Every project with a Brain: the root and each work/<project>/ whose memory
# has maintain.sh; smallest wiki first, so a slow big project runs last.
PROJECTS=()
ENGINE_DIR="$ROOT/brain/engine"
while IFS= read -r line; do PROJECTS+=("${line#* }"); done < <(
  python3 "$ENGINE_DIR/where.py" --list | while IFS= read -r p; do
    m=$(python3 "$ENGINE_DIR/where.py" "$p" --field memory)
    echo "$(cat "$m"/wiki/*.md 2>/dev/null | wc -c | tr -d ' ') $p"
  done | sort -n)
[ "$#" -gt 0 ] && PROJECTS=("$@")

# A model call already stops at 30 minutes; this is the backstop for a project
# that hangs anywhere else, so the projects after it still get their turn.
LIMIT="${NIGHTLY_LIMIT_SECONDS:-5400}"
POLL="${NIGHTLY_POLL_SECONDS:-5}"

# Decided once, at the start: a run that crosses midnight stays on its night.
if [ "$(date +%u)" = "7" ]; then export BRAIN_TIDY_TONIGHT=1; else export BRAIN_TIDY_TONIGHT=0; fi
[ "$DAY" = 1 ] && export BRAIN_TIDY_TONIGHT=0
DAY_MIN_RAW="${DAY_MIN_RAW:-30000}"

stamp() { date '+%Y-%m-%d %H:%M:%S'; }

# Runs one command with the limit, appending its output to a log.
run_limited() {
  name="$1"; log="$2"; shift 2
  echo "$(stamp) $name: start"
  "$@" >> "$log" 2>&1 &
  pid=$!
  waited=0
  timed_out=0
  while kill -0 "$pid" 2>/dev/null; do
    if [ "$waited" -ge "$LIMIT" ]; then
      timed_out=1
      pkill -TERM -P "$pid" 2>/dev/null
      kill -TERM "$pid" 2>/dev/null
      break
    fi
    sleep "$POLL"
    waited=$((waited + POLL))
  done
  wait "$pid" 2>/dev/null
  code=$?
  if [ "$timed_out" = 1 ]; then
    echo "Maintenance failed: stopped by nightly.sh after ${LIMIT}s" >> "$log"
  fi
  echo "$(stamp) $name: end (exit $code, timed out: $timed_out)"
}

for project in "${PROJECTS[@]}"; do
  # The engine is called directly with BRAIN_DIR; no per-project wrapper.
  memory=$(python3 "$ENGINE_DIR/where.py" "$project" --field memory)
  if [ -z "$memory" ]; then
    echo "$(stamp) $project: no Brain found, skipped"
    continue
  fi
  log="$memory/raw/launchd-maintain.log"
  if [ "$DAY" = 1 ]; then
    raw=$(cat "$memory"/raw/*.md 2>/dev/null | wc -c | tr -d ' ')
    if [ "$raw" -lt "$DAY_MIN_RAW" ]; then
      echo "$(stamp) $project: day run skipped ($raw of $DAY_MIN_RAW raw characters)"
      continue
    fi
  fi
  run_limited "$project" "$log" env BRAIN_DIR="$memory" /bin/bash "$ENGINE_DIR/maintain.sh"
done

# Taste comes last, once the night's sessions are all logged. Skipped when
# projects are named by hand.
if [ "$#" -eq 0 ] && [ "$DAY" = 0 ]; then
  ENGINE="$(cd "$(dirname "$0")" && pwd)"
  run_limited taste "$HOME/Library/Logs/taste-nightly.log" \
    env PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 \
    python3 "$ENGINE/taste.py"
fi

# Push the night's commits of the repos listed in maintenance.push_repos
# (org/settings.json), limited to the repos of the projects this run covered.
REPOS=()
for project in "${PROJECTS[@]}"; do
  memory=$(python3 "$ENGINE_DIR/where.py" "$project" --field memory)
  top=$([ -n "$memory" ] && git -C "$memory" rev-parse --show-toplevel 2>/dev/null)
  [ -n "$top" ] && REPOS+=("$top")
done
if [ "$#" -eq 0 ] && [ "$DAY" = 0 ]; then
  top=$(git -C "$ROOT/org/taste" rev-parse --show-toplevel 2>/dev/null)
  [ -n "$top" ] && REPOS+=("$top")
fi
PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH" \
  /bin/bash "$ENGINE_DIR/push-memory.sh" --only ${REPOS[@]+"${REPOS[@]}"}
exit 0
