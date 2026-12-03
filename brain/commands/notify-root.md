---
description: Tell the root assistant (~/projects) something about the Brain, ops, taste or the shared rules, as one inbox file.
argument-hint: <message>
---

The owner is sending a notification to the root assistant (responsible for the Brain
system, `~/projects` session). Message: $ARGUMENTS

1. Scope: Brain engine, nightly maintenance, hooks, `ops/`, `org/taste/`, shared
   rules. If the topic is only this project's work (code, design, a
   project-specific decision), tell the owner in one line that `/note` is more
   appropriate and wait for confirmation.
2. Write one file: `~/projects/ops/inbox/<YYYY-MM-DD-HHMM>-<project>-<short-title>.md`
   (`date '+%Y-%m-%d-%H%M'`; project = `python3 ~/projects/brain/engine/where.py "$PWD" --field id`, e.g. `work-<project>` or `root`):

   ```
   # <short title>

   - **Project:** <project>
   - **Branch:** <git branch, or ->
   - **Folder:** <working directory>
   - **Date:** <YYYY-MM-DD HH:MM>

   ## Message

   <the owner's message, verbatim>

   ## Context

   <2–5 lines: what was being worked on, relevant file/error/command. Do not
   write secrets, keys, or passwords.>
   ```
3. Touch nothing else: do not fix the engine, hooks, or settings yourself, do
   not commit. Tell the owner the filename in one line.

Reply to the owner in the organisation's language (`language` in `org/settings.json`).
