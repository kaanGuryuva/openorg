---
description: Load the Brain's persistent knowledge into the current session
---

The project's memory folder `<M>` is what
`python3 ~/projects/brain/engine/where.py "$PWD" --field memory` prints
(e.g. `~/projects/work/<project>/org/memory`, or `~/projects/org/memory` for the root);
nothing printed means this folder is not in a project. Shared command: one
copy in `~/projects/brain/commands/`.

Read the project's Brain and report what you now know:

1. `<M>/INDEX.md`
2. every file in `<M>/wiki/` (not `wiki/archive/`)
3. `<M>/QUESTIONS.md`, and `<M>/backlog.md` if it exists
4. any open note in `<M>/notes/` (not `notes/processed/`)
5. today's log in `<M>/raw/` if one exists

Then give the user a short briefing: where the project stands, anything in
flight, and how many open questions wait for them. Summarise the project, not
document by document.
