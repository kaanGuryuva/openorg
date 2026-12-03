#!/bin/bash
# Brain health check — reports whether the system has silently stopped.
#
#   BRAIN_DIR=<project>/org/memory brain/engine/health.sh
#
# Read-only: changes nothing.

ENGINE=$(cd "$(dirname "$0")" && pwd)
cd "${BRAIN_DIR:?BRAIN_DIR is not set}" || exit 1
TODAY=$(date +%Y-%m-%d)
problems=0

msg() {
  python3 "$ENGINE/where.py" msg "$@"
}

report() { # report <ok|info|error> <text>
  case "$1" in
    ok)   echo "  ✓ $2" ;;
    info) echo "  · $2" ;;
    *)    echo "  ✗ $2"; problems=$((problems+1)) ;;
  esac
}

# Is a logger's wiring in place? Reports whether it can run, not whether it
# ran recently — prints the broken hook detail, or stays silent if sound.
wiring_broken() { # wiring_broken <hook-file> <logger-script> [expected-key]
  local hook=$1 script=$2 key=$3
  [ -f "$hook" ]   || { msg wiring_no_file "path=$hook"; return 0; }
  [ -f "$script" ] || { msg wiring_no_file "path=$script"; return 0; }
  [ -x "$script" ] || { msg wiring_not_exec "path=$script"; return 0; }
  grep -q "$(basename "$script")" "$hook" || { msg wiring_no_call "hook=$hook"; return 0; }
  # If the hook references an absolute script path, that file must exist.
  local path
  for path in $(grep -o '"/[^"]*\.sh"' "$hook" | tr -d '"'); do
    [ -x "$path" ] || { msg wiring_bad_script "hook=$hook" "path=$path"; return 0; }
  done
  if [ -n "$key" ] && ! grep -q "$key" "$hook"; then
    msg wiring_no_key "hook=$hook" "key=$key"; return 0
  fi
  return 1
}

echo
msg health_title "now=$(date '+%d %B %Y, %H:%M')"
echo

msg health_logging
if [ -f "raw/$TODAY.md" ]; then
  bytes=$(wc -c < "raw/$TODAY.md" | tr -d ' ')
  entries=$(grep -c '^## ' "raw/$TODAY.md" 2>/dev/null || echo 0)
  report ok "$(msg health_today_logged "entries=$entries" "bytes=$bytes")"
else
  if [ -n "$(find raw/processed -name "${TODAY}_*.md" -print -quit 2>/dev/null)" ]; then
    report ok "$(msg health_today_archived)"
  else
    report info "$(msg health_today_none)"
  fi
fi

# A logger's last write time is evidence in ONE direction only:
#
# Written recently: proven working.
# Silent for a long time: proves nothing. The state file updates only when that
# agent finishes a session in this folder, so silence can mean "agent unused"
# rather than "hook broken", and a script cannot tell them apart.
#
# Silence alone is therefore not an error. An error is being unable to run
# when needed: missing hook file, missing/non-executable script, or hook not
# calling the logger.
STATE="$HOME/.local/state/openorg/$(python3 "$ENGINE/where.py" --field id)"
# The Gemini (agy) logger is checked only when this install uses agy: some
# worker role has provider agy, or the logger summarises with antigravity.
# A Claude-only install has no ~/.gemini and must not report it broken.
USES_AGY=$(python3 - "$ENGINE" <<'PY' 2>/dev/null || echo yes
import sys
sys.path.insert(0, sys.argv[1])
import where
s = where.settings()
workers = s.get("workers") if isinstance(s.get("workers"), dict) else {}
logging = s.get("logging") if isinstance(s.get("logging"), dict) else {}
agy = any(isinstance(w, dict) and w.get("provider") == "agy" for w in workers.values())
agy = agy or logging.get("summary_provider") == "antigravity"
print("yes" if agy else "no")
PY
)
while IFS='|' read -r name state hook script key log; do
  [ -n "$name" ] || continue
  [ "$name" = Gemini ] && [ "$USES_AGY" = no ] && continue
  # Hooks live at user level.
  if reason=$(wiring_broken "$hook" "$ENGINE/$script" "$key"); then
    report error "$(msg health_logger_broken "agent=$name" "reason=$reason")"
    continue
  fi
  # A summariser that fails still writes raw text, so the log is the only
  # place a failure shows. The log gets a line only on trouble, so an error
  # counts only while no later run (a newer state file) has followed it.
  if [ -f "$STATE/$log" ] && ! [ "$STATE/$state" -nt "$STATE/$log" ] \
     && tail -1 "$STATE/$log" | grep -q "exited [1-9]\|error"; then
    detail=$(tail -1 "$STATE/$log" | cut -c1-140)
    report error "$(msg health_logger_error "agent=$name" "detail=$detail")"
    continue
  fi
  if [ -f "$STATE/$state" ]; then
    hours=$(( ($(date +%s) - $(stat -f %m "$STATE/$state")) / 3600 ))
    if [ "$hours" -lt 24 ]; then
      report ok "$(msg health_logger_ok "agent=$name" "hours=$hours")"
    else
      report info "$(msg health_logger_idle "agent=$name" "hours=$hours")"
    fi
  else
    report info "$(msg health_logger_never "agent=$name")"
  fi
