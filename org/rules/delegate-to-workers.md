---
name: Delegate Sub-Tasks to Workers
description: In every project, sub-tasks go to the worker roles set in org/settings.json (agy agents in herdr panes, or Claude subagents); their claims are checked in the code; the main session plans, checks and reports
---

# Delegate Sub-Tasks to Workers

Shared by every project; each project's `CLAUDE.md` imports it. The project
assistant (`~/projects/org/roles/assistant.md`) and, inside a job it owns,
an architect (`~/projects/org/roles/architect.md`) run it. **The
procedures (opening panes, waiting, fallback, low-limit mode, closing) are
in `~/projects/org/rules/delegate-to-workers-howto.md`: read it the first
time you delegate in a session.**

## Roles

This rule names roles, never models: provider and model per role are in
`~/projects/org/settings.json` `workers`; read it the first time you
delegate in a session.

| Role | Does |
| --- | --- |
| `worker` | the default: design, writing code, multi-file changes, copy, small well-defined jobs |
| `test` | writes tests from the brief, in parallel with the code worker, when a job has tests to write |
| `planner` | writes a plan |
| `reviewer` | independent reviews and `/goldfish`, a fresh session per review |
| `low-limit-reviewer` | reviews while the Claude Code limit is low (rule 10) |
| `complex` | **only** long, truly hard work the worker could not do well; slow, so say in one line why a job goes to it |

`provider: agy` is a persistent agent in a herdr pane, called by the role's
`name`; `provider: claude` is a fresh Claude subagent (`Agent` tool) per
brief, using Claude's limit (say so when it matters).

## Rules

1. **Delegate to workers by default.** Plan the job, give each step to the
   role that fits, check the result. Small, mechanical jobs the assistant may
   do itself (`org/roles/assistant.md`). For agy roles the assistant opens
   the panes itself, the first time it delegates, and waits only with
   `~/projects/org/bin/wait-agent.sh` (how-to, rule 1); never an own wait loop.
2. **Onboard each agy agent once, not every brief.** Its first prompt has it
   read, by absolute path: the project's `org/rules/` (every file), the
   fitting role file in `org/roles/`, the project memory's `INDEX.md` and
   `wiki/now.md` under `org/memory/`, and for design work
   `~/projects/org/taste/INDEX.md`. Later briefs carry only the task and
   any file it must read for it (the wiki page or decision it touches; for a
   theme, its `DESIGN.md`). A Claude subagent gets this whole list in every brief.
3. **Test runs go in the foreground.** Every brief that has the worker run
   tests says: run them in the foreground and wait; never in the background
   (workers that did were left with no report). **Run only the tests of what
   changed**; the full suite runs once, before a push or deploy.
3a. **Each brief stands alone and ends with a done marker:** the goal,
   absolute paths, the facts the owner gave (never invented ones), what is out
   of scope, and "end with TASK DONE and a short report: what changed, which
   files, what the owner should look at; every factual claim with its
   `file:line` or a quote".
3b. **Design work goes through the install's design skill, if any.** Every
   brief that asks for design, layout, motion, visual copy or a critique tells
   the agent to load that skill and names the command that fits (`critique`,
   `polish`, `layout`, ...). A critique cites every quote and finding with
   `file:line` or a screenshot; a quote with neither is dropped as unverified.
   A report without the skill, or marked DEGRADED, goes back.
4. **Check what a worker reports before passing it on.** Read the diff, run
   the project's own checks (never a dev server or a forbidden build), and
   verify every factual claim in the code; workers have reported things that
   were not true, so tell the owner only what you checked. Do not repeat a
   worker's reading: while it reads or researches, do not read the same
   material; when it reports, check each claim at the line or quote it
   cites. An uncited claim goes back for its source; a claim that something
   is absent is checked with a targeted search, not a re-read. A wrong or incomplete result goes back to the same agent.
5. **The main session commits**, after checking and only when the owner
   asks, one commit per step, following the project's git rules.
6. **`agy --print` is the fallback** when the session is not inside herdr or
   the panes cannot be opened (how-to, rule 6).
7. **The main session does not do the workers' job.** When a role's provider
   is agy, a Claude subagent stands in only when the owner asks for one or
   the agy worker cannot do the task; say which, and why, in the reply. An
   architect session opened with `/handoff` is a Claude session by design;
   the architect delegates by these rules.
8. **Claude agent definitions cannot select an agy model.** Do not try to fix
   this in `.claude/agents/`; the delegation route is what changes.
9. **Model level: the one set in `org/settings.json`.** Reviews (`/goldfish`
   included) go to the `reviewer` role at its set level, never higher, in a
   fresh session that did not write the plan. Any other job gets a higher
   level only when it truly needs it, with a one-line reason to the owner.
10. **When the Claude limit runs low** (past about 75%, or the owner says so):
    no architect sessions, work to the agy workers, reviews to
    `low-limit-reviewer`, finish what is open and open nothing new (how-to,
    rule 10).
11. **Close the agy sessions you opened when their work is done:** one-off
    sessions as soon as the report is read, persistent workers when the job
    or session ends; never architect sessions (how-to, rule 11).

## Why

Sub-tasks go to workers to save the Claude limit and keep the main session's
context small. Imported through each project's `CLAUDE.md`, this rule
survives context compaction (an assistant once forgot it after a compaction
and sent a day of work to a Claude subagent); the procedures live in the
how-to so every session does not carry them. Models are named only in
`org/settings.json` because they change and an install may not have the
same ones.
