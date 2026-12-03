# Brain & OpenOrg Section for {{name}}

Merge the relevant section below into your existing `CLAUDE.md`, `AGENTS.md`,
or `.gitignore` (this file is created when one of those files already existed so
your existing config is never overwritten).

## For CLAUDE.md

```markdown
## The Brain

`org/memory/` is the project's persistent memory (`{{path}}/org/memory/`).
Read `org/memory/INDEX.md` and `org/memory/wiki/now.md` at session start.
Never edit `org/memory/wiki/`, `INDEX.md`, or `QUESTIONS.md` directly; write a
`[WIKI]` line in your reply instead.

## Roles & Rules

The main Claude Code session here is the project assistant (`../../org/roles/assistant.md`).

@../../org/rules/delegate-to-workers.md
```

## For AGENTS.md

```markdown
## The Brain & Rules

`org/memory/` is the project's persistent memory (`{{path}}/org/memory/`).
Read `org/memory/INDEX.md` and `org/memory/wiki/now.md` before working. Never
write to `org/memory/wiki/` directly; write a `[WIKI]` line in your reply.
Shared rules live in `../../org/rules/` and project rules in `org/rules/`.
```

## For .gitignore

For Layout A (where code repositories sit as sub-folders of `{{path}}/`), add
these entries to `.gitignore` along with `/<repo>/` for each code repository
sub-folder:

```gitignore
!.claude/
.claude/settings.local.json
.keys/
.env
.env.*
.DS_Store
.scratch/
```
