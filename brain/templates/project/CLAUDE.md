# {{name}} — Claude Code Instructions

This file applies to every Claude Code session started anywhere under `{{path}}`.

## Repository map

| Path | What it is |
| --- | --- |
| `org/rules/` | The project's operating rules. Canonical source, tool-neutral. |
| `org/roles/` | Agent identities. A role binds one agent when assigned. |
| `org/memory/` | The project's persistent memory. Not source code. |

Add a row for each source directory or sub-repo as the project grows.

## The Brain

`org/memory/` is the project's memory: what has been decided, why, and where
things stand. It is not source code.

Read `org/memory/INDEX.md` first, then `org/memory/wiki/now.md` (once `/brain-init`
or the first nightly compile has created it). Before changing how something
works, read the matching topic page in `org/memory/wiki/`.

The code is the authority on what the system does right now; the Brain is the
authority on why it was built that way. Only nightly maintenance writes to
`org/memory/wiki/`, `INDEX.md`, and `QUESTIONS.md`. When you notice something
the Brain should hold — a decision, a stale wiki claim, a discovery — write one
line in your reply beginning with `[WIKI]`.

## Roles

The main Claude Code session in this folder is the project assistant by default
(no phrase needed; "you are my assistant" also works)
(`../../org/roles/assistant.md`, plus `org/roles/assistant.md` if present).
If the owner assigns another role, read the matching file in `org/roles/`.

## Rules

The project's rules live in `org/rules/`, imported below alongside the shared
organisation rules.

@../../org/rules/delegate-to-workers.md
