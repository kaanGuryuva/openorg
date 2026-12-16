# OpenOrg

An organisation of AI agents for one person running several projects at
once, with a memory that keeps what they learn.

## How it is organised

```
~/projects/                  the organisation; a session here is the root assistant
├── org/                     shared by every project
│   ├── memory/              the root assistant's own memory (wiki, backlog, ideas)
│   ├── roles/ rules/        how assistants, architects and workers behave
│   ├── taste/               your design sense
│   └── settings.json        which model fills each role
├── brain/                   the engine and the shared slash commands
├── .agents/skills/           the openorg-setup skill (copied under .claude/skills/)
├── ops/                     background jobs, their status, the root inbox
└── work/
    ├── project-a/           a product made of several repos
    │   ├── org/memory/      project-a's own wiki, open questions, daily logs
    │   ├── org/roles/       its own roles, e.g. a security or devops architect
    │   ├── app/             a code repo (its own git)
    │   └── front/           another code repo
    └── project-b/           a single site or theme
        └── org/memory/
```

- **One assistant per project.** A session opened in `work/<project>/` is
  that project's assistant. It reads only its own memory, so its context stays
  small and what it learns stays with the project. A project can hold
  several code repos (an app, a front end, a monitoring service): they share
  the project's one memory, so a decision made in one is known in the others.
- **Architects inside a project.** A large project can add roles of its own:
  architects that each own a layer (security, devops, the app) and run their
  own workers. The assistant hands them jobs with `/handoff`.
- **The root assistant.** A session opened at `~/projects` itself looks after
  the whole organisation: the engine's health, the shared rules, moves
  across projects, and an overview of where each project stands. It does no
  project work itself.
- **They talk through files.** A project assistant hands a job to another
  project (`/handoff`), asks it something (`/talk`), or tells the root about a
  problem (`/notify-root`, into the root inbox). Shared rules live once in
  `org/` and every project imports them; a project's own rules add to them.
  `AGENTS.md` is the same file as `CLAUDE.md` for other agent CLIs.

## How it works

- **Assistant per project.** You talk to one assistant (Claude Code) in each
  project. It splits the work, hands it to workers (Claude subagents, or other
  models in herdr panes), and checks the result.
- **Memory that compiles itself.** Every session leaves a short daily log;
  a nightly run compiles the logs into a small wiki per project, keeps a
  list of open questions, and archives what is stale.
- **Independent review.** Plans and code are read by a fresh reviewer that
  has not seen the conversation, before code and before release.
- **Taste.** Your reactions to design work are collected and compiled into
  a taste file that designer agents read.

## Quick start

Setup is an agent skill, `openorg-setup`, that ships in this repository
(`.agents/skills/openorg-setup/SKILL.md`, with the same file under
`.claude/skills/` for Claude Code). There is no installer to run: your
agent reads the skill and does the setup with you.

Either tell your agent:

> Clone <this repository's URL> into ~/projects and set yourself up with its
> openorg-setup skill.

or do the first step yourself:

1. Clone this repository to `~/projects`:
   ```bash
   git clone <this repository's URL> ~/projects
   ```
2. Open Claude Code inside `~/projects` and say **"set me up"**.

Setup needs Claude Code, whichever agent starts it: it wires Claude Code's
hooks and commands, and the nightly jobs run on it. Run it from `~/projects`
itself, not from a project folder.

The skill checks what is installed (`python3 brain/engine/setup.py check`,
which you can also run yourself at any time), asks a few questions (your
name, language, whether you use the Antigravity CLI (Gemini) / `herdr`, and
which projects to bring in), shows a dry run of every change, and asks your
confirmation before `brain/engine/setup.py` writes anything.

**Projects live under `work/`.** The engine finds a project only at
`~/projects/work/<name>/`, so each project you bring in is moved there,
before setup creates its skeleton (so its repos are listed in the project's
`.gitignore`). Setup asks how each one should be laid out (its code repos in
sub-folders of a small project repo, recommended; or the memory inside the
code repo) before anything moves. Tools that point at the old folder (an
editor workspace, a local web server) need the new path.

## How to try it

Start small; this is how the system was built up on its author's machine.

