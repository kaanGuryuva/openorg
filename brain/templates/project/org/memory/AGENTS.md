# Brain Instructions ({{name}})

This directory is the project's persistent memory.

It exists so that different AI sessions and different agents can continue work
on {{name}} without losing accumulated context. It describes the project; it
does not contain it.

Project-wide rules live in `../rules/`. Never copy a rule into this file; point
at it.

## Before working

1. Read `README.md`.
2. Read `INDEX.md`.
3. Read `wiki/now.md` (if it exists) and the relevant topic pages in `wiki/`.
4. Read `../rules/README.md` and every rule file listed there.
5. Treat the wiki as the project's persistent knowledge.

## Memory layers

- `raw/` — automatic daily summaries of ongoing work. Source material, not truth.
- `notes/` — deliberate, human-triggered notes: deferred work, ideas, reminders.
- `wiki/` — durable project knowledge. Short, clean, current.

Knowledge moves forward only through **maintenance**. No agent writes directly
to `wiki/`, `INDEX.md`, or `QUESTIONS.md` during ordinary work.

## During work

- Write one line starting with `[WIKI]` in your reply when you notice a durable
  decision, a stale wiki claim, or an important discovery.
- Never write sensitive keys, tokens, or passwords into the Brain.
