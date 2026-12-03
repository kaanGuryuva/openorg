#!/usr/bin/env python3
"""OpenOrg setup helper: checks install state and performs mechanical writes.

Every mutating subcommand is a dry run by default and changes nothing without
`--apply`. Files overwritten or removed are backed up first to
`~/.local/state/openorg/backups/<timestamp>/`.
"""
import argparse
import json
import os
import plistlib
import pwd
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

if sys.version_info < (3, 10):
    sys.exit("setup.py requires Python 3.10 or newer")

ENGINE = Path(__file__).resolve().parent
sys.path.insert(0, str(ENGINE))
import where  # noqa: E402

ORG_ROOT = Path(where.ORG_ROOT).resolve()


# macOS privacy protection (TCC) keeps launchd jobs out of these folders: a
# nightly run there fails with "Operation not permitted" and nothing says so
# (it happened twice on the author's machine before everything moved to
# ~/projects). Granting /bin/bash Full Disk Access also works, but is broad.
PROTECTED = ("Documents", "Desktop", "Downloads", "Library/Mobile Documents",
             "Library/CloudStorage")


def protected_folder(path=None):
    """The protected home folder the organisation root sits in, or None."""
    home = Path(os.path.expanduser("~")).resolve()
    root = Path(path or ORG_ROOT).resolve()
    for name in PROTECTED:
        base = (home / name).resolve()
        if root == base or base in root.parents:
            return "~/" + name
    return None
TEMPLATES = ORG_ROOT / "brain" / "templates"

CLAUDE_LOGGER = str(ENGINE / "logger" / "claude.sh")
GEMINI_LOGGER = str(ENGINE / "logger" / "gemini.sh")
GUARD_WIKI = str(ENGINE / "guard-wiki.py")
NIGHTLY_SH = str(ENGINE / "nightly.sh")


def _real_home():
    return Path(pwd.getpwuid(os.getuid()).pw_dir).resolve()


def _is_real_home():
    return Path.home().resolve() == _real_home()


def _state_root():
    return Path.home() / ".local" / "state" / "openorg"


def _backup_stamp():
    base = time.strftime("%Y-%m-%dT%H-%M-%S")
    backups = _state_root() / "backups"
    stamp = base
    i = 1
    while (backups / stamp).exists():
        stamp = f"{base}-{i}"
        i += 1
    return stamp


def _backup(path, stamp):
    path = Path(path)
    if not path.exists() and not path.is_symlink():
        return None
    home = Path.home().resolve()
    resolved = path.parent.resolve() / path.name
    if resolved.is_relative_to(home):
        rel = Path("home") / resolved.relative_to(home)
    elif resolved.is_relative_to(ORG_ROOT):
        rel = Path("org_root") / resolved.relative_to(ORG_ROOT)
    else:
        rel = Path(path.name)
    dst = _state_root() / "backups" / stamp / rel
    dst.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink():
        if dst.exists() or dst.is_symlink():
            dst.unlink()
        os.symlink(os.readlink(path), dst)
    elif path.is_dir():
        shutil.copytree(path, dst, symlinks=True)
    else:
        shutil.copy2(path, dst)
    return dst


def _uses_agy(settings):
    if not isinstance(settings, dict):
        return False
    workers = settings.get("workers")
    if isinstance(workers, dict) and any(
        isinstance(w, dict) and w.get("provider") == "agy" for w in workers.values()
    ):
        return True
    logging = settings.get("logging")
    return isinstance(logging, dict) and logging.get("summary_provider") == "antigravity"


def _read_json_strict(path):
    """Return (data_dict, error_message). Missing file -> ({}, None)."""
    path = Path(path)
    try:
        if not path.exists():
            return {}, None
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return None, f"{path}: unreadable or invalid JSON ({exc})"
    if not isinstance(data, dict):
        return None, f"{path}: expected a JSON object at top level"
    return data, None


