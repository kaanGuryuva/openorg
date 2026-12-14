---
name: Delegate to Workers: how-to
description: The procedures behind delegate-to-workers.md: opening and onboarding agy panes, waiting, the agy --print fallback, the low-limit mode, closing panes. Read when you delegate, not at session start.
---

# Delegate to Workers: how-to

The rules are in `~/projects/org/rules/delegate-to-workers.md` (imported
every session); this file holds the procedures. Read it the first time you
delegate in a session. Rule numbers match that file.

## What this needs

herdr is needed only for `provider: agy` roles and for architects or `/talk`
(it carries their agent sessions, tabs, and waiting via
`org/bin/wait-agent.sh`). With every role on `provider: claude`, delegation
needs nothing but Claude Code.

## Rule 1: opening workers and sending a brief

**For `provider: agy`, the assistant opens the panes itself**, the first
time it delegates in a session (not at session start: many sessions
never delegate). If `herdr agent list` shows no `<worker name>` in this
workspace:

```
p=$(herdr pane split --current --direction right --cwd "$PWD" --no-focus | jq -r .result.pane.pane_id)
herdr agent start <worker name> --kind agy --pane "$p" -- --model <worker model>
# only when needed:
# r=$(herdr pane split "$p" --direction down --cwd "$PWD" --no-focus | jq -r .result.pane.pane_id)
# herdr agent start <complex name> --kind agy --pane "$r" -- --model <complex model>
```

When the assistant opens its first workers, it also names its own tab
so the owner can tell the tabs apart:
`herdr tab rename $(herdr pane current | jq -r .result.pane.tab_id) assistant`
(an architect's tab already carries its role name).

`--current` is the caller's own pane, so an architect (who runs in its
own tab, see `/handoff`) opens its workers inside that tab; they never
go into the assistant's tab.

`agent start` may return `agent_not_ready`: read the pane with
`herdr agent read <name> --source visible`. On a folder agy has not seen,
it asks "Do you trust the contents of this project?"; for the project
root answer with `herdr agent send-keys <name> Enter`, then
`herdr agent wait <name>` (no `--until`: idle, done or blocked). Onboard
each one opened (rule 2) and tell the owner in one line: "Opened <name> on
the right." (in the organisation's language). The owner does not open them
by hand.

Send a task with `herdr agent prompt <name> "<brief>"`. Right after it,
start **one** background shell (Bash `run_in_background`):
`~/projects/org/bin/wait-agent.sh <name> [minutes]`. It waits on the
agent's state only (sees it start, then waits for idle, done or
blocked) and exits the moment the worker stops, so you are told at
once; then read the result with `herdr agent read <name>`. Never write
your own wait loop, and never count "TASK DONE" on the screen: loops
that waited only for `idle`, or for a second "TASK DONE", missed
finished workers until the owner asked, and time was lost.

**For `provider: claude`**, call the `Agent` tool (`general-purpose`,
the role's `model`) with the brief; run it in the background when other
work can go on, and you are told when it finishes. There is no pane: every
brief carries the full reading list of rule 2, and the result is the
subagent's reply (a file only where the agy recipe also writes one).

## Rule 6: `agy --print` fallback

For an agy role when the session is not inside herdr (`herdr pane current`
fails) or the panes cannot be opened:
`agy --mode accept-edits --model <role model> --print="<brief>"` from the
project root, prompt attached with `=` and every other flag before it.
Print mode loads no directory rules, so such a brief carries the full
reading list from rule 2.

## Rule 10: when the Claude limit runs low

Either Claude Code limit past about 75%, or the owner says so:

- No architect sessions; the assistant and the owner work directly.
- The work goes to the agy workers (`worker` writes and investigates,
  `test` tests). They write files (`.scratch/*.md`), not chat; the
  assistant reads the file, spot-checks its claims in the code and reports.
- Reviews and judgement go to the `low-limit-reviewer` role: a different
  model from the one that wrote the work, lighter on the limit, and (when it
  runs in agy) on a separate limit from Claude Code's. The `reviewer` stays
  for when that limit is low too.
- Tests: only what changed, in the foreground; long runs and waits are
  background shells with one notice, not polling turns.
- Finish what is open, open nothing new, and say how much limit is left
  when a job would need more.

Several parallel Claude architects can take the limit near its end
quickly. When every role is a Claude subagent, this mode only makes the
work smaller; it cannot move it off the Claude limit: say so.

## Rule 11: closing agy sessions

Every agy session holds a lot of memory. The assistant and each architect
close the agy sessions they opened themselves:

- A one-off session (`gf-*` reviewers, a worker opened for a single brief)
  is closed as soon as its report is read.
- Persistent workers stay open while the job still has briefs for them;
  opening and closing per brief costs a fresh onboarding each time. They
  are closed when the job ends, or at the end of the session.

Close with `herdr pane close $(herdr agent get <name> | jq -r .result.agent.pane_id)`,
and only sessions you opened. Architect sessions are not closed by the
assistant: the owner watches them and closes them.

## Why these procedures

Persistent agents in herdr do not re-read the Brain for every task, talk
with the session, and can be watched. The assistant opens the panes itself
because panes opened by hand were forgotten and the fallback lost both
gains.
