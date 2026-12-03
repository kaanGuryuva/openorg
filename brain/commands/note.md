---
description: Capture the preceding discussion: deferred work goes to org/memory/backlog.md, ideas and decisions to a note in org/memory/notes/; never to personal memory.
argument-hint: "[optional: topic hint]"
---

The project's memory folder `<M>` is what
`python3 ~/projects/brain/engine/where.py "$PWD" --field memory` prints
(e.g. `~/projects/work/<project>/org/memory`, or `~/projects/org/memory` for the root);
nothing printed means this folder is not in a project. Shared command: one
copy in `~/projects/brain/commands/`.

Capture the discussion immediately preceding this command. If `$ARGUMENTS`
is given, treat it as the topic to focus on.

**Deferred work ("we'll look later", or the like, in the organisation's language; a thing to do later)** goes to
`<M>/backlog.md`, if the project has one, as one line under "## Open":
`- YYYY-MM-DD · <area tags> · <what> (<files, if known>)`
(format: `~/projects/org/roles/assistant.md` §2). Tell the user the line, and stop.
Without a backlog, it becomes a note with status `deferred`.

**An idea, a decision, or anything needing longer context** becomes a note,
as below.

Write the note to
`<M>/notes/<YYYY-MM-DD>-<descriptive-slug>.md`
using today's date and a short kebab-case slug.

Structure:

```markdown
# <Topic>

**Status:** idea | deferred | todo | blocked | decision
**Date:** YYYY-MM-DD

## Context
## Intention
## Technical details
## Next step
```

Rules:

1. Do not invent anything. Only record what was actually discussed.
2. Do not update the wiki. `/brain-maintain` decides later whether a note
   becomes permanent knowledge.
3. Do not modify source code.
4. Keep it concise — this preserves deferred work and reminders, it is not a
   transcript.

Then tell the user the path of the note you created, in one line.
