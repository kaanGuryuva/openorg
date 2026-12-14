---
description: Pre-publish leak check for a tree about to go to a public repo: a deterministic scan plus a fresh reviewer; push approval is asked only when both are clean.
argument-hint: <tree to publish>
---

The owner is about to publish a tree to a public (open-source) repo and wants
a last check before the push (`/release-check`). Request: $ARGUMENTS

Several separate scans of one release each find what the previous one
missed; this command runs them as one. It never edits the tree, never
commits, never pushes.

## 1. Config and exceptions (outside the tree)

- Shared personal patterns: `~/projects/org/release-check.json` (owner
  names, worker names, own domains, internal hosts). Create it on first use
  from `org/settings.json` (owner, worker names) and what the owner tells
  you; show it to the owner. Leave out any `--config` whose file does not
  exist yet.
- The project's own: `<project>/org/release-check.json` (its domains,
  allowed e-mails and hosts, `exceptions` path). Create it on first use,
  from what the project's wiki and code say; show it to the owner.
- Exceptions file (outside the tree, e.g. `<project>/org/release-check-exceptions.json`):
  `[{"category", "file" (glob), "match" (text in the finding), "reason"}]`.
  A finding is only left in on purpose with a reason the owner gave or
  agreed to.

## 2. Scan

```
python3 ~/projects/brain/engine/release_check.py <tree> \
  --config ~/projects/org/release-check.json --config <project>/org/release-check.json \
  [--exceptions <file>] [--history] --report <project>/.scratch/release-check-<date>.md
```

`--history` when the tree is a git repo whose history will be published.
Exit 0 clean, 1 findings, 2 tool error (e.g. gitleaks missing: install it,
never skip it). Categories: secret, owner, memory-trace, infra, email,
host, hidden-file, image-metadata, comment-language, pattern.

Bring every open finding to the owner, grouped by category, each with your
view: fix it at the source (then rebuild the tree), or excuse it with a
reason. Hosts and e-mails that are plainly public (a vendor API, a test
domain) may be proposed as one batch of exceptions. Run again until the
result is `CLEAN`. Stale exceptions: propose removing them.

## 3. Fresh reviewer

Then run a reviewer with the `/goldfish` setup (fresh, has not seen the
conversation) and this brief:

> You are an independent reviewer of a tree about to be published as an
> open-source repo: <tree>. Read-only. Find: claims in README/docs that the
> code does not do; licence inconsistent across LICENSE, README and package
> manifests; CI workflows that will not run in the new repo (secrets,
> environments, branch names, paths); files the code or docs reference that
> are missing; images or assets without a licence or attribution; anything
> personal or internal the scan could not know (names, private context,
> internal decisions). Each finding: severity (critical / important / note),
> one sentence, rationale, file:line. Do not invent findings.

Bring every finding to the owner with your view, as in `/goldfish`.

## 4. Ready

Only when the scan is `CLEAN` and no reviewer finding is open, tell the owner
in one line: "release check clean (scan + review); ready for your push
approval." The push itself is the owner's decision.

Reply in the organisation's language (`language` in `org/settings.json`).
