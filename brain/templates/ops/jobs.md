# Background jobs

The engine's own scheduled jobs (`{{label_prefix}}.*`) and hooks. Agents report
problems; they never stop, delete or repair a job on their own.

Projects need no separate row below: one nightly job runs all projects in turn
(`brain/engine/nightly.sh` lists them from `where.py`).

`status.sh` reads the block below: `label | project | what | log | max hours since last log write (- = no check, ondemand = may be unloaded)`

```jobs
{{label_prefix}}.maintain | root | Nightly Brain maintenance, 04:00 in turn | {{org_root}}/org/memory/raw/launchd-maintain.log | 26
{{label_prefix}}.maintain-day | all | Day run 13:00: only projects with much raw waiting | ~/Library/Logs/brain-nightly.log | -
```
