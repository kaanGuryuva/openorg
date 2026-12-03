# Brain engine (shared)

The owner's shared layer for every project. Project memory stays in each project's
own `org/memory/`; nothing project-specific lives here.

| Path | What |
| --- | --- |
| `engine/` | One copy of the Brain scripts; each project calls it with `BRAIN_DIR=<project>/org/memory` |
| (`../org/`) | Agent roles and rules live in `~/projects/org/`, not here |
| `templates/` | files `engine/setup.py` copies: settings presets, project and root skeletons, `ops/jobs.md` |
