---
description: Build a project's first wiki from a read-only snapshot of its code
---

The project's memory folder `<M>` is resolved via `where.py`:
- If `--project <slug>` is passed (e.g. `/brain-init --project my-app`), run
  `python3 ~/projects/brain/engine/where.py "$HOME/projects/work/<slug>" --field memory`
  (or `work/<slug>` relative to the organisation root).
- Otherwise, run `python3 ~/projects/brain/engine/where.py "$PWD" --field memory`
  (e.g. `~/projects/work/<project>/org/memory`, or `~/projects/org/memory` for the root).

Nothing printed means the target folder is not in a project. Shared command: one
copy in `~/projects/brain/commands/`.

1. Find `<M>` with `where.py` (using `--project <slug>` if given, else `"$PWD"`).
   If nothing is printed, tell the user the target is not inside a project and stop.
2. Run:

   ```bash
   BRAIN_DIR="$M" python3 ~/projects/brain/engine/maintain.py --init
   ```

   (`--init` refuses if `wiki/` already has any pages.)
3. Read and briefly summarise the created `<M>/INDEX.md` and `<M>/wiki/now.md`
   for the user.
