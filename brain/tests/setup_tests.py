#!/usr/bin/env python3
"""Tests for brain/engine/setup.py, maintain.py --init, and commit pathspec.

All tests run in a temp HOME and temp clone, with --no-load (never calling
launchctl, never touching the real HOME or ~/projects).
"""
import json
import os
import plistlib
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECTS = HERE.parents[1]
bad = 0


def make_clone(source, target):
    """Build a clean OpenOrg tree in target from source (works in both repo and exported copy)."""
    target.mkdir(parents=True, exist_ok=True)
    for rel in ("brain/engine", "brain/commands", "brain/templates", "org/roles", "org/rules", "org/bin", ".claude/skills/brain-status", ".claude/skills/openorg-setup", ".agents/skills/openorg-setup"):
        src = source / rel
        if src.is_dir():
            shutil.copytree(src, target / rel, ignore=shutil.ignore_patterns("__pycache__"))
    for rel in ("ops/status.sh", "ops/tools/watch-agents.sh", "brain/README.md"):
        src = source / rel
        if src.is_file():
            (target / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, target / rel)
    gi = next((p for p in (source.joinpath("brain", "release", "overlay", ".gitignore"), source / ".gitignore") if p.is_file()), None)
    if gi:
        shutil.copy2(gi, target / ".gitignore")
    subprocess.run(["git", "init", "-q", str(target)], check=True)


def check(name, cond, detail=""):
    global bad
    print(("ok   " if cond else "FAIL ") + name + ("" if cond else f"\n     {detail[-1500:]}"))
    bad += 0 if cond else 1


