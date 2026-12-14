---
description: Hand a job to its owner (another project's assistant, or an architect in the same project) through a job file.
argument-hint: [<project>] <job>
---

The owner is handing a job off to whoever will do it. There are two types of recipients:

- **Another project's assistant** ("send this to the website project", or the like, in the organisation's language).
- **An architect in the same project** ("send this to the security architect", or the like, in the organisation's language): the
  owner of a layer, a new Claude session opened with
  `~/projects/org/roles/architect.md` and the project's
  `org/roles/<architect>.md` file. The owner does not open architect sessions themselves;
  you open them, and the owner joins that session if they want.

Request: $ARGUMENTS

Difference from `/talk`: `/talk` is settling something together, and you wait.
`/handoff` is a transfer: the job now belongs to the receiving assistant, and
you return to your own work.

Projects: `python3 ~/projects/brain/engine/where.py --list` prints every
project root (today `~/projects/work/<project>/`); for root,
`~/projects`. If a project has a part with its own separate
assistant (e.g. a landing page → its `<project>-front` session), the job goes to it.

## 1. Target

Infer the target from the owner's words or the conversation. If unsure, ask in one
line. If the target is an architect in your own project, hand it off; if it is
work in your own project with no architect, do not hand it off, do it yourself.
An architect is a role the project's `org/roles/assistant.md` table marks as an
architect (in the organisation's language).

## 2. Job file (single source of truth)

Create in the receiving project (for an architect: in your own project):
`<memory>/jobs/<YYYY-MM-DD>-<short-name>.md`, where `<memory>` is
`where.py <project root> --field memory` (root: `~/projects/org/memory/jobs/`). The filename is the job's ID.

```
# <short title>

- **ID:** <YYYY-MM-DD>-<short-name>
- **Status:** open
- **From:** <sending project> assistant (<working directory>)
- **Owner:** <receiving project> assistant | <role> architect (<project>)

## Job

<what is requested, why; absolute paths, version/branch; details given by the owner,
no invention. Do not write secrets, keys, or passwords.>

## The owner's words

> <the owner's request, verbatim> — <YYYY-MM-DD HH:MM>

## Done when

<criterion>

## Log

- <YYYY-MM-DD HH:MM> <who>: handed off.
```

The brief must be self-contained: the receiving assistant does not see this
conversation.

## 3. Delivery

**For an architect recipient** instead of steps 1 and 2: architect sessions
need herdr; without it, an architect session is not available (handoff to
another project still works by job file alone). Each role has a single
persistent session (two if the owner wants). First check for an open session of that
role with `herdr agent list`:

- Open and idle (`idle`/`done`): write to it: "New job via `/handoff`: <job
  file>. Read and take it on."
- Open but busy: write "Status: queued" in the job file; when the architect
  finishes the current job, it picks up the next one itself. Tell the owner in one
  line.
- If not open, start a new session. Each architect opens in its own herdr tab
(multiple agents in a single tab cannot be tracked):

```
herdr tab create --cwd <project root> --label <role>   # → .result.root_pane.pane_id
herdr agent start <role> --kind claude --pane <p> -- --model "$(jq -r .roles.architect.model ~/projects/org/settings.json)"
```

(`<role>`: name of the role file, e.g. `security-architect`; if an open session
already has the same name, append `-2`; do not pass `--focus`, so the owner's screen
stays put.) The architect's workers are opened in its tab by splitting
the pane with `pane split --current`. First message: "You are <role> (in the
organisation's language). New job via `/handoff`: <absolute path of job file>.
Read and take it on." Tell the owner the tab's name. When the owner says "talk
to the architect" (or the like, in the organisation's language), this is also
the path (`/talk` is for another project).

For an assistant recipient:

1. `ListAgents` and `herdr agent list`: if there is an open assistant session at
   the target, write to it: "New job via `/handoff`: <absolute path of job
   file>. Read and take it on."
2. Otherwise open a session on the right as in `/talk` step 2 (the same rule
   for trust prompts applies); first message "You are my assistant." (in the
   organisation's language) and the line above.
3. If herdr is unavailable, the job file is enough: when the target session
   opens, `status.sh` shows it. Tell the owner in one line.

## 4. Sender's memory

Skip this step when handing off to an architect: the job is in the same project,
the job file is enough. When handing off to another project, write only one
marker line in your own reply:
`[WIKI] YYYY-MM-DD: <job> handed off to <project> → <job file path>; decisions live there.`
Decisions, briefs, or results about the job are not written to your own wiki.

## 5. If the job drags on (returned brief, approval, changes)

- If the owner says something about this job while talking with you ("okay, do it that way"),
  do not write it as your own decision: append it verbatim to the job file's
  "Log" (`- <date time> <owner> (from <sender> session): "<their words>"`) and have
  the receiving assistant check the file.
- If back-and-forth exceeds 2–3 rounds, suggest to the owner: "This job has dragged
  on, shall we talk directly in the <project> session?"

## 6. Receiving assistant or architect (when taking a job via this command)

An architect follows `~/projects/org/roles/architect.md`; the following also
applies to it.

- Read the job file; do the job yourself or delegate to a sub-role per your role
  (writer, designer, coder; for design, `org/taste/INDEX.md`, the delegation rule `org/rules/delegate-to-workers.md`).
- Append every step, question, and result to "Log". If a question for the owner is
  needed, write it in the file and ask in your own session.
- Decisions belonging to the owner (push, publish, delete, money, anything
  external-facing) are not transferred by handoff; ask the owner.
- Only you write durable results as `[WIKI]` lines for your own project
  (architect: in its own session, for its layer).
- When finished: "Status: done", a short result in "Log"; if the sending session
  is open, notify it in one line.

## 7. Report

One line to the owner: job file path, which session it went to (or is waiting).

Reply to the owner in the organisation's language (`language` in `org/settings.json`).
