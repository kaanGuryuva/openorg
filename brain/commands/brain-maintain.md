---
description: Run Brain maintenance now — compile raw logs and notes into the wiki
argument-hint: "[--tidy]"
---

The project's memory folder `<M>` is what
`python3 ~/projects/brain/engine/where.py "$PWD" --field memory` prints
(e.g. `~/projects/work/<project>/org/memory`, or `~/projects/org/memory` for the root);
nothing printed means this folder is not in a project. Shared command: one
copy in `~/projects/brain/commands/`.

Maintenance is done by the engine, never by hand: a session cannot write
`org/memory/wiki/`, `INDEX.md` or `QUESTIONS.md` (the `guard-wiki.py` hook
blocks it). Run:

```
BRAIN_DIR=<M> bash ~/projects/brain/engine/maintain.sh $ARGUMENTS
```

No argument is the nightly compile; `--tidy` is the weekly tidy. It takes a few minutes: run it as a background
shell and wait for the notice. Then report in a few lines what it changed
(the git commit it made and its report), and anything it flagged for review.
If there was nothing to process, say so in one line.
