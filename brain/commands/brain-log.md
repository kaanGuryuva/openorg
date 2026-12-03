---
description: Force a raw daily-log entry for this session right now
---

The project's memory folder `<M>` is what
`python3 ~/projects/brain/engine/where.py "$PWD" --field memory` prints
(e.g. `~/projects/work/<project>/org/memory`, or `~/projects/org/memory` for the root);
nothing printed means this folder is not in a project. Shared command: one
copy in `~/projects/brain/commands/`.

Write a raw log entry for the work done in this session so far, without
waiting for the automatic logger.

Append to `<M>/raw/<today>.md` (create it with a
`# Daily Log — YYYY-MM-DD` heading if missing), using the current time:

```markdown
## HH:MM

### Work
### Decisions
### Changes
### Problems / Discoveries
### Open Questions
```

Omit any section with no real content. End the entry with a `---` line.

Not a transcript: record only what would matter to a future agent. Lines the
wiki should hold start with `[WIKI]`. Do not edit the wiki; nightly
maintenance does.
