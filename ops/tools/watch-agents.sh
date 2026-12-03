#!/bin/bash
# Read-only watcher for a project assistant, run under Claude Code's Monitor.
# Prints one line when a job's "Status" (older files: "Durum") changes or a named Claude session
# (an architect) in the project stops working. Gemini workers are not watched:
# their architect waits for them.
#
# Usage: watch-agents.sh <project dir>   e.g. ~/projects/work/<project>
P=${1:?project dir}
J=$P/org/memory/jobs
HERDR=$(command -v herdr || echo "$HOME/.local/bin/herdr")
WHERE="$(cd "$(dirname "$0")/../.." && pwd)/brain/engine/where.py"
JOB_PREFIX=$(python3 "$WHERE" msg watch_job_prefix 2>/dev/null)
ARCH_PREFIX=$(python3 "$WHERE" msg watch_arch_prefix 2>/dev/null)
JOB_PREFIX=${JOB_PREFIX:-"JOB: "}
ARCH_PREFIX=${ARCH_PREFIX:-"ARCHITECT: "}
snap_jobs() { grep -H -E '^- \*\*(Durum|Status)' "$J"/*.md 2>/dev/null | sed 's#.*/##' | sort; }
snap_arch() { "$HERDR" agent list 2>/dev/null | jq -r --arg p "$P" '.result.agents[] | select(.agent=="claude" and .name!=null and (.cwd|startswith($p))) | "\(.name) \(.agent_status)"' | sort; }
pj=$(snap_jobs); pa=$(snap_arch)
while true; do
  sleep 20
  cj=$(snap_jobs); ca=$(snap_arch) || true
  comm -13 <(echo "$pj") <(echo "$cj") | sed "s/^/$JOB_PREFIX/"
  comm -13 <(echo "$pa") <(echo "$ca") | grep -v ' working$' | sed "s/^/$ARCH_PREFIX/"
  pj=$cj; [ -n "$ca" ] && pa=$ca
done