def git_out(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout


def run_setup(clone, home, *args):
    env = {k: v for k, v in os.environ.items() if k != "BRAIN_DIR"}
    env["HOME"] = str(home)
    r = subprocess.run([sys.executable, str(clone / "brain/engine/setup.py"), *args],
                       env=env, cwd=clone, capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def write_stub_claude(bin_dir, resp_fn_body, prompt_out=None):
    stub = bin_dir / "claude"
    save_prompt = f"pathlib.Path({str(prompt_out)!r}).write_text(prompt, encoding='utf-8')\n" if prompt_out else ""
    stub.write_text(f"""#!/usr/bin/env python3
import json, pathlib, re, sys
prompt = sys.stdin.read()
{save_prompt}folder = pathlib.Path.cwd()
codes = []
for f in sorted(folder.rglob("*")):
    if f.is_file():
        m = re.search(r"--- END OF FILE ([0-9a-f]+) ---", f.read_text())
        if m:
            codes.append({{"path": str(f.relative_to(folder)), "code": m.group(1)}})
{resp_fn_body}
print(json.dumps({{"subtype": "success", "is_error": False, "num_turns": 1, "total_cost_usd": 0.0, "structured_output": resp}}))
""")
    stub.chmod(0o755)


with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    home = tmp / "home"
    home.mkdir()
    clone = tmp / "openorg"

    # Build a clean copy in temp (same layout as what a user clones)
    make_clone(PROJECTS, clone)
    check("temp clone built", (clone / "brain/engine/setup.py").is_file())
    subprocess.run(["git", "-C", str(clone), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(clone), "-c", "user.name=Test", "-c", "user.email=noreply@anthropic.com",
                    "commit", "-qm", "clone"], check=True)

    # 1. check fails initially
    code, out = run_setup(clone, home, "check")
    check("check fails on fresh clone", code != 0 and "MISS" in out, out)

    # 2. settings dry run changes nothing; --apply writes settings, root memory, taste
    code, out = run_setup(clone, home, "settings", "--owner", "Alice", "--language", "en", "--preset", "claude-gemini")
    check("settings dry run changes nothing", code == 0 and not (clone / "org/settings.json").exists(), out)

    code, out = run_setup(clone, home, "settings", "--owner", "Alice", "--language", "en", "--preset", "claude-gemini", "--apply")
    check("settings --apply succeeds", code == 0 and (clone / "org/settings.json").is_file(), out)
    check("root memory and taste initialised as git repos",
          (clone / "org/memory/.git").is_dir() and (clone / "org/taste/.git").is_dir()
          and (clone / "org/taste/INDEX.md").is_file() and not (clone / "org/memory/wiki/now.md").exists())
    check("clone git status stays clean after settings", git_out(clone, "status", "--porcelain").strip() == "")

    code, _ = run_setup(clone, home, "settings", "--owner", "Bob", "--language", "en", "--preset", "claude", "--apply")
    check("settings refuses overwrite without --force", code != 0)
    code, _ = run_setup(clone, home, "settings", "--owner", "Bob", "--language", "en", "--preset", "claude", "--force", "--apply")
    check("settings --force overwrites with backup",
          code == 0 and json.loads((clone / "org/settings.json").read_text())["identity"]["owner"] == "Bob"
          and any((home / ".local/state/openorg/backups").rglob("settings.json")))

    code, _ = run_setup(clone, home, "settings", "--owner", "   ", "--language", "en", "--preset", "claude", "--apply")
    check("settings rejects blank owner", code != 0)
    code, _ = run_setup(clone, home, "settings", "--owner", "Owner", "--language", "en", "--preset", "claude", "--apply")
    check("settings rejects placeholder Owner", code != 0)
    code, _ = run_setup(clone, home, "settings", "--owner", "Alice", "--language", "en", "--preset", "claude", "--label-prefix", "bad prefix/1", "--apply")
    check("settings rejects invalid label-prefix", code != 0)

    # Switch back to claude-gemini for Gemini hook tests
    run_setup(clone, home, "settings", "--owner", "Alice", "--language", "en", "--preset", "claude-gemini", "--force", "--apply")

    # 3. hooks: dry run, preserve user hooks, idempotency, differing entry warning, corrupt refusal, --remove
    claude_cfg = home / ".claude/settings.json"
    claude_cfg.parent.mkdir(parents=True)
    user_hook = {"matcher": "Bash", "hooks": [{"type": "command", "command": "echo user", "timeout": 5}]}
    claude_cfg.write_text(json.dumps({"theme": "light", "hooks": {"PreToolUse": [user_hook]}}, indent=2) + "\n")
    before_bytes = claude_cfg.read_bytes()

    code, out = run_setup(clone, home, "hooks")
    check("hooks dry run changes nothing", code == 0 and claude_cfg.read_bytes() == before_bytes, out)

    code, out = run_setup(clone, home, "hooks", "--apply")
    check("hooks --apply succeeds for Claude and Gemini",
          code == 0 and (home / ".gemini/config/hooks.json").is_file(), out)
    merged = json.loads(claude_cfg.read_text())
    check("user theme and hook preserved", merged.get("theme") == "light" and merged["hooks"]["PreToolUse"][0] == user_hook)

    after_first = claude_cfg.read_bytes()
    code, out = run_setup(clone, home, "hooks", "--apply")
    check("hooks --apply twice is idempotent (byte-equal)", code == 0 and claude_cfg.read_bytes() == after_first, out)

    # Differing timeout is warned, not duplicated
    mod = json.loads(claude_cfg.read_text())
    mod["hooks"]["Stop"][0]["hooks"][0]["timeout"] = 99
    claude_cfg.write_text(json.dumps(mod))
    code, out = run_setup(clone, home, "hooks", "--apply")
    check("differing hook entry warned, not duplicated",
          code == 0 and "differing entry" in out and len(json.loads(claude_cfg.read_text())["hooks"]["Stop"]) == 1, out)

    # --remove removes only OpenOrg hooks (even inside shared groups/entries)
    claude_shared = json.loads(claude_cfg.read_text())
    claude_shared["hooks"]["Stop"][0]["hooks"].append({"type": "command", "command": "echo sibling-stop", "timeout": 5})
    claude_cfg.write_text(json.dumps(claude_shared))
    gem_path = home / ".gemini/config/hooks.json"
    gem_shared = json.loads(gem_path.read_text())
    gem_shared["openorg-logger"]["PostInvocation"].append({"type": "command", "command": "echo sibling-gem", "timeout": 5})
    gem_path.write_text(json.dumps(gem_shared))

    code, out = run_setup(clone, home, "hooks", "--remove", "--apply")
    rem = json.loads(claude_cfg.read_text())
    rem_gem = json.loads(gem_path.read_text())
    check("hooks --remove keeps sibling commands in shared group and Gemini entry",
          code == 0
          and len(rem["hooks"].get("Stop", [])) == 1
          and rem["hooks"]["Stop"][0]["hooks"] == [{"type": "command", "command": "echo sibling-stop", "timeout": 5}]
          and rem["hooks"]["PreToolUse"] == [user_hook]
          and rem_gem["openorg-logger"]["PostInvocation"] == [{"type": "command", "command": "echo sibling-gem", "timeout": 5}], out)

    # Clean remove when only OpenOrg hooks are present
    claude_cfg.write_text(json.dumps({"theme": "light", "hooks": {"PreToolUse": [user_hook]}}))
    gem_path.unlink()
    run_setup(clone, home, "hooks", "--apply")
    code, out = run_setup(clone, home, "hooks", "--remove", "--apply")
    rem2 = json.loads(claude_cfg.read_text())
    rem_gem2 = json.loads(gem_path.read_text())
    check("hooks --remove keeps user hook and removes empty OpenOrg hooks",
          code == 0 and rem2["hooks"] == {"PreToolUse": [user_hook]} and rem_gem2 == {}, out)

    # Malformed hooks fields -> non-zero exit, nothing written
    malformed = json.dumps({"hooks": {"Stop": [], "SessionEnd": "not-a-list"}})
    claude_cfg.write_text(malformed)
    code, out = run_setup(clone, home, "hooks", "--apply")
    check("malformed hooks.<event> exits non-zero and writes nothing",
          code != 0 and claude_cfg.read_text() == malformed, out)

    # Claude-only preset does not create ~/.gemini/config/hooks.json
    run_setup(clone, home, "settings", "--owner", "Alice", "--language", "en", "--preset", "claude", "--force", "--apply")
    claude_cfg.write_text(json.dumps({"theme": "light"}))
    shutil.rmtree(home / ".gemini")
    code, out = run_setup(clone, home, "hooks", "--apply")
    check("claude-only hooks does not create ~/.gemini/config/hooks.json",
          code == 0 and not (home / ".gemini/config/hooks.json").exists(), out)
    run_setup(clone, home, "settings", "--owner", "Alice", "--language", "en", "--preset", "claude-gemini", "--force", "--apply")

    # Corrupt JSON refused
    claude_cfg.write_text("{corrupt")
    code, _ = run_setup(clone, home, "hooks", "--apply")
    check("corrupt ~/.claude/settings.json refused", code != 0 and claude_cfg.read_text() == "{corrupt")
    claude_cfg.write_text(json.dumps({"theme": "light"}))

    gem_cfg = home / ".gemini/config/hooks.json"
    gem_cfg.parent.mkdir(parents=True, exist_ok=True)
    gem_cfg.write_text("{corrupt")
    code, _ = run_setup(clone, home, "hooks", "--apply")
    check("corrupt ~/.gemini/config/hooks.json refused", code != 0 and gem_cfg.read_text() == "{corrupt")
    gem_cfg.unlink()
    run_setup(clone, home, "hooks", "--apply")

    # 4. commands: dry run, symlink, existing folder with clash, symlink-elsewhere, broken symlink
    code, _ = run_setup(clone, home, "commands")
    check("commands dry run changes nothing", code == 0 and not os.path.lexists(home / ".claude/commands"))
    code, out = run_setup(clone, home, "commands", "--apply")
    check("commands --apply links ~/.claude/commands",
          code == 0 and (home / ".claude/commands").is_symlink()
          and (home / ".claude/commands").resolve() == (clone / "brain/commands").resolve(), out)

    # symlink elsewhere refused
    (home / ".claude/commands").unlink()
    other_dir = tmp / "other-cmds"
    other_dir.mkdir()
    os.symlink(other_dir, home / ".claude/commands")
    code, out = run_setup(clone, home, "commands", "--apply")
    check("commands refuses symlink pointing elsewhere",
          code != 0 and Path(os.readlink(home / ".claude/commands")) == other_dir, out)

    # broken symlink refused
    (home / ".claude/commands").unlink()
    os.symlink(tmp / "nonexistent-cmds", home / ".claude/commands")
    code, out = run_setup(clone, home, "commands", "--apply")
    check("commands refuses broken symlink",
          code != 0 and (home / ".claude/commands").is_symlink(), out)

    (home / ".claude/commands").unlink()
    (home / ".claude/commands").mkdir()
    (home / ".claude/commands/note.md").write_text("my custom note\n")
    code, out = run_setup(clone, home, "commands", "--apply")
    check("commands with existing folder links others and reports clash",
          code != 0 and "clash" in out and (home / ".claude/commands/note.md").read_text() == "my custom note\n"
          and (home / ".claude/commands/brain-init.md").is_symlink(), out)
    shutil.rmtree(home / ".claude/commands")
    run_setup(clone, home, "commands", "--apply")

    # 5. jobs: refuses launchctl under temp HOME, --no-load writes valid plists + ops/jobs.md, status/health info
    code, out = run_setup(clone, home, "jobs", "--apply")
    check("jobs --apply without --no-load refuses under temp HOME", code != 0 and "--no-load" in out, out)

    code, out = run_setup(clone, home, "jobs", "--no-load")
    check("jobs dry run changes nothing", code == 0 and not (clone / "ops/jobs.md").exists(), out)

    code, out = run_setup(clone, home, "jobs", "--no-load", "--apply")
    p1 = home / "Library/LaunchAgents/com.openorg.brain.maintain.plist"
    p2 = home / "Library/LaunchAgents/com.openorg.brain.maintain-day.plist"
    lint1 = subprocess.run(["plutil", "-lint", str(p1)], capture_output=True).returncode
    lint2 = subprocess.run(["plutil", "-lint", str(p2)], capture_output=True).returncode
    plist_obj = plistlib.loads(p1.read_bytes())
    expected_py_dir = os.path.dirname(os.path.abspath(sys.executable))
    check("jobs --no-load --apply writes valid plists with PATH and ops/jobs.md",
          code == 0 and lint1 == 0 and lint2 == 0 and (clone / "ops/jobs.md").is_file()
          and plist_obj.get("EnvironmentVariables", {}).get("PATH", "").startswith(expected_py_dir + ":"), out)

    # check passes now with zero projects!
    code, out = run_setup(clone, home, "check")
    check("check passes with zero projects", code == 0, out)

    # check fails if ops/jobs.md or org/taste/INDEX.md is missing
    jobs_saved = (clone / "ops/jobs.md").read_text()
    (clone / "ops/jobs.md").unlink()
    code, _ = run_setup(clone, home, "check")
    check("check fails when ops/jobs.md is missing", code != 0)
    (clone / "ops/jobs.md").write_text(jobs_saved)

    # ops/status.sh shows "not run yet" (info, problems: 0) when plist is fresh and log missing
    bin_dir = tmp / "bin"
    bin_dir.mkdir(exist_ok=True)
    stub_lctl = bin_dir / "launchctl"
    stub_lctl.write_text("#!/bin/sh\necho '-\t0\tcom.openorg.brain.maintain'\necho '-\t0\tcom.openorg.brain.maintain-day'\n")
    stub_lctl.chmod(0o755)
    s_env = {**os.environ, "HOME": str(home), "PATH": f"{bin_dir}:{os.environ['PATH']}"}
    s_out = subprocess.run(["bash", str(clone / "ops/status.sh")], env=s_env, capture_output=True, text=True).stdout
    check("ops/status.sh reports not run yet with problems: 0",
          "not run yet" in s_out and "problems: 0" in s_out, s_out)
    (clone / "ops/STATUS.md").unlink(missing_ok=True)

    # health.sh shows "not run yet" (info, not error) when plist is fresh and log missing
    h_env = {**os.environ, "HOME": str(home), "BRAIN_DIR": str(clone / "org/memory")}
    h_out = subprocess.run(["bash", str(clone / "brain/engine/health.sh")], env=h_env, capture_output=True, text=True).stdout
    check("health.sh reports not run yet as info", "not run yet" in h_out and "✗ scheduler" not in h_out, h_out)

    # jobs --unload dry run and --apply --no-load
    code, _ = run_setup(clone, home, "jobs", "--unload", "--no-load")
    check("jobs --unload dry run keeps plists", code == 0 and p1.is_file())
    code, _ = run_setup(clone, home, "jobs", "--unload", "--no-load", "--apply")
    check("jobs --unload --apply removes plists", code == 0 and not p1.exists() and not p2.exists())
    run_setup(clone, home, "jobs", "--no-load", "--apply")

    # 6. project: slug validation, existing CLAUDE.md/AGENTS.md/.gitignore preserved, layout A git repo, where.py + health.sh
    code, _ = run_setup(clone, home, "project", "Bad Slug", "--name", "Bad", "--apply")
    check("project rejects invalid slug", code != 0)
    code, _ = run_setup(clone, home, "project", "-bad-slug", "--name", "Bad", "--apply")
    check("project rejects slug starting with hyphen", code != 0)

    # Layout A refuses when work/<slug>/.git already exists
    git_at_root = clone / "work/existing-repo"
    git_at_root.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(git_at_root)], check=True)
    code, out = run_setup(clone, home, "project", "existing-repo", "--name", "Existing", "--layout", "A", "--apply")
    check("project --layout A refuses when work/<slug>/.git exists", code != 0 and "--layout B" in out, out)
    shutil.rmtree(git_at_root)

    # Rejects non-dict projects in settings.json before writing anything
    saved_settings = (clone / "org/settings.json").read_text()
    bad_settings = json.loads(saved_settings)
    bad_settings["projects"] = None
    (clone / "org/settings.json").write_text(json.dumps(bad_settings))
    code, out = run_setup(clone, home, "project", "null-proj", "--name", "Null", "--layout", "A", "--apply")
    check("project refuses non-dict projects without writing files",
          code != 0 and not (clone / "work/null-proj").exists(), out)
    (clone / "org/settings.json").write_text(saved_settings)

    demo = clone / "work/demo"
    (demo / "app").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(demo / "app")], check=True)
    subprocess.run(["git", "-C", str(demo / "app"), "config", "user.name", "Test"], check=True)
    subprocess.run(["git", "-C", str(demo / "app"), "config", "user.email", "noreply@anthropic.com"], check=True)
    (demo / "app/main.py").write_text("print('app')\n")
    subprocess.run(["git", "-C", str(demo / "app"), "add", "main.py"], check=True)
    subprocess.run(["git", "-C", str(demo / "app"), "commit", "-qm", "subrepo commit"], check=True)
    (demo / "CLAUDE.md").write_text("# Existing CLAUDE\n")
    (demo / "AGENTS.md").write_text("# Existing AGENTS\n")
    (demo / ".gitignore").write_text("*.log\n")
    (demo / "org/rules").mkdir(parents=True)
    (demo / "org/rules/README.md").write_text("# Custom rule readme\n")

    code, out = run_setup(clone, home, "project", "demo", "--name", "Demo App", "--layout", "A")
    check("project dry run changes nothing", code == 0 and not (demo / "org/memory/AGENTS.md").exists(), out)

    code, out = run_setup(clone, home, "project", "demo", "--name", "Demo App", "--layout", "A", "--apply")
    brain_sec = (demo / "org/BRAIN-SECTION.md").read_text() if (demo / "org/BRAIN-SECTION.md").is_file() else ""
    check("project --apply preserves CLAUDE.md/AGENTS.md/.gitignore and backs up org/ files",
          code == 0 and (demo / "CLAUDE.md").read_text() == "# Existing CLAUDE\n"
          and (demo / "AGENTS.md").read_text() == "# Existing AGENTS\n"
          and (demo / ".gitignore").read_text() == "*.log\n"
          and "## For .gitignore" in brain_sec
          and any((home / ".local/state/openorg/backups").rglob("rules/README.md"))
          and (demo / ".git").is_dir(), out)

    w_out = subprocess.check_output([sys.executable, str(clone / "brain/engine/where.py"), "--list"], text=True).splitlines()
    check("where.py --list finds root and demo", len(w_out) == 2 and str(demo.resolve()) in w_out, str(w_out))
    check("clone git status still clean after project", git_out(clone, "status", "--porcelain").strip() == "")

    # 7. maintain.py --init on demo (mocked claude CLI): exclusions, masking, sub-repo git log, 40 KB cap
    prompt_out = tmp / "last_prompt.txt"
    fake_key = "sk-" + "proj-abcdefghijklmnopqrstuvwxyz123456"  # built at run time: no key-shaped text in the file
    (demo / "README.md").write_text(f"# Demo App\nA sample project.\nAPI_KEY={fake_key}\n")
    (demo / ".env").write_text("SECRET=should_not_appear_1\n")
    (demo / ".ENV").write_text("SECRET=should_not_appear_2\n")
    (demo / "secret.keys").write_text("should_not_appear_3\n")
    (demo / "node_modules/pkg").mkdir(parents=True)
    (demo / "node_modules/pkg/index.js").write_text("should_not_appear_4\n")
    (demo / "bin.dat").write_bytes(b"\x00\x01\x02binary")
    write_stub_claude(bin_dir, """
resp = {
    "edits": [{"path": "INDEX.md", "old": "## Durable knowledge — `wiki/`", "new": "## Durable knowledge — `wiki/`\\n\\n- [wiki/overview.md](wiki/overview.md) — overview."}],
    "newFiles": [
        {"path": "wiki/now.md", "content": "# Now\\n*Last updated: 1999-01-01*\\n\\nInitialised.\\n"},
        {"path": "wiki/overview.md", "content": "# Overview\\n\\nDemo App.\\n"},
    ],
    "archiveAppends": [],
    "notesToArchive": [],
    "report": "Initialised wiki.",
    "endCodes": codes,
}
""", prompt_out=prompt_out)
    m_env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    m_env["HOME"] = str(home)
    m_env["PATH"] = f"{bin_dir}:{os.environ['PATH']}"
    m_env["BRAIN_DIR"] = str(demo / "org/memory")
    r_init = subprocess.run([sys.executable, str(clone / "brain/engine/maintain.py"), "--init"],
                            env=m_env, capture_output=True, text=True)
    prompt_text = prompt_out.read_text(encoding="utf-8") if prompt_out.is_file() else ""
    check("maintain.py --init creates now.md and overview.md",
          r_init.returncode == 0 and (demo / "org/memory/wiki/now.md").is_file()
          and (demo / "org/memory/wiki/overview.md").is_file(), r_init.stdout + r_init.stderr)
    check("snapshot excludes .env/.ENV/.keys/node_modules",
          ".env" not in prompt_text and ".ENV" not in prompt_text
          and "secret.keys" not in prompt_text and "node_modules" not in prompt_text, prompt_text[:500])
    check("snapshot masks secrets and logs masked count",
          fake_key not in prompt_text
          and "«redacted:" in prompt_text
          and "Masked " in (r_init.stdout + r_init.stderr), r_init.stdout + r_init.stderr)
    check("snapshot includes sub-repo git log",
          "## Git log (app)" in prompt_text and "subrepo commit" in prompt_text, prompt_text)

    r_init2 = subprocess.run([sys.executable, str(clone / "brain/engine/maintain.py"), "--init"],
                             env=m_env, capture_output=True, text=True)
    check("maintain.py --init refuses when wiki already has pages", r_init2.returncode != 0)

    # 7b. 40 KB cap on _project_snapshot
    big_proj = clone / "work/big-proj"
    big_proj.mkdir(parents=True)
    run_setup(clone, home, "project", "big-proj", "--name", "Big", "--layout", "A", "--apply")
    (big_proj / "README.md").write_text("x" * 60000 + "\n")
    for idx in range(10):
        (big_proj / f"README-{idx}.md").write_text(("y" * 7000) + "\n")
    big_env = dict(m_env)
    big_env["BRAIN_DIR"] = str(big_proj / "org/memory")
    r_big = subprocess.run([sys.executable, str(clone / "brain/engine/maintain.py"), "--init"],
                           env=big_env, capture_output=True, text=True)
    big_prompt = prompt_out.read_text(encoding="utf-8")
    snap_part = big_prompt.split("Project snapshot:\n", 1)[-1]
    check("snapshot capped at ~40 KB with truncation marker",
          r_big.returncode == 0 and "...(truncated)" in snap_part and len(snap_part.encode("utf-8")) <= 40100,
          f"len={len(snap_part.encode('utf-8'))}")

    # 7c. Fresh-root apply (commits in org/memory/, clone git status stays clean)
    (clone / "org/memory/raw/1999-01-02.md").write_text("## 10:00\n\n### Work\n- Root apply\n")
    write_stub_claude(bin_dir, """
resp = {
    "edits": [],
    "newFiles": [{"path": "wiki/now.md", "content": "# Now\\n*Last updated: 1999-01-02*\\n\\nRoot ok.\\n"}],
    "archiveAppends": [],
    "notesToArchive": [],
    "report": "Updated root now.md",
    "endCodes": codes,
}
""")
    root_env = dict(m_env)
    root_env["BRAIN_DIR"] = str(clone / "org/memory")
    root_env["BRAIN_TIDY_TONIGHT"] = "0"
    r_root = subprocess.run([sys.executable, str(clone / "brain/engine/maintain.py")],
                            env=root_env, capture_output=True, text=True)
    check("fresh-root apply commits in org/memory/ and keeps clone git status clean",
          r_root.returncode == 0 and (clone / "org/memory/wiki/now.md").is_file()
          and git_out(clone, "status", "--porcelain").strip() == "", r_root.stdout + r_root.stderr)

    # 8. Commit pathspec: staged unrelated file stays staged and is NOT in maintenance commit
    b_proj = clone / "work/repo-b"
    b_proj.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(b_proj)], check=True)
    subprocess.run(["git", "-C", str(b_proj), "config", "user.name", "Test"], check=True)
    subprocess.run(["git", "-C", str(b_proj), "config", "user.email", "noreply@anthropic.com"], check=True)
    (b_proj / "app.py").write_text("print(1)\n")
    subprocess.run(["git", "-C", str(b_proj), "add", "app.py"], check=True)
    subprocess.run(["git", "-C", str(b_proj), "commit", "-qm", "init"], check=True)

    run_setup(clone, home, "project", "repo-b", "--name", "Repo B", "--layout", "B", "--apply")
    subprocess.run(["git", "-C", str(b_proj), "add", "org"], check=True)
    subprocess.run(["git", "-C", str(b_proj), "commit", "-qm", "add brain"], check=True)

    # Stage an unrelated code change
    (b_proj / "app.py").write_text("print(2)\n")
    subprocess.run(["git", "-C", str(b_proj), "add", "app.py"], check=True)
    (b_proj / "org/memory/raw/1999-01-02.md").write_text("## 10:00\n\n### Work\n- Tested pathspec\n")
    write_stub_claude(bin_dir, """
resp = {
    "edits": [],
    "newFiles": [{"path": "wiki/now.md", "content": "# Now\\n*Last updated: 1999-01-02*\\n\\nPathspec ok.\\n"}],
    "archiveAppends": [],
    "notesToArchive": [],
    "report": "Updated now.md",
    "endCodes": codes,
}
""")
    b_env = dict(m_env)
    b_env["BRAIN_DIR"] = str(b_proj / "org/memory")
    b_env["BRAIN_TIDY_TONIGHT"] = "0"
    r_b = subprocess.run([sys.executable, str(clone / "brain/engine/maintain.py")],
                         env=b_env, capture_output=True, text=True)
    committed_files = git_out(b_proj, "show", "--name-only", "--format=", "HEAD").splitlines()
    still_staged = git_out(b_proj, "diff", "--cached", "--name-only").splitlines()
    check("commit pathspec keeps unrelated staged file out of maintenance commit",
          r_b.returncode == 0 and "app.py" not in committed_files and "app.py" in still_staged
          and "(branch " in r_b.stdout, r_b.stdout + r_b.stderr)

    # 9. Paths with spaces: hooks shell-quoted and check passes
    spaced_clone = tmp / "My OpenOrg"
    spaced_home = tmp / "Home Space"
    spaced_home.mkdir()
    make_clone(PROJECTS, spaced_clone)
    check("temp clone built for path with spaces", (spaced_clone / "brain/engine/setup.py").is_file())
    run_setup(spaced_clone, spaced_home, "settings", "--owner", "Alice", "--language", "en", "--preset", "claude-gemini", "--apply")
    run_setup(spaced_clone, spaced_home, "hooks", "--apply")
    run_setup(spaced_clone, spaced_home, "commands", "--apply")
    run_setup(spaced_clone, spaced_home, "jobs", "--no-load", "--apply")
    sp_claude = json.loads((spaced_home / ".claude/settings.json").read_text())
    sp_cmd = sp_claude["hooks"]["Stop"][0]["hooks"][0]["command"]
    sp_guard = sp_claude["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
    sp_check_code, sp_check_out = run_setup(spaced_clone, spaced_home, "check")
    check("paths with spaces shell-quoted in hooks and check passes",
          sp_check_code == 0
          and shlex.split(sp_cmd) == [str((spaced_clone / "brain/engine/logger/claude.sh").resolve())]
          and shlex.split(sp_guard) == ["python3", str((spaced_clone / "brain/engine/guard-wiki.py").resolve())],
          sp_check_out)

# An organisation folder under ~/Documents (or Desktop, Downloads, iCloud):
# macOS blocks launchd jobs there, so check flags it and jobs refuses.
with tempfile.TemporaryDirectory() as tdoc:
    dhome = Path(tdoc) / "home"
    for name in ("Documents", "Desktop"):
        dclone = dhome / name / "projects"
        make_clone(PROJECTS, dclone)
        code, out = run_setup(dclone, dhome, "check")
        check(f"check flags an organisation folder under ~/{name}", code != 0 and f"under ~/{name}" in out, out)
        code, out = run_setup(dclone, dhome, "jobs", "--no-load")
        check(f"jobs refuses under ~/{name}", code != 0 and "Operation not permitted" in out, out)
    okclone = dhome / "projects"
    make_clone(PROJECTS, okclone)
    code, out = run_setup(okclone, dhome, "check")
    check("check does not flag ~/projects", "macOS blocks scheduled jobs" not in out, out)

# The openorg-setup skill: one text in both discovery paths, valid frontmatter,
# and every setup.py subcommand it names exists (instructions cannot drift).
sk_a = PROJECTS / ".agents/skills/openorg-setup/SKILL.md"
sk_c = PROJECTS / ".claude/skills/openorg-setup/SKILL.md"
check("openorg-setup skill exists in .agents and .claude as real files, not symlinks",
      sk_a.is_file() and sk_c.is_file()
      and not any(x.is_symlink() for s in (sk_a, sk_c) for x in (s, s.parent, s.parent.parent, s.parent.parent.parent)))
if sk_a.is_file() and sk_c.is_file():
    ta = sk_a.read_text()
    check("openorg-setup skill copies are identical", ta == sk_c.read_text(), "copy .agents/skills/openorg-setup/SKILL.md to .claude/skills/openorg-setup/")
    fm = ta.split("---", 2)[1] if ta.startswith("---") else ""
    check("openorg-setup frontmatter has name and description",
          re.search(r"^name: openorg-setup$", fm, re.M) and re.search(r"^description: \S", fm, re.M), fm)
    subs = set(re.findall(r'add_parser\("([\w-]+)"', (PROJECTS / "brain/engine/setup.py").read_text()))
    named = set(re.findall(r"setup\.py (\w[\w-]*)", ta))
    check("openorg-setup names only existing setup.py subcommands", named and named <= subs, f"{sorted(named - subs)}")

print(f"bad {bad}")
sys.exit(1 if bad else 0)