1. **Set it up empty.** Run setup with no projects. You get the root
   assistant, the hooks and the nightly job, and nothing of yours moves yet.
2. **Bring in a light project first.** A small site or tool you are working
   on anyway. Use it for a week: does the wiki fill in, does the assistant
   stop asking what you already told it, do the nightly runs fit your usage
   limit?
3. **Then the rest, one at a time,** each when you next work on it, and your
   largest, most complex project last, once you trust how the memory
   behaves.

Not for you? `setup.py jobs --unload --apply` and `setup.py hooks --remove
--apply` take it out, and your projects move back with `mv` (see "How to
undo" below).

## Status

Early. The engine runs every day on its author's machine; guided setup via the
root assistant (the `openorg-setup` skill + `brain/engine/setup.py`) installs hooks,
commands, LaunchAgents, and projects on macOS.

## Requirements

macOS (launchd), [Claude Code](https://claude.com/claude-code),
python3 3.10+, git, [gitleaks](https://github.com/gitleaks/gitleaks)
(`brew install gitleaks`; the secret scans of `/release-check` and of
nightly memory pushes need it).

**Keep the organisation folder out of `~/Documents`, `~/Desktop`,
`~/Downloads` and iCloud or cloud-drive folders.** macOS privacy protection
keeps scheduled jobs out of them: the nightly run fails with "Operation not
permitted" and nothing else tells you. `~/projects` is fine; setup checks
this and stops.

Optional:
- [herdr](https://herdr.dev) (a terminal multiplexer for agent sessions; enables
  architects, `/talk` sessions, and `agy` worker panes).
- Google's Antigravity CLI (`agy`; it runs Gemini models), to run workers and
  reviewers on Gemini and
  spare the Claude limit.

## What setup changes on your machine

Every change is shown as a dry run first and backed up to
`~/.local/state/openorg/backups/<timestamp>/` before writing:

- **Settings (`org/settings.json`):** generated from a preset (`claude` or
  `claude-gemini`), plus private git repos for `org/memory/` and `org/taste/`.
- **Hooks in every Claude Code session, in any folder:** merges `Stop`, `SessionEnd` (daily logger), and
  `PreToolUse` (wiki guard) into `~/.claude/settings.json` without touching
  your own hooks; if `agy` is enabled, adds `openorg-logger` to
  `~/.gemini/config/hooks.json`. Outside `~/projects` the logger exits at
  once and the guard only checks the path of each edit.
- **Commands (`~/.claude/commands`):** linked to `brain/commands` (or
  per-file links if `~/.claude/commands` is already a folder).
- **Two LaunchAgents (`~/Library/LaunchAgents/`):** nightly compile at 04:00
  (a run missed while the Mac slept starts when it wakes)
  and daytime catch-up at 13:00 (`ops/jobs.md`).
- **Git commits in the memory's repo** record each nightly compile, including
  the daily session summaries in `org/memory/raw/`. These repos have no
  remote: back them up yourself, and if you ever push one, your session
  summaries go with it. If you add a private remote (e.g. a git server
  at home), list that repo under `maintenance` in `org/settings.json` as
  `"push_repos": ["<repo path>"]` (absolute, `~/`, or relative to the
  organisation folder): each night's commits are pushed there after a
  secret scan, and nothing else is ever pushed. **Never list a code
  repository** (in layout B the memory sits inside one): its unpushed
  commits and your session summaries would go with it.
  `brain/engine/push-memory.sh --dry-run` shows what would be pushed.
- **Secret masking** strips keys and tokens before logs or reports are written.
- **The `/brain` pane** (`.claude/skills/brain-status/`, a Claude Code mod: needs a
  Claude Code with mod support; loaded by Claude Code
  in sessions opened in `~/projects`; type `/brain`) shows each
  project's maintenance health and pending questions, the inbox count and
  background job status. Open `/handoff` jobs are listed by `ops/status.sh`.

### What it costs in Claude usage

All of it runs on your Claude account (with the Claude-only preset):

- a short summary of each session, at most every 10 minutes while you work
  and once at the end (the logger model, Haiku in the preset);
- one nightly compile per project with new logs, a few calls each (Sonnet),
  plus a weekly tidy and a 13:00 catch-up only when logs pile up;
- the work itself: the assistant does small jobs directly and hands larger
  steps to workers; with Claude-only workers each brief carries its own
  reading list, so delegation saves context, not usage. Gemini workers
  (`claude-gemini` preset) move that part off the Claude limit.

The rules also use Claude Code's own tools where present (`Monitor`,
`SendMessage`, `ListAgents`, `PushNotification`); without them the assistant
falls back to plain waiting and messages in the chat.

Each run writes its cost to the project's `org/memory/raw/launchd-maintain.log`.
For scale, on the author's machine (Opus at high effort, heavier than the
Claude-only preset's Sonnet): 83 compile calls averaged $1.13 each in
API-equivalent cost (median $0.85, highest $4.60); a night with new logs is
usually one call per project. On a subscription this comes out of your usage
limit rather than a bill.

### How to undo

- Unload and remove the scheduled jobs: `python3 brain/engine/setup.py jobs --unload --apply`
- Remove OpenOrg's hooks (keeps yours): `python3 brain/engine/setup.py hooks --remove --apply`
- Remove the commands link: `rm ~/.claude/commands` (if it is a symlink to `brain/commands`, or remove the individual command symlinks inside `~/.claude/commands/`)
- Your data stays where it is: `org/settings.json`, `org/memory/`,
  `org/taste/`, each project's `work/<name>/org/`, and machine state in
  `~/.local/state/openorg/`. Delete them only if you want the memory gone.
- Projects are moved back with `mv` like any folder.
- Previous copies of any modified files are in `~/.local/state/openorg/backups/`.

## Models

The rules name roles (worker, test, planner, reviewer, complex), never
models. `org/settings.json` says which provider and model fill each role.
Two presets ship in `brain/templates/settings/`:

- `claude.json` (default): **Claude only**. Every worker is a Claude
  subagent; nothing else to install.
- `claude-gemini.json`: Claude for the assistant, Gemini workers in herdr panes.

Setup writes `org/settings.json` from the preset you pick. Edit the model
names to whatever your accounts offer; models change often.

## Commands

Memory:

| Command | Does |
| --- | --- |
| `/brain-init` | build a project's first wiki from a read-only snapshot of its code |
| `/brain-load` | load the project's memory into the session |
| `/brain-log` | write this session's daily-log entry now |
| `/brain-maintain` | run the nightly compile now |
| `/brain-triage` | go through open questions: close the answered, route the rest |
| `/learn` | add an approved lesson to the project's rules |
| `/note` | keep deferred work and ideas for later |

Working together:

| Command | Does |
| --- | --- |
| `/goldfish` | independent review by a fresh reviewer: the plan before code, the code before release |
| `/handoff` | hand a job to its owner: another project, or an architect in this one |
| `/talk` | talk a small job over with another project's assistant |
| `/notify-root` | tell the root assistant something, as one inbox file |
| `/release-check` | before a tree goes to a public repo: a leak scan (secrets, names, memory traces, infrastructure) and a fresh reviewer |

Turkish is built in as a working language; English is the primary language
of the code and docs.

- **Tests:** see `brain/tests/README.md` to run the engine test suite.

## Story

When Andrej Karpathy shared his idea of a wiki that a language model keeps
for itself, my YouTube feed filled up with projects built on it within days.
Giving agents a long-term memory felt like a great idea at the time, and it
still does.

My first thought was to copy his setup. Then I decided to build my own
instead: making one myself would teach me far more about how agent systems
really work. While researching, I came across
[SimpleBrain](https://github.com/BuildGreatProducts/SimpleBrain), a much
easier system to understand. I started from it and grew it into what is
here: nightly maintenance that compiles each day's logs into a wiki, an
assistant per project, workers it delegates to, and shared rules for all of
them.

The last piece came from Google's elephant-and-goldfish model: the agent
that wrote a plan knows the whole conversation and fills gaps in its head,
while a fresh reviewer that has seen nothing ("the goldfish") reads only
what is written. That became `/goldfish`, and in my view it is one of the
most important parts of the project.

## Licence

MIT, see `LICENSE`.
