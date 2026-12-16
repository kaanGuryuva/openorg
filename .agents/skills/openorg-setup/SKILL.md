---
name: openorg-setup
description: Set up OpenOrg in a fresh clone, or bring a project into it. Use in the organisation's root session (the clone itself, not a project under work/) when `python3 brain/engine/setup.py check` fails, or the user says "set me up", "install OpenOrg" or "add my project".
---

# OpenOrg setup

Taken on by the root assistant when `python3 brain/engine/setup.py check` fails
at the start of a root session, or when the user says "set me up", "add my
project", or the like (in the organisation's language).

You talk with the user and decide; `brain/engine/setup.py` does every
mechanical write. Every mutating `setup.py` subcommand is a dry run by default:
always run the dry run first, show what it will change, and pass `--apply` only
after the user says yes.

## Before you start

- **Claude Code is required.** Setup wires Claude Code's hooks and commands
  and the nightly jobs call `claude -p`; another agent may read this skill
  and run the steps, but Claude Code must be installed and logged in.
- **Root session only.** Run this from the organisation root (the clone,
  e.g. `~/projects`), never from a project session under `work/<slug>/`.

## Never do

- Never edit the user's code.
- Never push anything or delete anything.
- Never write `~/.claude/settings.json` or `~/.gemini/config/hooks.json` directly
  — only through `brain/engine/setup.py hooks`.
- Never move a user's project folder without their explicit yes.

## Steps

### 1. Check

Run `python3 brain/engine/setup.py check` to see what is already in place and
what is missing. Share the summary in a few lines.

If `check` says the organisation folder is under `~/Documents`, `~/Desktop`,
`~/Downloads` or a cloud folder, stop here: explain that macOS blocks
scheduled jobs there, and have the user move the clone (for example to
`~/projects`) and reopen the session from the new place before anything else.

### 2. Know the user and write settings

Ask the user:
- Their name (the organisation owner).
- Their working language (`en` or `tr`).
- Whether they use only Claude Code (`claude` preset), or Claude Code plus
  Google's Antigravity CLI (`agy`, which runs Gemini models) and `herdr`
  (`claude-gemini` preset).
- Which projects they want to bring in (you will handle them in step 4).

Run the dry run:

```bash
python3 brain/engine/setup.py settings --owner "<name>" --language <en|tr> --preset <claude|claude-gemini>
```

Confirm with the user, then run again with `--apply`. This writes
`org/settings.json`, creates `org/memory/` and `org/taste/INDEX.md`, and
initialises each as its own private git repo.

Then check right away that the background model calls will work, before
anything depends on them (the first wiki in step 5, the logger, the nightly
run): run `claude -p --model <maintenance.model> --restricted "Reply OK"`
with the model from `org/settings.json`; for the logger, the same with
`<logging.summary_model>` when `logging.summary_provider` is Claude, or
`agy --model <logging.summary_model> --print="Reply OK"` when it is
`antigravity`. If either fails (a model this account does not have,
or a Claude Code without `--restricted`), fix the model names in
`org/settings.json` with the user, or have them update Claude Code, before
going on.

### 3. Wire hooks, commands, and scheduled jobs

Run each step as a dry run first, show the user what will change, and run with
`--apply` only after they confirm:

1. **Hooks:** `python3 brain/engine/setup.py hooks` (merges `Stop`, `SessionEnd`,
   and `PreToolUse` wiki-guard into `~/.claude/settings.json`, and
   `PostInvocation` into `~/.gemini/config/hooks.json` if `agy` is enabled).
2. **Commands:** `python3 brain/engine/setup.py commands` (links
   `~/.claude/commands` to `brain/commands`, or links individual command files if
   `~/.claude/commands` is already a folder).
3. **Jobs:** `python3 brain/engine/setup.py jobs` (writes `ops/jobs.md`, writes
   and loads the `04:00` and `13:00` LaunchAgents).

### 4. Bring projects in, one at a time

For each project the user wants to add:

1. **Choose the memory and git layout first:** explain both layouts and **recommend Layout A**:
   - **Layout A (Recommended) — Project folder is its own small repo:**
     `work/<slug>/` is a git repo holding `CLAUDE.md`, `AGENTS.md`, and `org/`;
     the code repository (or repositories) sit inside it as sub-folders
     (`work/<slug>/<repo>/`) and are listed in `work/<slug>/.gitignore`.
     Nightly maintenance commits never touch your code repository or its feature
     branches. Also fits products made of several repos.
   - **Layout B — Memory inside the code repo:**
     `work/<slug>/` is the code repository itself, with `org/memory/` inside
     it. Nightly maintenance commits only memory paths (`git commit -- <paths>`),
     and those commits land on whichever branch is currently checked out.
2. **Location (move into `work/`):** the engine finds projects only under
   `work/<slug>/`. Ask where the project currently lives, and tell the user where
   it goes based on the chosen layout:
   - **Layout A:** create `work/<slug>/` and move each code repository into a
     sub-folder `work/<slug>/<repo>/`.
   - **Layout B:** move the code repository itself to `work/<slug>/`.
   Give the user the `mkdir` / `mv` command and wait (or run it only on their
   explicit yes).
3. **Create the skeleton:** run the dry run first:

   ```bash
   python3 brain/engine/setup.py project <slug> --name "<Display name>" --layout <A|B>
   ```

   Confirm with the user, then run with `--apply`.
4. **Existing config files:** if `CLAUDE.md`, `AGENTS.md`, or `.gitignore`
   already existed in the project, `setup.py` left them untouched and wrote
   `org/BRAIN-SECTION.md`. Show `org/BRAIN-SECTION.md` to the user and merge it
   into their existing file(s) only on their yes.

### 5. First wiki

For each project brought in:

- **Layout B warning:** before running `--init` on a Layout B project, warn the
  user that the initial wiki commit (`INDEX.md`, `QUESTIONS.md`, `wiki/*.md`)
  will land on whichever branch is currently checked out, and offer to commit
  the rest of `org/` first (only on the user's explicit yes).
- Run `/brain-init --project <slug>` (or
  `BRAIN_DIR="work/<slug>/org/memory" python3 brain/engine/maintain.py --init`)
  to build its initial `wiki/now.md`, topic pages, and `INDEX.md`, and show the
  result to the user.

### 6. Verify

Run `BRAIN_DIR="<project>/org/memory" brain/engine/health.sh` for the root and
each project, plus `ops/status.sh`. Report the results to the
user.