def _write_json(path, data, stamp):
    path = Path(path)
    _backup(path, stamp)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _git_init_and_commit(repo_dir, files_to_add, message):
    repo_dir = Path(repo_dir)
    if not files_to_add:
        return
    if not (repo_dir / ".git").exists():
        subprocess.run(["git", "init", "-q"], cwd=repo_dir, check=True)
    subprocess.run(["git", "add", "--", *files_to_add], cwd=repo_dir, check=True)
    staged = subprocess.run(["git", "diff", "--cached", "--quiet", "--", *files_to_add], cwd=repo_dir)
    if staged.returncode == 0:
        return
    email = subprocess.run(["git", "config", "user.email"], cwd=repo_dir, capture_output=True, text=True)
    cmd = ["git"]
    if not email.stdout.strip():
        cmd += ["-c", "user.name=OpenOrg", "-c", "user.email=openorg@local"]
    cmd += ["commit", "-qm", message, "--", *files_to_add]
    subprocess.run(cmd, cwd=repo_dir, check=True)


def _render(text, subs):
    for key, val in subs.items():
        text = text.replace("{{" + key + "}}", val)
    return text


def _hook_commands(group):
    if not isinstance(group, dict):
        return []
    hooks = group.get("hooks")
    if not isinstance(hooks, list):
        return []
    return [h.get("command", "") for h in hooks if isinstance(h, dict) and isinstance(h.get("command"), str)]


def _matches_script(cmd, script_path):
    if script_path in cmd:
        return True
    try:
        return script_path in shlex.split(cmd)
    except ValueError:
        return False


def _desired_claude_hooks():
    return {
        "Stop": {
            "hooks": [{"type": "command", "command": shlex.quote(CLAUDE_LOGGER), "timeout": 200}],
            "_script": CLAUDE_LOGGER,
        },
        "SessionEnd": {
            "hooks": [{"type": "command", "command": shlex.quote(CLAUDE_LOGGER), "timeout": 30}],
            "_script": CLAUDE_LOGGER,
        },
        "PreToolUse": {
            "matcher": "Edit|Write|MultiEdit|NotebookEdit|Bash",
            "hooks": [{"type": "command", "command": f"python3 {shlex.quote(GUARD_WIKI)}", "timeout": 10}],
            "_script": GUARD_WIKI,
        },
    }


def _desired_gemini_hook():
    return {
        "enabled": True,
        "PostInvocation": [{"type": "command", "command": shlex.quote(GEMINI_LOGGER), "timeout": 120}],
    }


