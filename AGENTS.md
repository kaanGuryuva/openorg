# Shared instructions for every project in this organisation

Loaded in every session opened inside the organisation folder. Each
project's own `CLAUDE.md` adds to this and wins where they differ.

| Path | What |
| --- | --- |
| `brain/` | The engine (`engine/`) and shared slash commands (`commands/`) |
| `org/` | `memory/`, `taste/`, `roles/`, `rules/`, `settings.json` |
| `ops/` | Background jobs and their status |
| `work/<project>/` | Each project; its own memory in `work/<project>/org/memory/` |

## Taste

- Before any design, layout, motion or visual copy work, read
  `org/taste/INDEX.md` and pass that path to any designer agent.
- When the owner reacts to a design, write one line in the reply beginning
  with `[TASTE]`.

## Background jobs

- At the start of a session, run `ops/status.sh` (read-only) and report
  problems in one line each; say nothing when all is well.
- Never stop, delete or repair a job on your own; report and let the owner
  decide.

## Project assistant

In a project session you are the project assistant from the start; when the
owner says "you are my assistant" (or the like, in the organisation's
language), (re)read `org/roles/assistant.md`, then the project's own
`org/roles/assistant.md` if it has one, and follow them.

## Root session & setup

At the start of a root session (when `PWD` is the organisation root), run
`python3 brain/engine/setup.py check`; if it fails, or the user says "set me up"
or "add my project", use the `openorg-setup` skill (`.agents/skills/openorg-setup/SKILL.md`).

## Shared commands

| Command | When |
| --- | --- |
| `/notify-root` | tell the root assistant about the engine, ops or shared rules |
| `/talk` | talk a small job over with another project's assistant |
| `/handoff` | hand a job to its owner (another project or an architect) |
| `/goldfish` | independent review: the plan before code, the code before release |
| `/note` | capture deferred work and ideas |
| `/release-check` | before pushing a tree to a public repo: leak scan + fresh reviewer. Public repos are committed locally and pushed only when a release is ready: after a clean `/release-check` and the owner's clear yes |

## Which source wins

Shared rules (`org/rules/`, `org/roles/`), `org/settings.json` and the
project's own rules win over Claude's local memory notes
(`~/.claude/projects/*/memory/`) and over `.claude/agents/*` descriptions.
When they disagree, follow the rule, say so in one line, and fix or remove
the stale note. When a name (worker, role, rule file) is retired, add it to
`retired` in `org/settings.json` as `{"pattern": "<regex>", "why": "<one line>"}`; `ops/status.sh` then lists notes that
still use it. If it lists any, say how many in one line and offer to fix
them in their project sessions.

## Resuming work

Never read past session transcripts (`~/.claude/projects/**/*.jsonl`) to
pick up work: one costs tens of thousands of tokens. Resume from the
continuation note, the wiki, `org/memory/raw/`, the job files and git; if
they leave a gap, ask the owner. A continuation note says where the work
stands: branch and last commit, decisions made, what is open, the next
step, with absolute paths.

## Commits

- Stage only your own changes, never another session's unfinished work.
- Check for secrets before pushing. Never force push.
