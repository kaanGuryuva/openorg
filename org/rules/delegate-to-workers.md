---
name: Delegate Sub-Tasks to Workers
description: In every project, sub-tasks go to the worker roles set in org/settings.json (agy agents in herdr panes, or Claude subagents); their claims are checked in the code; the main session plans, checks and reports
---

# Delegate Sub-Tasks to Workers

Shared by every project under `~/projects/work/`; each project's `CLAUDE.md`
imports it. The project assistant (`~/projects/org/roles/assistant.md`) and, inside a job
it owns, an architect (`~/projects/org/roles/architect.md`) run it.

## What this needs, and which models

herdr is needed only for `provider: agy` roles and for architects or `/talk`
(it carries their agent sessions, tabs, and waiting via
`org/bin/wait-agent.sh`). With every role on `provider: claude`, delegation
needs nothing but Claude Code.

This rule names **roles**, never models. Which provider and model fill a
role is the install's choice, in `~/projects/org/settings.json`
`workers` (set at install, edit any time). Read it the first time you
delegate in a session. The roles:

| Role | Does |
| --- | --- |
| `worker` | the default: design, writing code, multi-file changes, copy, small well-defined jobs |
| `test` | a test worker, when a job has tests to write: writes tests from the brief, in parallel with the code worker |
| `planner` | writes a plan |
| `reviewer` | independent reviews and `/goldfish`, a fresh session per review |
| `low-limit-reviewer` | reviews while the Claude Code limit is low (rule 10) |
| `complex` | **only** long, truly hard work the worker could not do well (deep root-cause bugs, long-horizon problems); slow, so say in one line why a job goes to it |

Each role has a `provider`:

- **`agy`**: a persistent agent in a herdr pane next to the session, called
  by the role's `name` (`<name>` below), started with the role's `model`.
- **`claude`**: a fresh Claude subagent (`Agent` tool) per brief. There is
  no pane: every brief carries the full reading list of rule 2, and the
  result is the subagent's reply (a file only where the agy recipe also
  writes one). Rule 2's "onboard once" and rule 11 apply to agy panes only.
  It uses Claude's limit; say so in one line when it matters (rule 10).

## Rules