def cmd_check(args):
    missing = []
    ok = []

    bad = protected_folder()
    if bad:
        missing.append(f"organisation folder is under {bad}: macOS blocks scheduled jobs there "
                       "(\"Operation not permitted\"); move it, e.g. to ~/projects")

    settings_path = ORG_ROOT / "org" / "settings.json"
    settings, err = _read_json_strict(settings_path)
    if err or not settings_path.is_file():
        missing.append("org/settings.json missing or invalid")
        settings = {}
    else:
        owner = where.identity().get("owner", "Owner")
        if not owner or owner == "Owner":
            missing.append("org/settings.json identity.owner is still placeholder 'Owner'")
        else:
            ok.append(f"org/settings.json (owner: {owner})")

    if (ORG_ROOT / "org" / "memory" / "AGENTS.md").is_file():
        ok.append("org/memory/AGENTS.md")
    else:
        missing.append("org/memory/AGENTS.md missing")

    if (ORG_ROOT / "org" / "taste" / "INDEX.md").is_file():
        ok.append("org/taste/INDEX.md")
    else:
        missing.append("org/taste/INDEX.md missing")

    if (ORG_ROOT / "ops" / "jobs.md").is_file():
        ok.append("ops/jobs.md")
    else:
        missing.append("ops/jobs.md missing")

    claude_cfg_path = Path.home() / ".claude" / "settings.json"
    claude_cfg, err = _read_json_strict(claude_cfg_path)
    if err or not claude_cfg_path.is_file():
        missing.append("~/.claude/settings.json missing or invalid")
    else:
        hooks = claude_cfg.get("hooks") if isinstance(claude_cfg.get("hooks"), dict) else {}
        for event, spec in _desired_claude_hooks().items():
            groups = hooks.get(event) if isinstance(hooks.get(event), list) else []
            if any(any(_matches_script(c, spec["_script"]) for c in _hook_commands(g)) for g in groups):
                ok.append(f"~/.claude/settings.json {event} hook")
            else:
                missing.append(f"~/.claude/settings.json missing {event} hook")

    if _uses_agy(settings):
        gem_path = Path.home() / ".gemini" / "config" / "hooks.json"
        gem_cfg, err = _read_json_strict(gem_path)
        if err or not gem_path.is_file():
            missing.append("~/.gemini/config/hooks.json missing or invalid")
        else:
            found = False
            for val in gem_cfg.values():
                if isinstance(val, dict) and isinstance(val.get("PostInvocation"), list):
                    for item in val["PostInvocation"]:
                        if isinstance(item, dict) and _matches_script(item.get("command", ""), GEMINI_LOGGER):
                            found = True
            if found:
                ok.append("~/.gemini/config/hooks.json PostInvocation hook")
            else:
                missing.append("~/.gemini/config/hooks.json missing PostInvocation hook")

    cmd_dst = Path.home() / ".claude" / "commands"
    cmd_src = ORG_ROOT / "brain" / "commands"
    if cmd_dst.is_symlink():
        if cmd_dst.exists() and cmd_dst.resolve() == cmd_src.resolve():
            ok.append("~/.claude/commands linked")
        else:
            missing.append("~/.claude/commands symlink does not point to brain/commands")
    elif cmd_dst.is_dir():
        unlinked = [
            f.name for f in sorted(cmd_src.glob("*.md"))
            if not ((cmd_dst / f.name).is_symlink() and (cmd_dst / f.name).exists()
                    and (cmd_dst / f.name).resolve() == f.resolve())
        ]
        if unlinked:
            missing.append(f"~/.claude/commands missing links: {', '.join(unlinked)}")
        else:
            ok.append("~/.claude/commands linked per-file")
    else:
        missing.append("~/.claude/commands missing")

    label_prefix = where.identity()["label_prefix"]
    launch_dir = Path.home() / "Library" / "LaunchAgents"
    for suffix in ("maintain", "maintain-day"):
        plist = launch_dir / f"{label_prefix}.{suffix}.plist"
        if plist.is_file():
            ok.append(f"LaunchAgent {plist.name}")
        else:
            missing.append(f"LaunchAgent {plist} missing")

    if _state_root().is_dir():
        ok.append(f"state folder {_state_root()}")
    else:
        missing.append(f"state folder {_state_root()} missing")

    projects_map = settings.get("projects") if isinstance(settings.get("projects"), dict) else {}
    for pid in sorted(projects_map):
        if pid == "root":
            continue
        rel = pid.replace("work-", "work/", 1) if pid.startswith("work-") else pid
        proj_agents = ORG_ROOT / rel / "org" / "memory" / "AGENTS.md"
        if proj_agents.is_file():
            ok.append(f"project {pid}")
        else:
            missing.append(f"project {pid} missing {proj_agents}")

    for item in ok:
        print(f"ok   {item}")
    for item in missing:
        print(f"MISS {item}")
    return 1 if missing else 0


