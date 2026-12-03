---
description: Talk a small job over with another project's assistant, or ask it something, and settle it together; durable results go to that project's memory as [WIKI] lines.
argument-hint: <project> <topic / job>
---

The owner wants you to talk with another project's assistant. Request: $ARGUMENTS

The owner says this in different ways ("talk to that agent", "ask the assistant",
"ask <project>", or the like, in the organisation's language). All of them are
this command. "Ask" may
mean only asking a question and bringing back the answer; then the job is
shorter, but the steps are the same (find the open session first).

Projects: `python3 ~/projects/brain/engine/where.py --list` prints every
project root (today `~/projects/work/<project>/`); for root,
`~/projects`. If the project name is unclear, ask in one line.

## 1. Scope

- Small, finishable jobs: finding out a status, having something checked, a fix
  in the other project's own files, recording a decision in that project's
  memory.
- Decisions belonging to the owner (publish, delete, push to code repos, money,
  anything external-facing) are not made between you; both of you bring them to
  the owner.
- Code repos (the root `CLAUDE.md` lists them) belong to the owner: the other
  side does not push to them.

## 2. Find or open the other session

Opening or messaging another session needs herdr; without it, a `/talk` session
is not available (tell the owner to open a session in that project and give
them the message to paste).

1. **Look for an open session first; a new session is a last resort.** Check
   both:
   - `ListAgents` (if the list is long, also read the next pages using the
     `cursor` on the last line) and
   - `herdr agent list`.
   Matching criterion: the session's working directory is the project root **or
   any folder under it** (e.g. `work/<project>/<project>-app`,
   `work/<project>/app`). Do not search only for an exact folder match. The
   session name is also a hint (e.g. `<project>-be`, `<project>-front`).
   - If there is a match, write to it (`SendMessage` or `herdr agent prompt <name>`).
     Write even if it is busy; the message queues.
   - If there are multiple matches, pick the one best suited to the job (backend
     question → backend session); if unsure, ask the owner in one line.
   - If there is no match but you are unsure (the list errored, a session
     appeared "unreachable"): ask the owner in one line before opening a new session.
   - Open a new session only if there is no match at all, and say in the report
     "could not find an open session, opened a new one".
2. Otherwise open on the right:
   ```
   p=$(herdr pane split --current --direction right --cwd <project root> --no-focus)   # → .result.pane.pane_id
   herdr agent start <short-name> --kind claude --pane <p>
   ```
   If `agent_not_ready` is returned, read the screen (`herdr agent read <name> --source visible`).
   Trust/permission prompt: if the opened folder is under ~/projects/,
   answer "yes" yourself only to these two and state it in one line in the
   report: "Do you trust the files in this folder?" and
   "Allow external CLAUDE.md file imports?". Any other prompt (command
   permission, an unfamiliar prompt) or a folder outside ~/projects, **do not
   approve yourself**; ask the owner in one line, continue once they approve.
3. If herdr is unavailable (`herdr pane current` errors): tell the owner to open a
   session in that project and give them the message to paste.

One line to the owner: which session you are talking to and the pane's location if they
want to watch.

## 3. Brief

In a newly opened session, the first message starts with "You are my assistant."
(in the organisation's language).
The brief must be self-contained:

- **From:** "Note from the <your project name> assistant".
- **What:** goal and description of the finished state; absolute paths; details
  given by the owner (no invention).
- **Boundaries:** what is out of scope; decisions belonging to the owner are asked of
  them.
- **Memory:** if there is a durable result (decision, fix, status), the other
  side writes it in its reply as a `[WIKI] YYYY-MM-DD: ...` line. A project's
  memory learns only from its own session; a `[WIKI]` line concerning another
  project should be written in it, not in you. You also write the ones for your
  own project in your own reply.
- **End:** "Give a short report at the end and write TASK DONE."

## 4. Wait and read

Do not set up a polling loop in the conversation. As soon as you send the
message, start `~/projects/org/bin/wait-agent.sh <name> [minutes]` in the
background (Bash `run_in_background`); it finishes and notifies when the other
side stops. Then `herdr agent read <name> --source recent`. If the screen reads
empty, read once more; if still unreadable, tell the owner, do not guess. If the
other side asks a question, answer from the brief, wiki, or code; only bring
to the owner what belongs to the owner.

## 5. Verify

Verify what the other side says before relaying it to the owner: `git log`,
`git status -sb`, `git fetch` for commit/push claims; the file itself for file
claims. If a `[WIKI]` line was written, verify that the logger captured it
(`<memory>/raw/<today>.md`, `<memory>` from `where.py <project root> --field memory`).
State what you could not verify as such.

## 6. Close and report

- Close the session you opened with this command when the job is done
  (`herdr agent prompt <name> "/exit"`). Do not touch a session opened by the owner
  or someone else.
- Short report to the owner in the organisation's language: what was discussed, what was done, what you
  verified, what awaits their decision.

Reply to the owner in the organisation's language (`language` in `org/settings.json`).