1. **Delegate to workers by default.** Plan the job, give each step to the
   role that fits, check the result. Small, mechanical jobs the assistant may
   do itself (`org/roles/assistant.md`, "Default" and section 3). The `test` worker is opened beside the
   others when a job has tests to write; the `complex` worker only when needed.

   **For `provider: agy`, the assistant opens the panes itself**, the first
   time it delegates in a session (not at session start: many sessions
   never delegate). If `herdr agent list` shows no `<worker name>` in this
   workspace:

   ```
   p=$(herdr pane split --current --direction right --cwd "$PWD" --no-focus)   # → .result.pane.pane_id
   herdr agent start <worker name> --kind agy --pane <p> -- --model <worker model>
   # only when needed:
   # r=$(herdr pane split <p> --direction down --cwd "$PWD" --no-focus)
   # herdr agent start <complex name> --kind agy --pane <r> -- --model <complex model>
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
   `herdr agent wait <name>` (no `--until`: idle, done or blocked). Onboard each one opened (rule 2) and
   tell the owner in one line: "Opened <name> on the right." (in the organisation's language). The owner does not open them
   by hand.

   Send a task with
   `herdr agent prompt <name> "<brief>"`. Right after it, start **one**
   background shell (Bash `run_in_background`):
   `~/projects/org/bin/wait-agent.sh <name> [minutes]`. It waits on the
   agent's state only (sees it start, then waits for idle, done or
   blocked) and exits the moment the worker stops, so you are told at
   once; then read the result with `herdr agent read <name>`. Never write
   your own wait loop, and never count "TASK DONE" on the screen: loops
   that waited only for `idle`, or for a second "TASK DONE", missed
   finished workers until the owner asked, and time was lost.

   **For `provider: claude`**, call the `Agent` tool (`general-purpose`,
   the role's `model`) with the brief; run it in the background when other
   work can go on, and you are told when it finishes.
2. **Onboard each agy agent once, not every brief.** Its first prompt tells it to
   read, by absolute path, the project's `org/rules/` (every file), the role file
   in `org/roles/` that fits the work, the project memory's `INDEX.md` and
   `wiki/now.md`, under `org/memory/`, and for design work
   `~/projects/org/taste/INDEX.md`. Later briefs carry only the
   task, plus any file it must read for that task (the wiki page or decision
   it touches; for a theme, its `DESIGN.md`). A Claude subagent gets this
   whole list in every brief.
3. **Test runs go in the foreground.** Every brief that has the worker run
   tests says: run them in the foreground and wait for the result; never
   send a test run to the background. Workers that did were left with
   no report (a test server such as Playwright's run-server keeps the output
   pipe open), and the architect waited or ran the tests itself on Claude's
   limit. **Run only the tests of what changed**; the
   full suite runs once, before a push or deploy, never at the end of each
   step or job: it eats the limit.
3a. **Each brief stands alone and ends with a done marker:** the goal,
   absolute paths, the facts the owner gave (never invented ones), what is out of
   scope, and "end with TASK DONE and a short report: what changed, which
   files, what the owner should look at".
3b. **Design work goes through a design skill, if the install has one.** Every
   brief that asks for design, layout, motion, visual copy or a critique tells
   the agent to load the install's design skill and names the command that fits
   (`critique`, `polish`, `layout`, ...). A critique cites every quote and
   finding with `file:line` or a screenshot; a quote with neither is dropped
   as unverified. A report without the skill, or one marked DEGRADED, goes
   back to the agent.
4. **Check what a worker reports before passing it on.** Read the diff, run the
   project's own checks (type check, tests; never a dev server or a forbidden
   build), and verify every factual claim in the code. Workers, whatever the
   model, have reported things that were not true; tell the owner only what
   you checked. A wrong or incomplete result goes back to the same agent.
5. **The main session commits**, after checking and only when the owner asks, one
   commit per step, following the project's git rules.
6. **`agy --print` is the fallback** for an agy role when the session is not inside herdr
   (`herdr pane current` fails) or the panes cannot be opened:
   `agy --mode accept-edits --model <role model> --print="<brief>"` from the project root, prompt
   attached with `=` and every other flag before it. Print mode loads no
   directory rules, so such a brief carries the full reading list from rule 2.
7. **The main session does not do the workers' job.** When a role's
   provider is agy, a Claude subagent stands in only when the owner asks
   for one or the agy worker cannot do the task; say which, and why, in
   the reply. Not an exception but a lane: an **architect session** the
   assistant opens with `/handoff` (`~/projects/org/roles/architect.md`) is
   a Claude session by design; the architect delegates by these rules.
8. **Claude agent definitions cannot select an agy model.** Do not try to fix
   this in `.claude/agents/`; the delegation route is what changes.
9. **Model level: the one set in `org/settings.json`.** Code, research,
   tests, plans and small jobs go to their role at its set level.
   Independent reviews (`/goldfish` included) go to the `reviewer` role
   at its set level, never higher, in a fresh session per review that is not
   the session that wrote the plan. For any other job, a higher level than
   the one set only when the job truly needs it, with a one-line reason to the owner: it is slower and
   uses more of the limit.
10. **When the Claude limit runs low** (either Claude Code limit past about
    75%, or the owner says so):
    - No architect sessions; the assistant and the owner work directly.
    - The work goes to the agy workers (`worker` writes and investigates,
      `test` tests). They write files
      (`.scratch/*.md`), not chat; the assistant reads the file, spot-checks
      its claims in the code and reports.
    - Reviews and judgement go to the `low-limit-reviewer` role: a
      different model from the one that wrote the work, lighter on the
      limit, and (when it runs in agy) on a separate limit from Claude
      Code's. The `reviewer` stays for when that limit is low too.
    - Tests: only what changed, in the foreground; long runs and waits are
      background shells with one notice, not polling turns.
    - Finish what is open, open nothing new, and say how much limit is left
      when a job would need more.
    Several parallel Claude architects can take the limit near its end
    quickly. When every role is a Claude subagent, this mode only makes the
    work smaller; it cannot move it off the Claude limit: say so.
11. **Close the agy sessions you opened when their work is done.** Every agy
    session holds a lot of memory. The assistant and each architect close
    the agy sessions they opened themselves:
    - A one-off session (`gf-*` reviewers, a worker opened for a single
      brief) is closed as soon as its report is read.
    - Persistent workers stay open
      while the job still has briefs for them; opening and closing per
      brief costs a fresh onboarding each time. They are closed when the
      job ends, or at the end of the session.
    Close with `herdr pane close $(herdr agent get <name> | jq -r .result.agent.pane_id)`,
    and only sessions you opened. Architect sessions are not closed by
    the assistant: the owner watches them and closes them.

## Why

Sub-tasks go to workers to save the Claude limit and keep the main
session's context small; imported through each project's `CLAUDE.md`, the
rule survives context compaction (an assistant once forgot it after a
compaction and sent a day of work to a Claude subagent). Persistent agents
in herdr do not re-read the Brain for every task, talk with the session,
and can be watched. Worker reports have stated things the code did not bear
out, so claims are verified. The assistant opens the panes itself because
panes opened by hand were forgotten and the fallback lost both gains.
Design work without a design skill produced critiques quoting text
found in no project. Models are named only in `org/settings.json` because
they change (models have been retired and replaced within weeks) and an
install may not have the same ones. The rule lives in
`~/projects/org/rules/` so every project's assistant works the same way.
