---
description: Independent review: a fresh reviewer that has not seen the conversation reads the plan (before code) or the code (before staging/push/release); every finding goes to the owner.
argument-hint: [<plan / job>]
---

The owner wants a plan reviewed by an independent eye (`/goldfish`).
Request: $ARGUMENTS

Idea: Google's "elephant-goldfish" model (google/elephant-goldfish-model; hence
the name, thanks): the agent that wrote the plan and knows the conversation
fills in gaps in its head. An eye that has not seen the conversation sees only
what is written; unwritten assumptions stand out to it. The reviewer does not do
the work, does not change the plan; it only returns findings.

## When: two fixed points

A feature or critical job is reviewed twice, each time with a new, fresh
reviewer:

1. **Plan round: before code is written.** The reviewer reads the plan ("plan
   brief" below). In a large feature, this round can be split in two: at rough
   draft "is the approach right?", once the detailed plan is done "are the steps
   complete?".
2. **Code round: before staging / push / release, before full tests.** The
   reviewer reads the plan and the diff together ("code brief" below). After
   fixes are finished, the full test suite is run.

Also: when the owner asks; a tree going to a public repo also gets `/release-check`; data, schema, migration; security, keys, permissions;
bulk deletion / moving; `/handoff` brief. Not needed for small, reversible
work.

## 1. Write the plan (self-contained)

`<project>/org/memory/reviews/<YYYY-MM-DD>-<short-name>.md` (root:
`~/projects/org/memory/reviews/`; for a `/handoff` job, the job
file is enough). Contents: goal; steps; files to touch (absolute path); known
constraints and details given by the owner (verbatim); "done" criterion. No reference
to the conversation: do not write "as we discussed", what is not written does
not exist for the reviewer. Do not write secrets or keys.

## 2. Run the reviewer

Fresh context is mandatory: do not use this conversation, previous briefs, or
onboarded worker panes (they carry context).

- **Default: the `reviewer` role** (`org/settings.json` `workers.reviewer`).
  Best when its model differs from the one that wrote the work: it does not
  share its blind spots, and on another provider it spares Claude's limit.
  For `provider: agy`, open a **new, non-onboarded** session in herdr for
  each review (never a persistent worker pane, it carries context):
  ```
  p=$(herdr pane split --current --direction right --cwd <project root> --no-focus)
  herdr agent start gf-<short-name> --kind agy --pane <p> -- --model <reviewer model>
  ```
  Send the brief with `herdr agent prompt gf-<short-name> "<brief>"`, append
  "Write every finding, verbatim, to `<project root>/.scratch/gf-<short-name>.md`
  (that file only), then write TASK DONE". Wait with
  `~/projects/org/bin/wait-agent.sh gf-<short-name> 30` (never your own
  `--until idle`: an agy that finished may show `done`), then read the
  file, not the screen (panes are often narrow; the screen wraps and cuts).
  Delete the file once its findings are in the plan;
  close the session as soon as you read the report (delegation rule 11:
  `herdr pane close $(herdr agent get gf-<short-name> | jq -r .result.agent.pane_id)`). If herdr is unavailable: `agy --mode accept-edits
  --model <reviewer model> --print="<brief>"` (from the project root).
  For `provider: claude`: a fresh `Agent` subagent (`general-purpose`, not
  `fork`, the reviewer model) with the same brief and output file.
  Verify every claim by the reviewer in the code (delegation rule 4).
- **Backup**, only if the reviewer cannot be opened, its limit is exhausted, or
  its reply is unusable: another configured role on a different provider or
  model (e.g. `low-limit-reviewer`), else a fresh Claude subagent (`Agent`,
  `general-purpose`, not `fork`). State this in one line in the report.
  Preferably a different model from the writer.
- **Second eye on critical work (optional):** a second reviewer on another model
  in addition to the first, same brief.

Plan brief (use verbatim, fill in the path):

> You are an independent reviewer; you have not seen the conversation that
> wrote this plan. Read only this file and the code/files it points to:
> <plan path>. Do not execute the plan, do not modify any file. Find:
> unwritten assumptions; things assumed to exist that do not (file, function,
> field, setting — check in code); internal contradictions; missing steps;
> irreversible risks; mismatch between the "done" criterion and the plan. Trace
> every claim the plan makes about existing code ("X does this", "Y already
> exists") end-to-end in the code; the line existing is not enough, verify the
> behavior. If the project's own rules ask plans to end with a block that says
> what was measured, read or inferred, and this plan lacks it, report that as a
> finding. Each finding:
> severity (critical / important / note), one sentence, rationale, `file:line`
> or quote from the plan. Do not write findings without evidence. If there are
> no findings, say "no findings"; do not invent any.

Code brief (use verbatim, fill in the paths):

> You are an independent code reviewer; you have not seen the conversation that
> wrote this code. Read: plan <plan path>; diff `git diff <base>...<branch>`
> (<repo path>) and the files it touches. Do not modify any file, run read-only
> commands only. Find: places where the plan and code diverge (missing or
> unplanned added behavior); security (authorization, input validation, leaks);
> scenario bugs (edge cases, concurrency, error path); missing triggers (route,
> listener, queue, config — does the code exist but never run?); missing tests
> or tests that only test their own assumptions. Each finding: severity
> (critical / important / note), one sentence, rationale, `file:line`. Do not
> write findings without evidence. If there are no findings, say "no findings";
> do not invent any.

Fixes made after the code round (even if made by a subagent) are checked by the
main session by reading the diff; then the full test suite.

## 3. Bring to the owner (unfiltered)

Every finding, side by side with your own view:
`[critical] <finding> — My view: I agree, fixed it / I disagree, because …`.
Do not skip or soften any finding. Do not proceed to implementation while an
unresolved **critical** finding remains; the owner decides.

## 4. Record

Append the findings and the decisions made to the end of the plan file under
the heading "## Review". If a durable lesson emerged, write a `[WIKI]` line.

Reply to the owner in the organisation's language (`language` in `org/settings.json`).