done <<AGENTS
Claude|claude-state.json|$HOME/.claude/settings.json|logger/claude.sh|Stop|logger-claude.log
Gemini|gemini-state|$HOME/.gemini/config/hooks.json|logger/gemini.sh|PostInvocation|logger-gemini.log
AGENTS


echo
msg health_nightly
# launchd appends to the log on every run; old errors stay in the file.
# Inspect only the LAST run (from the last "Processing …" / "No unprocessed …"
# marker onward), never a fixed tail line count.
log=raw/launchd-maintain.log
legacy_commit=$(printf 'Bak\xc4\xb1m')
legacy_done=$(printf 'De\xc4\x9fi\xc5\x9fiklikler i\xc5\x9flendi')
last_commit=$(git log -1 --format='%cr' --grep="^Maintenance:\\|^${legacy_commit}:" 2>/dev/null)
last_commit_time=$(git log -1 --format='%ct' --grep="^Maintenance:\\|^${legacy_commit}:" 2>/dev/null)
log_time=0
[ -f "$log" ] && log_time=$(stat -f %m "$log")
newest=$log_time
[ -n "$last_commit_time" ] && [ "$last_commit_time" -gt "$newest" ] && newest=$last_commit_time
stale_h=$(( ($(date +%s) - newest) / 3600 ))
if [ "$newest" -gt 0 ] && [ "$stale_h" -ge "${HEALTH_STALE_HOURS:-26}" ]; then
  report error "$(msg health_last_stale "hours=$stale_h" "when=$(date -r "$newest" '+%d %b %H:%M')")"
elif [ -n "$last_commit_time" ] && [ "$last_commit_time" -gt "$log_time" ]; then
  report ok "$(msg health_last_manual "ago=$last_commit")"
elif [ -f "$log" ] && [ -s "$log" ]; then
  when=$(stat -f '%Sm' -t '%d %b %H:%M' "$log")
  last=$(awk '/^Processing [0-9]+ |^No unprocessed raw log/ {buf=""} {buf = buf $0 "\n"} END {printf "%s", buf}' "$log")
  if echo "$last" | grep -q "Maintenance failed"; then
    if echo "$last" | grep -q "max file descriptors"; then
      reason=$(msg health_reason_fd)
    elif echo "$last" | grep -qiE "oauth_not_allowed|authentication_error|token has expired|not logged in|please run /login|invalid api key|\b401\b|\b403\b"; then
      reason=$(msg health_reason_auth)
    elif echo "$last" | grep -q "weekly limit"; then
      reason=$(msg health_reason_limit)
    elif echo "$last" | grep -q "Operation not permitted"; then
      reason=$(msg health_reason_perm)
    else
      reason=$(msg health_reason_log)
    fi
    report error "$(msg health_last_failed "when=$when" "reason=$reason")"
  elif echo "$last" | grep -q "${legacy_done}\|Maintenance complete\|No unprocessed raw log"; then
    report ok "$(msg health_last_ok "when=$when")"
  elif ps eww -ax -o command= 2>/dev/null | grep "maintain.py" | grep -q "BRAIN_DIR=$BRAIN_DIR\( \|/\? \)"; then
    # The log has no outcome yet because this project's maintenance is running.
    report info "$(msg health_running "when=$when")"
  else
    report error "$(msg health_last_unclear "when=$when")"
  fi
elif [ -f "$log" ]; then
  report error "$(msg health_log_empty)"
else
  label_prefix=$(python3 -c 'import sys;sys.path.insert(0,sys.argv[1]);import where;print(where.identity()["label_prefix"])' "$ENGINE" 2>/dev/null)
  label_prefix=${label_prefix:-com.openorg.brain}
  plist="$HOME/Library/LaunchAgents/${label_prefix}.maintain.plist"
  if [ -f "$plist" ] && [ $(( ($(date +%s) - $(stat -f %m "$plist")) / 3600 )) -lt 26 ]; then
    report info "$(msg health_not_run_yet)"
  else
    report error "$(msg health_no_log)"
  fi
fi
[ -n "$last_commit" ] && msg health_last_commit "ago=$last_commit"

