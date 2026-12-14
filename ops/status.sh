#!/bin/bash
# Background job status → STATUS.md. It never starts, stops or edits a job;
# the only file it writes is ops/STATUS.md (not tracked).
#   ~/projects/ops/status.sh        (prints and writes STATUS.md)
set -u
OPS="$(cd "$(dirname "$0")" && pwd)"
OUT="$OPS/STATUS.md"
NOW=$(date +%s)
problems=0
rows=""

row() { rows+="| $1 | $2 | $3 | $4 |"$'\n'; }

if [ ! -f "$OPS/jobs.md" ]; then
  # A fresh clone: nothing is scheduled until setup has run.
  echo "Not set up yet: no ops/jobs.md. Run python3 brain/engine/setup.py check, or say \"set me up\"."
  exit 0
fi
registered=$(awk '/^```jobs/{f=1;next} /^```/{f=0} f' "$OPS/jobs.md")

while IFS='|' read -r label project what log maxh; do
  label=$(echo $label); project=$(echo $project); what=$(echo $what); log=$(echo $log); log=${log/#\~/$HOME}; maxh=$(echo $maxh)
  [ -z "$label" ] && continue
  line=$(launchctl list | awk -v l="$label" '$3==l')
  if [ -z "$line" ] && [ "$maxh" = "ondemand" ]; then
    row "✅" "$label" "$project" "on demand · $what"; continue
  fi
  if [ -z "$line" ]; then
    row "⚠️" "$label" "$project" "not loaded"; problems=$((problems+1)); continue
  fi
  pid=$(echo "$line" | awk '{print $1}'); code=$(echo "$line" | awk '{print $2}')
  note="$what"; mark="✅"
  if [ "$code" != "0" ] && [ "$pid" = "-" ]; then mark="⚠️"; note="last exit $code · $what"; fi
  if [ "$log" != "-" ] && [ "$maxh" != "-" ] && [ "$maxh" != "ondemand" ]; then
    if [ -f "$log" ]; then
      age=$(( (NOW - $(stat -f %m "$log")) / 3600 ))
      if [ "$age" -gt "$maxh" ]; then mark="⚠️"; note="log not written for ${age}h (max ${maxh}h) · $note"
      elif grep -q "failed" <(tail -3 "$log"); then mark="⚠️"; note="last run failed · $note"; fi
    else
      plist="$HOME/Library/LaunchAgents/$label.plist"
      if [ -f "$plist" ] && [ $(( (NOW - $(stat -f %m "$plist")) / 3600 )) -lt "$maxh" ]; then
        mark="⏳"; note="not run yet · $what"
      else
        mark="⚠️"; note="log missing · $note"
      fi
    fi
  fi
  [ "$pid" != "-" ] && note="$note · running"
  [ "$mark" = "⚠️" ] && problems=$((problems+1))
  row "$mark" "$label" "$project" "$note"
done <<< "$registered"

# The owner and the job label prefix (org/settings.json identity, as where.identity()).
IFS=$'\t' read -r OWNER LABEL_PREFIX < <(python3 -c 'import sys;sys.path.insert(0,sys.argv[1]);import where;i=where.identity();print(i["owner"]+"\t"+i["label_prefix"])' "$OPS/../brain/engine" 2>/dev/null)
OWNER=${OWNER:-Owner}; LABEL_PREFIX=${LABEL_PREFIX:-com.openorg.brain}

# Any Brain job scheduled but not in jobs.md (other services are not tracked)
for plist in "$HOME"/Library/LaunchAgents/"$LABEL_PREFIX".*.plist; do
  [ -e "$plist" ] || continue
  label=$(basename "$plist" .plist)
  echo "$registered" | grep -q "^$label " || { row "❓" "$label" "?" "unregistered LaunchAgent"; problems=$((problems+1)); }
done

{
  echo "# Status"
  echo
  echo "*Checked: $(date '+%Y-%m-%d %H:%M')* · problems: $problems"
  echo
  echo "| | Job | Project | Note |"
  echo "| --- | --- | --- | --- |"
  printf "%s" "$rows"
} > "$OUT"
cat "$OUT"

WHERE="$OPS/../brain/engine/where.py"
msg() { python3 "$WHERE" msg "$@"; }

# Messages from project sessions to the root assistant (/notify-root)
inbox=$(find "$OPS/inbox" -maxdepth 1 -name '*.md' 2>/dev/null | wc -l | tr -d ' ')
[ "$inbox" -gt 0 ] && echo && msg status_inbox "count=$inbox"
# Open jobs handed over with /handoff (org/memory/jobs/*.md whose "Status:" (older files: "Durum:") is not done)
job_files=$(python3 "$WHERE" --list | while IFS= read -r p; do ls "$(python3 "$WHERE" "$p" --field memory)"/jobs/*.md 2>/dev/null; done)
jobs=$([ -n "$job_files" ] && echo "$job_files" | tr '\n' '\0' | xargs -0 grep -L -E '^- \*\*(Durum|Status):\*\* (bitti|done|kapand|iptal|closed|cancelled)' 2>/dev/null)
if [ -n "$jobs" ]; then
  echo
  count=$(echo "$jobs" | wc -l | tr -d ' ')
  msg status_open_jobs "count=$count"
  echo "$jobs" | sed "s|^$OPS/\.\./||; s|^$(cd "$OPS/.." && pwd)/||; s|^|  - |"
fi
# Maintenance deferrals (raw/deferred/) and notes offered on 7+ nights: info, not problems
deferrals=$(python3 "$WHERE" --list | while IFS= read -r p; do m=$(python3 "$WHERE" "$p" --field memory); id=$(python3 "$WHERE" "$p" --field id)
  n=$(ls "$m"/raw/deferred/*.md 2>/dev/null | wc -l | tr -d ' ')
  s=$(python3 -c 'import json,os,sys
try: d=json.load(open(sys.argv[1]))
except Exception: print("0 0 0"); sys.exit()
m=sys.argv[2]; ex=lambda k: os.path.exists(os.path.join(m,"notes",k))
print(sum(len(v)>=7 and ex(k) for k,v in d.get("notes_seen",{}).items()),
      sum(ex(k) for k in d.get("deferred_notes",{})),
      sum(os.path.exists(os.path.join(m,"raw",k)) for k in d.get("raw",{})))' "$HOME/.local/state/openorg/$id/maintain-cursor.json" "$m")
  set -- $s
  [ "$n" -gt 0 ] || [ "$1$2$3" != "000" ] && msg status_deferral_row "id=$id" "sections=$n" "notes=$2" "old=$1" "partial=$3"
done)
[ -n "$deferrals" ] && echo && msg status_deferrals_header && echo "$deferrals"
# Taste questions the compile could not settle (org/taste/QUESTIONS.md, "For <owner>")
taste_q=$(awk -v h="## For $OWNER" '/^## /{f=($0==h)} f&&/^- /{n++} END{print n+0}' "$OPS/../org/taste/QUESTIONS.md" 2>/dev/null)
[ "${taste_q:-0}" -gt 0 ] && echo && msg status_taste_questions "count=$taste_q"
# Notes that still use retired names ("retired" in org/settings.json): info, not problems
stale=$(python3 "$OPS/../brain/engine/stale_notes.py")
if [ -n "$stale" ]; then
  echo
  msg status_stale_notes "count=$(echo "$stale" | wc -l | tr -d ' ')"
  echo "$stale" | sed 's|^|  - |'
fi
exit 0
