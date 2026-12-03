# Brain Instructions (Organisation Root)

This directory is the root assistant's persistent memory.

It holds organisation-wide decisions, engine health, shared rules, and an
overview of where projects stand.

## Memory layers

- `raw/` — automatic daily summaries of root sessions. Source material, not truth.
- `notes/` — deliberate notes and deferred work.
- `wiki/` — durable organisation knowledge. Short, clean, current.

Only nightly maintenance writes to `wiki/`, `INDEX.md`, and `QUESTIONS.md`.
During ordinary work, write `[WIKI]` lines in your reply for durable facts and
decisions; maintenance picks them up.

## Before working

1. Read `INDEX.md`.
2. Read `wiki/now.md` if it exists.
3. Read `QUESTIONS.md`.