def cmd_settings(args):
    owner = args.owner.strip()
    if not owner or owner == "Owner":
        print(f"Invalid --owner {args.owner!r}: must be non-blank and not 'Owner'", file=sys.stderr)
        return 1
    if args.label_prefix is not None and not re.fullmatch(r"[A-Za-z0-9.-]+", args.label_prefix):
        print(f"Invalid --label-prefix {args.label_prefix!r}: must match [A-Za-z0-9.-]+", file=sys.stderr)
        return 1

    preset_path = TEMPLATES / "settings" / f"{args.preset}.json"
    if not preset_path.is_file():
        print(f"Preset not found: {preset_path}", file=sys.stderr)
        return 1
    data = json.loads(preset_path.read_text(encoding="utf-8"))
    data["language"] = args.language
    data.setdefault("identity", {})["owner"] = owner
    if args.label_prefix:
        data["identity"]["label_prefix"] = args.label_prefix

    settings_path = ORG_ROOT / "org" / "settings.json"
    if settings_path.exists() and not args.force:
        print(f"Refusing to overwrite existing {settings_path} without --force", file=sys.stderr)
        return 1

    root_mem = ORG_ROOT / "org" / "memory"
    root_taste = ORG_ROOT / "org" / "taste"
    actions = []
    if settings_path.exists():
        actions.append(f"overwrite {settings_path} (preset: {args.preset}, owner: {args.owner}, language: {args.language})")
    else:
        actions.append(f"create {settings_path} (preset: {args.preset}, owner: {args.owner}, language: {args.language})")

    need_mem = not (root_mem / "AGENTS.md").exists()
    if need_mem:
        actions.append(f"create root memory skeleton in {root_mem} and git init")
    need_taste = not (root_taste / "INDEX.md").exists()
    if need_taste:
        actions.append(f"create {root_taste / 'INDEX.md'} and git init in {root_taste}")

    if not args.apply:
        print("Dry run (pass --apply to write):")
        for a in actions:
            print(f"  would {a}")
        return 0

    stamp = _backup_stamp()
    _write_json(settings_path, data, stamp)
    _state_root().mkdir(parents=True, exist_ok=True)

    if need_mem:
        tmpl_mem = TEMPLATES / "root" / "org" / "memory"
        created = []
        for src in sorted(tmpl_mem.rglob("*")):
            if src.is_file():
                rel = src.relative_to(tmpl_mem)
                dst = root_mem / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
                created.append(str(rel))
        for sub in ("raw", "notes", "wiki"):
            (root_mem / sub).mkdir(parents=True, exist_ok=True)
        _git_init_and_commit(root_mem, created, "Initial root Brain memory")

    if need_taste:
        (root_taste / "raw").mkdir(parents=True, exist_ok=True)
        shutil.copy2(TEMPLATES / "root" / "org" / "taste" / "INDEX.md", root_taste / "INDEX.md")
        _git_init_and_commit(root_taste, ["INDEX.md"], "Initial taste index")

    for a in actions:
        print(f"done: {a}")
    return 0


def _merge_claude_hooks(cfg):
    desired = _desired_claude_hooks()
    if "hooks" in cfg:
        hooks = cfg["hooks"]
        if not isinstance(hooks, dict):
            return False, [], "~/.claude/settings.json: 'hooks' is not an object"
        for event in desired:
            if event in hooks and not isinstance(hooks[event], list):
                return False, [], f"~/.claude/settings.json: hooks.{event} is not a list"
    hooks = cfg.setdefault("hooks", {})
    changed = False
    notes = []
    for event, spec in desired.items():
        script = spec["_script"]
        desired_group = {k: v for k, v in spec.items() if k != "_script"}
        groups = hooks.setdefault(event, [])
        matching = [g for g in groups if any(_matches_script(c, script) for c in _hook_commands(g))]
        if not matching:
            groups.append(desired_group)
            changed = True
            notes.append(f"add {event} hook ({script})")
        elif len(matching) == 1 and matching[0] == desired_group:
            notes.append(f"keep existing {event} hook (already identical)")
        else:
            notes.append(f"warn: {event} already has a differing entry for {script}; left untouched")
    return changed, notes, None


