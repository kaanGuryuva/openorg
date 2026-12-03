---
description: Add an approved lesson to the project rules
argument-hint: "[optional: the rule, in your own words]"
---

The project's memory folder `<M>` is what
`python3 ~/projects/brain/engine/where.py "$PWD" --field memory` prints
(e.g. `~/projects/work/<project>/org/memory`, or `~/projects/org/memory` for the root);
nothing printed means this folder is not in a project. Shared command: one
copy in `~/projects/brain/commands/`. The project root `<P>` is the same
command with `--field project`.

The user has approved recording a rule. Add it to `<P>/org/rules/` (for the
root, `~/projects/org/rules/` holds the shared rules: say so before changing
one, as it binds every project).

## 1. Decide where it goes

Read the existing `org/rules/*.md` first. Most lessons are a sentence or a bullet
inside a rule that already exists — prefer that over a new file. Create a new
`org/rules/<slug>.md` only when the lesson genuinely does not fit any of them.

If it is project knowledge rather than agent behaviour, say so and use
`/note` instead. `org/memory/` holds what the project *is*; `org/rules/` holds how
agents *behave*.

## 2. Write it

State the rule as an instruction, and keep the evidence with it — the
incident or correction that produced it, dated. A new file gets the same
frontmatter as its neighbours (`name`, `description`). Do not invent
evidence; if you cannot point at what produced the rule, say so.

## 3. Wire it up

If you created a new file: where `<P>/org/rules/sync.sh` exists, run it and do
what it reports (it links the rule for both agents and names the
`CLAUDE.md` import and `org/rules/README.md` row to add). Without it, add the
`@org/rules/<file>` import to `<P>/CLAUDE.md` yourself.

Then tell the user in one line what you wrote and where.
