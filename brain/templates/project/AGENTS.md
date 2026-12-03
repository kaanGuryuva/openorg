---
trigger: always_on
---

# {{name}} — Agent Instructions

Entry point for any agent that reads `AGENTS.md` under `{{path}}`. Claude Code
reads `CLAUDE.md` in this directory; both point at the same places.

## Rules

The project's operating rules are in **`org/rules/`**, the single canonical source.
Read every file listed in `org/rules/README.md` before working, as well as the
shared organisation rules in `../../org/rules/`.

## Roles

If the owner assigns you a role, read the matching file in `org/roles/` (or
`../../org/roles/`) before you start, and work inside it.

## The Brain

`org/memory/` is the project's memory. Read `org/memory/INDEX.md` first, and
`org/memory/wiki/now.md` (if it exists) before proposing to change how anything
works. `org/memory/AGENTS.md` is the protocol. Never write to `org/memory/wiki/`
during ordinary work.

When you notice something the Brain should hold, write one line in your reply
beginning with `[WIKI]`.