def _remove_claude_hooks(cfg):
    hooks = cfg.get("hooks")
    if not isinstance(hooks, dict):
        return False, []
    changed = False
    notes = []
    for event, spec in _desired_claude_hooks().items():
        script = spec["_script"]
        groups = hooks.get(event)
        if not isinstance(groups, list):
            continue
        kept_groups = []
        event_changed = False
        for g in groups:
            if isinstance(g, dict) and isinstance(g.get("hooks"), list):
                new_hooks = [
                    h for h in g["hooks"]
                    if not (isinstance(h, dict) and isinstance(h.get("command"), str)
                            and _matches_script(h["command"], script))
                ]
                if len(new_hooks) != len(g["hooks"]):
                    event_changed = True
                    if new_hooks:
                        kept_groups.append({**g, "hooks": new_hooks})
                    continue
            kept_groups.append(g)
        if event_changed:
            changed = True
            notes.append(f"remove {event} hook ({script})")
            if kept_groups:
                hooks[event] = kept_groups
            else:
                hooks.pop(event, None)
    if not hooks:
        cfg.pop("hooks", None)
    return changed, notes


def _merge_gemini_hooks(cfg):
    desired = _desired_gemini_hook()
    existing_keys = []
    for key, val in cfg.items():
        if isinstance(val, dict) and isinstance(val.get("PostInvocation"), list):
            if any(isinstance(i, dict) and _matches_script(i.get("command", ""), GEMINI_LOGGER)
                   for i in val["PostInvocation"]):
                existing_keys.append(key)
    if not existing_keys:
        cfg["openorg-logger"] = desired
        return True, ["add openorg-logger PostInvocation hook"]
    if existing_keys == ["openorg-logger"] and cfg["openorg-logger"] == desired:
        return False, ["keep existing openorg-logger hook (already identical)"]
    return False, [f"warn: Gemini hooks already has a differing entry for {GEMINI_LOGGER}; left untouched"]


def _remove_gemini_hooks(cfg):
    changed = False
    notes = []
    for key, val in list(cfg.items()):
        if isinstance(val, dict) and isinstance(val.get("PostInvocation"), list):
            orig = val["PostInvocation"]
            kept = [
                i for i in orig
                if not (isinstance(i, dict) and isinstance(i.get("command"), str)
                        and _matches_script(i["command"], GEMINI_LOGGER))
            ]
            if len(kept) != len(orig):
                changed = True
                if kept:
                    val["PostInvocation"] = kept
                    notes.append(f"remove OpenOrg PostInvocation command from Gemini hook {key}")
                else:
                    val.pop("PostInvocation", None)
                    if not (set(val.keys()) - {"enabled"}):
                        cfg.pop(key, None)
                    notes.append(f"remove Gemini hook(s): {key}")
    return changed, notes


def cmd_hooks(args):
    claude_path = Path.home() / ".claude" / "settings.json"
    gemini_path = Path.home() / ".gemini" / "config" / "hooks.json"

    claude_cfg, err = _read_json_strict(claude_path)
    if err:
        print(err, file=sys.stderr)
        return 1

    use_gemini = _uses_agy(where.settings()) or (args.remove and gemini_path.exists())
    gemini_cfg = None
    if use_gemini:
        gemini_cfg, err = _read_json_strict(gemini_path)
        if err:
            print(err, file=sys.stderr)
            return 1

    if args.remove:
        c_changed, c_notes = _remove_claude_hooks(claude_cfg)
        g_changed, g_notes = _remove_gemini_hooks(gemini_cfg) if use_gemini else (False, [])
    else:
        c_changed, c_notes, c_err = _merge_claude_hooks(claude_cfg)
        if c_err:
            print(c_err, file=sys.stderr)
            return 1
        g_changed, g_notes = _merge_gemini_hooks(gemini_cfg) if use_gemini else (False, [])

    all_notes = [f"claude: {n}" for n in c_notes] + [f"gemini: {n}" for n in g_notes]
    if not args.apply:
        print("Dry run (pass --apply to write):")
        for n in all_notes or ["nothing to change"]:
            print(f"  {n}")
        return 0

    stamp = _backup_stamp()
    if c_changed:
        _write_json(claude_path, claude_cfg, stamp)
    if g_changed:
        _write_json(gemini_path, gemini_cfg, stamp)
    for n in all_notes or ["nothing to change"]:
        print(n)
    return 0