pending=$(ls raw/*.md 2>/dev/null | wc -l | tr -d ' ')
if [ "$pending" -gt 2 ]; then
  report error "$(msg health_pending_stuck "count=$pending")"
else
  report ok "$(msg health_pending_ok "count=$pending")"
fi
deferred=$(ls raw/deferred/*.md 2>/dev/null | wc -l | tr -d ' ')
[ "$deferred" -gt 0 ] && report info "$(msg health_deferred_sections "count=$deferred")"
stuck=$(python3 -c 'import json,os,sys
try: d=json.load(open(sys.argv[1]))
except Exception: sys.exit()
exists=lambda k: os.path.exists("notes/"+k)
print(" ".join(sorted(k for k,v in d.get("notes_seen",{}).items() if len(v)>=7 and exists(k))))
print(" ".join(sorted(k for k in d.get("deferred_notes",{}) if exists(k))))
print(" ".join("%s (%s/%s)" % (k, v.get("offset"), os.path.getsize("raw/"+k)) for k,v in sorted(d.get("raw",{}).items()) if os.path.exists("raw/"+k)))' "$STATE/maintain-cursor.json" 2>/dev/null)
old_notes=$(echo "$stuck" | sed -n 1p); pending_notes=$(echo "$stuck" | sed -n 2p); partial=$(echo "$stuck" | sed -n 3p)
[ -n "$old_notes" ] && report info "$(msg health_old_notes "names=$old_notes")"
[ -n "$partial" ] && report info "$(msg health_partial_raw "detail=$partial")"
[ -n "$pending_notes" ] && report info "$(msg health_deferred_notes "names=$pending_notes")"

echo
msg health_wiki_size
for f in wiki/*.md; do
  [ -f "$f" ] || continue
  name=$(basename "$f")
  budget=8000
  size=$(wc -c < "$f" | tr -d ' ')
  pct=$((size * 100 / budget))
  if [ "$size" -gt "$budget" ]; then
    report info "$(msg health_wiki_over "name=$name" "pct=$pct" "bytes=$size" "budget=$budget")"
  elif [ "$pct" -ge 80 ]; then
    report info "$(msg health_wiki_near "name=$name" "pct=$pct" "bytes=$size" "budget=$budget")"
  fi
done
archived=$(ls wiki/archive/*.md 2>/dev/null | wc -l | tr -d ' ')
[ "$archived" -gt 0 ] && msg health_wiki_archive "count=$archived"

echo
msg health_scorecard
# Counts, never verdicts. A secret finding is deliberately not ✗: it happened
# in the past and cannot be purged from the transcript, so ✗ would alarm forever.
if [ -f raw/scorecard.jsonl ] || [ -f raw/karne.jsonl ]; then
  python3 - "$ENGINE" <<'PY'
import collections, json, pathlib, sys
from datetime import datetime, timedelta

sys.path.insert(0, sys.argv[1])
import where

LEGACY_DESTRUCTIVE = {"checkout -- <yol>": "checkout -- <path>"}

cutoff = datetime.now() - timedelta(days=7)
secrets = collections.Counter()
over = measured = push = rows = 0
destructive = collections.Counter()

for fname, legacy in (("raw/scorecard.jsonl", False), ("raw/karne.jsonl", True)):
    p = pathlib.Path(fname)
    if not p.is_file():
        continue
    for raw_line in p.read_text(encoding="utf-8").splitlines():
        try:
            d = json.loads(raw_line)
            ts = d["zaman"] if legacy else d["time"]
            if datetime.fromisoformat(ts) < cutoff:
                continue
        except (ValueError, KeyError):
            continue
        rows += 1
        for k, n in (d.get("sir" if legacy else "secret") or {}).items():
            secrets[where.canonical_secret_type(k)] += n
        r = d.get("cevap" if legacy else "reply") or {}
        measured += r.get("olculen" if legacy else "measured", 0)
        over += r.get("esik_ustu" if legacy else "over_threshold", 0)
        g = d.get("git") or {}
        push += g.get("push", 0)
        for k, n in (g.get("yikici" if legacy else "destructive") or {}).items():
            destructive[LEGACY_DESTRUCTIVE.get(k, k)] += n

if not rows:
    print(where.msg("health_scorecard_empty"))
else:
    if secrets:
        items = ", ".join(
            f"{where.secret_label(k)} ×{n}"
            for k, n in secrets.items()
        )
        print(where.msg("health_scorecard_secrets", items=items))
    else:
        print(where.msg("health_scorecard_no_secrets"))
    if measured:
        pct = round(100 * over / measured)
        print(where.msg("health_scorecard_replies", measured=measured, over=over, pct=pct))
    trace = [f"push ×{push}"] if push else []
    trace += [f"{k} ×{n}" for k, n in destructive.items()]
    trace_str = ", ".join(trace) if trace else where.msg("health_git_none")
    print(where.msg("health_scorecard_git", trace=trace_str))
PY
else
  report info "$(msg health_scorecard_missing)"
fi

echo
msg health_history
if [ -d .git ] || [ -d ../.git ] || git rev-parse --git-dir >/dev/null 2>&1; then
  last=$(git log -1 --format='%h  %s  (%cr)' 2>/dev/null)
  report ok "$(msg health_git_ok "last=$last")"
  dirty=$(git status --porcelain | wc -l | tr -d ' ')
  [ "$dirty" -gt 0 ] && msg health_git_dirty "count=$dirty"
else
  report error "$(msg health_no_git)"
fi

echo
if [ "$problems" -eq 0 ]; then
  msg health_all_ok
else
  msg health_problems "count=$problems"
fi
echo
exit 0
