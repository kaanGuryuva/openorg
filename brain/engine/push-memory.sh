#!/bin/bash
# After maintenance: push the night's commits of the repos the owner lists in
# org/settings.json "maintenance": {"push_repos": [...]} (absolute, ~/, or
# relative to the organisation root). Nothing else is ever pushed: never list
# a code repository. Off when the list is missing or empty.
#   push-memory.sh [--dry-run] [--only <repo-dir> ...]
# With --only (nightly.sh passes the repos of the projects it ran), only listed
# repos among those are pushed; --only with no repos pushes nothing. Per repo: skipped unless it is a git top-level,
# without an upstream, or when nothing is ahead. The outgoing commits are
# scanned with gitleaks first; a finding, or gitleaks missing, skips the push.
# Never forces. An unreachable remote is one log line; the next run retries.
set -u
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
stamp() { date '+%Y-%m-%d %H:%M:%S'; }
DRY=0; ONLY=0; ARGS=()
for a in "$@"; do
  case "$a" in
    --dry-run) DRY=1 ;;
    --only) ONLY=1 ;;
    *) ARGS+=("$a") ;;
  esac
done
[ "$ONLY" = 1 ] || [ "${#ARGS[@]}" -eq 0 ] || { echo "$(stamp) push: repo arguments need --only; nothing pushed"; exit 0; }
# Listed repos (resolved real paths), filtered by the arguments if any; one per line.
repos=$(python3 - "$ROOT" "$ONLY" ${ARGS[@]+"${ARGS[@]}"} <<'PY'
import json, os, sys
root, only, args = sys.argv[1], sys.argv[2] == "1", sys.argv[3:]
try:
    m = json.load(open(os.path.join(root, "org", "settings.json"))).get("maintenance") or {}
    if not isinstance(m, dict):
        raise ValueError("maintenance is not an object")
except Exception as err:
    print(f"!org/settings.json unreadable ({err}); nothing pushed")
    sys.exit()
if "push_repos" not in m:
    if m.get("push") is True:
        print("!maintenance.push is replaced by maintenance.push_repos (a list of repos); nothing pushed")
    sys.exit()
lst = m["push_repos"]
if not isinstance(lst, list):
    print("!maintenance.push_repos must be a list of repo paths; nothing pushed")
    sys.exit()
def real(p):
    p = os.path.expanduser(p)
    return os.path.realpath(p if os.path.isabs(p) else os.path.join(root, p))
want = {real(a) for a in args}
for p in lst:
    if not isinstance(p, str) or not p.strip():
        print(f"!push_repos entry is not a path: {p!r}")
        continue
    r = real(p)
    if not only or r in want:
        print(r)
PY
)
[ -n "$repos" ] || exit 0
export GIT_SSH_COMMAND="ssh -o BatchMode=yes -o ConnectTimeout=15"
export GIT_TERMINAL_PROMPT=0
while IFS= read -r repo; do
  case "$repo" in "!"*) echo "$(stamp) push: ${repo#!}"; continue ;; esac
  name=$(basename "$repo")
  top=$(git -C "$repo" rev-parse --show-toplevel 2>/dev/null)
  if [ -z "$top" ] || [ "$(python3 -c 'import os,sys;print(os.path.realpath(sys.argv[1]))' "$top")" != "$repo" ]; then
    echo "$(stamp) push $name: $repo is not a git repository's top folder, skipped"; continue
  fi
  git -C "$repo" rev-parse --abbrev-ref '@{u}' >/dev/null 2>&1 || { echo "$(stamp) push $name: no upstream, skipped"; continue; }
  # Push where the branch tracks (its upstream remote and branch), the same
  # range gitleaks scans; never a guessed "origin".
  branch=$(git -C "$repo" symbolic-ref -q --short HEAD) || { echo "$(stamp) push $name: detached HEAD, skipped"; continue; }
  remote=$(git -C "$repo" config "branch.$branch.remote")
  merge=$(git -C "$repo" config "branch.$branch.merge")
  ahead=$(git -C "$repo" rev-list --count '@{u}..HEAD' 2>/dev/null || echo 0)
  [ "$ahead" -gt 0 ] || { echo "$(stamp) push $name: up to date"; continue; }
  if ! command -v gitleaks >/dev/null 2>&1; then
    echo "$(stamp) push $name: gitleaks missing, not pushed ($ahead commit(s))"; continue
  fi
  if ! gitleaks detect --source "$repo" --no-banner --redact --log-opts='@{u}..HEAD' >/dev/null 2>&1; then
    echo "$(stamp) push $name: gitleaks found something in $ahead outgoing commit(s), not pushed"; continue
  fi
  if [ "$DRY" = 1 ]; then
    echo "$(stamp) push $name: would push $ahead commit(s) (dry run)"; continue
  fi
  if out=$(git -C "$repo" push -q "$remote" "HEAD:$merge" 2>&1); then
    echo "$(stamp) push $name: pushed $ahead commit(s)"
  else
    echo "$(stamp) push $name: push failed, will retry next run: $(echo "$out" | tail -1)"
  fi
done <<< "$repos"
exit 0