def cmd_commands(args):
    src = ORG_ROOT / "brain" / "commands"
    dst = Path.home() / ".claude" / "commands"

    if os.path.lexists(dst):
        if dst.is_symlink():
            if dst.exists() and dst.resolve() == src.resolve():
                print(f"ok: {dst} already links to {src}")
                return 0
            print(f"Refusing: {dst} is a symlink to {os.readlink(dst)} (expected {src})", file=sys.stderr)
            return 1
        if dst.is_dir():
            links = []
            clashes = []
            for f in sorted(src.glob("*.md")):
                target = dst / f.name
                if os.path.lexists(target):
                    if target.is_symlink() and target.exists() and target.resolve() == f.resolve():
                        continue
                    clashes.append(f.name)
                else:
                    links.append((f, target))
            if not args.apply:
                print("Dry run (pass --apply to write):")
                for f, target in links:
                    print(f"  would link {target} -> {f}")
                for name in clashes:
                    print(f"  clash (left untouched): {dst / name}")
                if not links and not clashes:
                    print("  all commands already linked")
                return 1 if clashes else 0
            for f, target in links:
                os.symlink(f, target)
                print(f"linked {target} -> {f}")
            for name in clashes:
                print(f"clash (left untouched): {dst / name}")
            return 1 if clashes else 0
        print(f"Refusing: {dst} exists and is not a folder or symlink", file=sys.stderr)
        return 1

    if not args.apply:
        print(f"Dry run (pass --apply to write):\n  would link {dst} -> {src}")
        return 0
    dst.parent.mkdir(parents=True, exist_ok=True)
    os.symlink(src, dst)
    print(f"linked {dst} -> {src}")
    return 0


def _plist_bytes(label, program_args, hour, minute, log_path, path_env):
    payload = {
        "Label": label,
        "ProgramArguments": program_args,
        "EnvironmentVariables": {"PATH": path_env},
        "StandardOutPath": log_path,
        "StandardErrorPath": log_path,
        "StartCalendarInterval": {"Hour": hour, "Minute": minute},
    }
    return plistlib.dumps(payload)


def cmd_jobs(args):
    if args.apply and not args.no_load and not _is_real_home():
        print("Refusing to call launchctl when HOME differs from the real user home (use --no-load)",
              file=sys.stderr)
        return 1

    bad = protected_folder()
    if bad and not args.unload:
        print(f"Refusing: the organisation folder is under {bad}, where macOS blocks scheduled "
              "jobs (\"Operation not permitted\"). Move it outside, e.g. to ~/projects, and run "
              "setup again.", file=sys.stderr)
        return 1

    label_prefix = where.identity()["label_prefix"]
    launch_dir = Path.home() / "Library" / "LaunchAgents"
    logs_dir = Path.home() / "Library" / "Logs"
    log_path = str(logs_dir / "brain-nightly.log")
    py_dir = os.path.dirname(os.path.abspath(sys.executable))
    path_env = f"{py_dir}:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"

    specs = [
        (f"{label_prefix}.maintain", ["/bin/bash", NIGHTLY_SH], 4, 0),
        (f"{label_prefix}.maintain-day", ["/bin/bash", NIGHTLY_SH, "--day"], 13, 0),
    ]

    if args.unload:
        if not args.apply:
            print("Dry run (pass --apply to unload and remove):")
            for label, *_ in specs:
                print(f"  would unload and remove {launch_dir / f'{label}.plist'}")
            return 0
        stamp = _backup_stamp()
        uid = os.getuid()
        for label, *_ in specs:
            plist = launch_dir / f"{label}.plist"
            if not args.no_load:
                subprocess.run(["launchctl", "bootout", f"gui/{uid}/{label}"], capture_output=True)
            if plist.exists():
                _backup(plist, stamp)
                plist.unlink()
                print(f"removed {plist}")
        return 0

    jobs_md_path = ORG_ROOT / "ops" / "jobs.md"
    jobs_md_text = _render((TEMPLATES / "ops" / "jobs.md").read_text(encoding="utf-8"), {
        "label_prefix": label_prefix,
        "org_root": str(ORG_ROOT),
    })

    if not args.apply:
        print("Dry run (pass --apply to write):")
        for label, prog, hour, minute in specs:
            print(f"  would write {launch_dir / f'{label}.plist'} ({hour:02d}:{minute:02d} -> {' '.join(prog)})")
        print(f"  would write {jobs_md_path}")
        if not args.no_load:
            print("  would load both jobs via launchctl bootstrap")
        return 0

    stamp = _backup_stamp()
    launch_dir.mkdir(parents=True, exist_ok=True)
    logs_dir.mkdir(parents=True, exist_ok=True)
    uid = os.getuid()

    for label, prog, hour, minute in specs:
        plist = launch_dir / f"{label}.plist"
        data = _plist_bytes(label, prog, hour, minute, log_path, path_env)
        if not plist.exists() or plist.read_bytes() != data:
            _backup(plist, stamp)
            plist.write_bytes(data)
            print(f"wrote {plist}")
        if not args.no_load:
            subprocess.run(["launchctl", "bootout", f"gui/{uid}/{label}"], capture_output=True)
            subprocess.run(["launchctl", "bootstrap", f"gui/{uid}", str(plist)], check=True)
            print(f"loaded {label}")

    if not jobs_md_path.exists() or jobs_md_path.read_text(encoding="utf-8") != jobs_md_text:
        _backup(jobs_md_path, stamp)
        jobs_md_path.parent.mkdir(parents=True, exist_ok=True)
        jobs_md_path.write_text(jobs_md_text, encoding="utf-8")
        print(f"wrote {jobs_md_path}")
    return 0


def cmd_project(args):
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", args.slug):
        print(f"Invalid slug {args.slug!r}: must start with a lowercase letter or digit and match [a-z0-9][a-z0-9_-]*",
              file=sys.stderr)
        return 1
    proj_dir = ORG_ROOT / "work" / args.slug
    if args.layout == "A" and os.path.lexists(proj_dir / ".git"):
        print(f"Refusing: {proj_dir / '.git'} already exists (this looks like a code repository). "
              f"Use --layout B, or move the repository into a sub-folder of {proj_dir} first.",
              file=sys.stderr)
        return 1
    if (proj_dir / "org" / "memory" / "AGENTS.md").exists():
        print(f"Refusing: {proj_dir / 'org/memory/AGENTS.md'} already exists", file=sys.stderr)
        return 1

    display_name = args.name or args.slug
    subs = {"name": display_name, "path": str(proj_dir)}
    tmpl = TEMPLATES / "project"
    top_names = {"CLAUDE.md", "AGENTS.md"}
    if args.layout == "A":
        top_names.add(".gitignore")

    existing_top = [name for name in sorted(top_names) if (proj_dir / name).exists()]
    to_write = []
    for src in sorted(tmpl.rglob("*")):
        if not src.is_file():
            continue
        rel = src.relative_to(tmpl)
        if str(rel) == "org/BRAIN-SECTION.md":
            continue
        if len(rel.parts) == 1 and rel.name in (".gitignore", "CLAUDE.md", "AGENTS.md"):
            if rel.name not in top_names or rel.name in existing_top:
                continue
        content = _render(src.read_text(encoding="utf-8"), subs)
        if rel.name == ".gitignore" and len(rel.parts) == 1 and proj_dir.is_dir():
            sub_repos = [
                f"/{p.name}/" for p in sorted(proj_dir.iterdir())
                if p.is_dir() and p.name not in ("org", ".claude", ".git")
            ]
            if sub_repos:
                content = content.rstrip() + "\n\n# Existing sub-folders\n" + "\n".join(sub_repos) + "\n"
        to_write.append((rel, content))

    if existing_top:
        section_text = _render((tmpl / "org" / "BRAIN-SECTION.md").read_text(encoding="utf-8"), subs)
        to_write.append((Path("org/BRAIN-SECTION.md"), section_text))

    pid = f"work-{args.slug}"
    settings_path = ORG_ROOT / "org" / "settings.json"
    settings_data, err = _read_json_strict(settings_path)
    if err:
        print(err, file=sys.stderr)
        return 1
    if settings_path.exists() and "projects" in settings_data and not isinstance(settings_data["projects"], dict):
        print(f"{settings_path}: 'projects' must be a JSON object", file=sys.stderr)
        return 1

    if not args.apply:
        print("Dry run (pass --apply to write):")
        print(f"  project: {display_name} ({pid}) at {proj_dir} [layout {args.layout}]")
        for rel, _ in to_write:
            print(f"  would write {proj_dir / rel}")
        if existing_top:
            print(f"  kept existing (not overwritten): {', '.join(existing_top)} -> wrote org/BRAIN-SECTION.md")
        if args.layout == "A":
            print(f"  would git init + initial commit in {proj_dir}")
        if settings_path.exists():
            print(f"  would register {pid} in {settings_path}")
        print(f"  would create state folder {_state_root() / pid}")
        return 0

    stamp = _backup_stamp()
    proj_dir.mkdir(parents=True, exist_ok=True)
    for rel, content in to_write:
        dst = proj_dir / rel
        _backup(dst, stamp)
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(content, encoding="utf-8")
    for sub in ("raw", "notes", "wiki"):
        (proj_dir / "org" / "memory" / sub).mkdir(parents=True, exist_ok=True)

    if args.layout == "A":
        _git_init_and_commit(proj_dir, [str(rel) for rel, _ in to_write], f"Initial OpenOrg setup for {display_name}")

    if settings_path.exists():
        settings_data.setdefault("projects", {})[pid] = {"name": display_name}
        _write_json(settings_path, settings_data, stamp)

    (_state_root() / pid).mkdir(parents=True, exist_ok=True)
    print(f"Created project {display_name} ({pid}) at {proj_dir} [layout {args.layout}]")
    if existing_top:
        print(f"Kept existing {', '.join(existing_top)}; see {proj_dir / 'org/BRAIN-SECTION.md'}")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="OpenOrg setup helper")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("check", help="Check whether the OpenOrg install is complete")

    p_set = sub.add_parser("settings", help="Create org/settings.json and root memory/taste")
    p_set.add_argument("--owner", required=True)
    p_set.add_argument("--language", choices=("en", "tr"), required=True)
    p_set.add_argument("--preset", choices=("claude", "claude-gemini"), required=True)
    p_set.add_argument("--label-prefix")
    p_set.add_argument("--force", action="store_true")
    p_set.add_argument("--apply", action="store_true")

    p_hooks = sub.add_parser("hooks", help="Merge or remove Claude/Gemini hooks")
    p_hooks.add_argument("--remove", action="store_true")
    p_hooks.add_argument("--apply", action="store_true")

    p_cmd = sub.add_parser("commands", help="Link ~/.claude/commands to brain/commands")
    p_cmd.add_argument("--apply", action="store_true")

    p_jobs = sub.add_parser("jobs", help="Write and load LaunchAgents and ops/jobs.md")
    p_jobs.add_argument("--unload", action="store_true")
    p_jobs.add_argument("--no-load", action="store_true")
    p_jobs.add_argument("--apply", action="store_true")

    p_proj = sub.add_parser("project", help="Create a project skeleton under work/<slug>")
    p_proj.add_argument("slug")
    p_proj.add_argument("--name", default="")
    p_proj.add_argument("--layout", choices=("A", "B"), default="A")
    p_proj.add_argument("--apply", action="store_true")

    args = ap.parse_args(argv)
    return {
        "check": cmd_check,
        "settings": cmd_settings,
        "hooks": cmd_hooks,
        "commands": cmd_commands,
        "jobs": cmd_jobs,
        "project": cmd_project,
    }[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
