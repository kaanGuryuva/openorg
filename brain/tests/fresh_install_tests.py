#!/usr/bin/env python3
"""Tests for fresh-install and isolation fixes."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENGINE = HERE.parent / "engine"

bad = 0


def check(name, cond, detail=""):
    global bad
    if cond:
        print(f"ok   {name}")
    else:
        bad += 1
        print(f"BAD  {name}: {detail}")


# 1. state_path creates ~/.local/state/openorg/<id> on a fresh HOME without BRAIN_DIR
#    (for root and work/<project>), health.sh reports logger normally, backup_root uses
#    the state folder, and logger/claude.sh + logger/gemini.sh use the state folder.
with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as org:
    home_p = Path(home)
    org_p = Path(org)
    (org_p / "org" / "memory" / "wiki").mkdir(parents=True)
    (org_p / "org" / "memory" / "raw").mkdir(parents=True)
    (org_p / "org" / "memory" / "AGENTS.md").write_text("# Agents\n")
    (org_p / "org" / "memory" / "INDEX.md").write_text("# Index\n")
    (org_p / "org" / "memory" / "wiki" / "now.md").write_text("# Now\n")
    (org_p / "work" / "demo" / "org" / "memory" / "wiki").mkdir(parents=True)
    (org_p / "work" / "demo" / "org" / "memory" / "AGENTS.md").write_text("# Agents\n")
    (org_p / "org" / "settings.json").write_text(json.dumps({
        "language": "en",
        "workers": {"worker": {"provider": "claude", "model": "claude-sonnet-5-5"}},
        "logging": {"summary_provider": "claude", "summary_model": "claude-haiku-5-5"},
    }))
    shutil.copytree(str(ENGINE), str(org_p / "brain" / "engine"))

    claude_dir = home_p / ".claude"
    claude_dir.mkdir()
    (claude_dir / "settings.json").write_text(json.dumps({
        "hooks": {"Stop": [{"hooks": [{"command": str(org_p / "brain" / "engine" / "logger" / "claude.sh")}]}]}
    }))

    env = {k: v for k, v in os.environ.items() if k != "BRAIN_DIR"}
    env["HOME"] = str(home_p)
    mem_dir = str(org_p / "org" / "memory")
    out = subprocess.check_output(
        ["python3", "-c",
         f"import sys; sys.path.insert(0, {str(org_p / 'brain' / 'engine')!r}); "
         f"import where; print(where.state_path({mem_dir!r}, 'claude-state.json'))"],
        env=env, text=True,
    ).strip()
    expected_state = home_p / ".local" / "state" / "openorg" / "root" / "claude-state.json"
    check("state_path creates folder on fresh HOME without BRAIN_DIR",
          out == str(expected_state) and expected_state.parent.is_dir(),
          f"got {out!r}")

    work_mem = str(org_p / "work" / "demo" / "org" / "memory")
    work_out = subprocess.check_output(
        ["python3", "-c",
         f"import sys; sys.path.insert(0, {str(org_p / 'brain' / 'engine')!r}); "
         f"import where; print(where.state_path({work_mem!r}, 'claude-state.json'))"],
        env=env, text=True,
    ).strip()
    expected_work = home_p / ".local" / "state" / "openorg" / "work-demo" / "claude-state.json"
    check("state_path creates work-<project> folder without BRAIN_DIR",
          work_out == str(expected_work) and expected_work.parent.is_dir(),
          f"got {work_out!r}")

    # backup_root on fresh HOME
    b_env = dict(env)
    b_env["BRAIN_DIR"] = work_mem
    b_out = subprocess.check_output(
        ["python3", "-c",
         f"import sys; sys.path.insert(0, {str(org_p / 'brain' / 'engine')!r}); "
         f"import maintain; print(maintain.backup_root())"],
        env=b_env, text=True,
    ).strip()
    expected_backup = str(home_p / ".local" / "state" / "openorg" / "work-demo" / "backups")
    check("backup_root uses state folder on fresh HOME",
          b_out == expected_backup, f"got {b_out!r}")

    expected_state.write_text("12345\n")
    h_env = dict(env)
    h_env["BRAIN_DIR"] = mem_dir
    h = subprocess.run(["bash", str(org_p / "brain" / "engine" / "health.sh")],
                       env=h_env, capture_output=True, text=True)
    check("health.sh reports logger normally on fresh HOME",
          "✓ Claude logger wrote 0h ago" in h.stdout,
          h.stdout)

    # Missed nights and account refusals are named, not reported as success.
    log_p = Path(mem_dir) / "raw" / "launchd-maintain.log"
    log_p.parent.mkdir(parents=True, exist_ok=True)
    health = ["bash", str(org_p / "brain" / "engine" / "health.sh")]
    log_p.write_text("Processing 1 raw log(s)\nMaintenance complete\n")
    old = time.time() - 50 * 3600
    os.utime(log_p, (old, old))
    h = subprocess.run(health, env=h_env, capture_output=True, text=True)
    check("health.sh flags a run older than 26h", "no run for 50 hours" in h.stdout, h.stdout)
    log_p.write_text("Processing 1 raw log(s)\nMaintenance complete\n")
    h = subprocess.run(health, env=h_env, capture_output=True, text=True)
    check("health.sh: fresh successful run is ok", "last run succeeded" in h.stdout, h.stdout)
    log_p.write_text("Processing 1 raw log(s)\nAPI Error: 403 {\"error\":{\"type\":\"oauth_not_allowed_for_organization\"}}\nMaintenance failed\n")
    h = subprocess.run(health, env=h_env, capture_output=True, text=True)
    check("health.sh names an account refusal", "Claude refused the account" in h.stdout, h.stdout)

    # Logger shell scripts create state folder, never .claude or .gemini inside memory
    l_env = dict(env)
    l_env["BRAIN_LOGGER_DRYRUN"] = "1"
    for script, old_sub in [("claude.sh", ".claude"), ("gemini.sh", ".gemini")]:
        sh_path = org_p / "brain" / "engine" / "logger" / script
        r = subprocess.run(["bash", str(sh_path)],
                           input=json.dumps({"cwd": str(org_p / "work" / "demo")}),
                           env=l_env, capture_output=True, text=True)
        check(f"{script} resolves BRAIN_DIR and avoids memory/{old_sub}",
              r.returncode == 0 and "work/demo/org/memory" in r.stdout
              and not (org_p / "work" / "demo" / "org" / "memory" / old_sub).exists(),
              r.stdout + r.stderr)

    # Logger shell fallback when where.py is absent still writes under ~/.local/state/openorg
    fb_home = Path(tempfile.mkdtemp(prefix="oo-fb-home-"))
    try:
        fb_dir = org_p / "isolated-logger"
        fb_dir.mkdir()
        shutil.copy2(str(ENGINE / "logger" / "claude.sh"), str(fb_dir / "claude.sh"))
        shutil.copy2(str(ENGINE / "logger" / "gemini.sh"), str(fb_dir / "gemini.sh"))
        fb_env = dict(l_env)
        fb_env["HOME"] = str(fb_home)
        fb_env["BRAIN_DIR"] = work_mem
        for script, old_sub in [("claude.sh", ".claude"), ("gemini.sh", ".gemini")]:
            subprocess.run(["bash", str(fb_dir / script)], input="{}", env=fb_env, check=True,
                           capture_output=True, text=True)
            check(f"{script} fallback uses ~/.local/state/openorg, not memory/{old_sub}",
                  (fb_home / ".local" / "state" / "openorg").is_dir()
                  and not (Path(work_mem) / old_sub).exists(),
                  str(fb_home))
    finally:
        shutil.rmtree(fb_home, ignore_errors=True)


# 2. capture_taste creates org/taste/raw/ when missing
with tempfile.TemporaryDirectory() as tmp_taste:
    mem_taste = Path(tmp_taste) / "org" / "memory"
    mem_taste.mkdir(parents=True)
    env_taste = dict(os.environ)
    env_taste["BRAIN_DIR"] = str(mem_taste)
    target_raw = os.path.join(tmp_taste, "org", "taste", "raw")
    code_taste = (
        f"import sys; sys.path.insert(0, {str(ENGINE)!r}); sys.path.insert(0, {str(ENGINE / 'logger')!r}); "
        f"import shared; shared.TASTE_RAW = {target_raw!r}; "
        f"shared.capture_taste('CLAUDE: [TASTE] keep margins generous')"
    )
    subprocess.run(["python3", "-c", code_taste], env=env_taste, check=True)
    day_file = os.path.join(target_raw, f"{time.strftime('%Y-%m-%d')}.md")
    check("capture_taste creates org/taste/raw/ and writes line",
          os.path.isfile(day_file) and "[TASTE] keep margins generous" in Path(day_file).read_text(),
          target_raw)


# 3. Real maintain.py path: reads model from org/settings.json via model_settings(),
#    includes TOPIC_INSTRUCTIONS even on an empty wiki (no now.md), adds Co-Authored-By
#    trailer for model commits, and omits trailer on archive_alone() commits.
with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as repo:
    home_p = Path(home)
    repo_p = Path(repo)
    subprocess.run(["git", "init", "-q"], cwd=repo_p, check=True)
    subprocess.run(["git", "config", "user.email", "noreply@anthropic.com"], cwd=repo_p, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=repo_p, check=True)
    shutil.copytree(str(ENGINE), str(repo_p / "brain" / "engine"))
    mem = repo_p / "org" / "memory"
    (mem / "wiki").mkdir(parents=True)  # empty wiki: no now.md yet
    (mem / "raw").mkdir(parents=True)
    (mem / "notes").mkdir(parents=True)
    (mem / "AGENTS.md").write_text("# Agents\n")
    (mem / "INDEX.md").write_text("# Index\n")
    (mem / "QUESTIONS.md").write_text("# Questions\n")
    (repo_p / "org" / "settings.json").write_text(json.dumps({
        "maintenance": {"provider": "claude", "model": "claude-sonnet-5-5", "effort": "medium"}
    }))
    (mem / "raw" / "1999-01-01-empty.md").write_text("")
    (mem / "raw" / "1999-01-02.md").write_text("## 10:00\n\n### Work\n- Added now.md\n")
    subprocess.run(["git", "add", "."], cwd=repo_p, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=repo_p, check=True)

    # Stub claude CLI that reads end codes from the temp folder and records the prompt
    bin_dir = home_p / "bin"
    bin_dir.mkdir()
    prompt_log = home_p / "prompt.txt"
    stub_claude = bin_dir / "claude"
    stub_claude.write_text(f"""#!/usr/bin/env python3
import json, pathlib, re, sys
prompt = sys.stdin.read()
pathlib.Path({str(prompt_log)!r}).write_text(prompt)
folder = pathlib.Path.cwd()
codes = []
for f in sorted(folder.rglob("*")):
    if f.is_file():
        m = re.search(r"--- END OF FILE ([0-9a-f]+) ---", f.read_text())
        if m:
            codes.append({{"path": str(f.relative_to(folder)), "code": m.group(1)}})
resp = {{
    "edits": [],
    "newFiles": [{{"path": "wiki/now.md", "content": "# Now\\n*Last updated: 1999-01-02*\\n\\nCreated.\\n"}}],
    "archiveAppends": [],
    "notesToArchive": [],
    "report": "Created now.md",
    "endCodes": codes,
}}
print(json.dumps({{"subtype": "success", "is_error": False, "num_turns": 1, "total_cost_usd": 0.0, "structured_output": resp}}))
""")
    stub_claude.chmod(0o755)

    m_env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    m_env["HOME"] = str(home_p)
    m_env["PATH"] = f"{bin_dir}:{os.environ['PATH']}"
    m_env["BRAIN_DIR"] = str(mem)
    m_env["BRAIN_TIDY_TONIGHT"] = "0"
    r = subprocess.run(["python3", str(repo_p / "brain" / "engine" / "maintain.py")],
                       env=m_env, capture_output=True, text=True)
    check("real maintain.py run succeeds on empty wiki", r.returncode == 0, r.stdout + r.stderr)
    prompt_text = prompt_log.read_text() if prompt_log.is_file() else ""
    check("empty wiki compile prompt includes TOPIC_INSTRUCTIONS",
          "This wiki uses topic pages." in prompt_text and "If wiki/now.md does not exist yet" in prompt_text,
          prompt_text[:200])

    log_msgs = subprocess.check_output(
        ["git", "log", "-n", "2", "--format=%B===SEP==="], cwd=repo_p, text=True
    ).split("===SEP===")
    model_msg, archive_msg = log_msgs[0], log_msgs[1]
    check("model commit carries configured model Co-Authored-By trailer",
          "Co-Authored-By: claude-sonnet-5-5 <noreply@anthropic.com>" in model_msg, model_msg)
    check("archive_alone commit has no Co-Authored-By trailer",
          "Co-Authored-By:" not in archive_msg, archive_msg)


# 4. where.py --list finds root and generic projects (app, site) in a temp org tree
with tempfile.TemporaryDirectory() as list_root:
    list_p = Path(list_root).resolve()
    shutil.copytree(str(ENGINE), str(list_p / "brain" / "engine"), ignore=shutil.ignore_patterns("__pycache__"))
    (list_p / "org" / "memory").mkdir(parents=True)
    (list_p / "org" / "memory" / "AGENTS.md").write_text("# Agents\n")
    for proj in ("app", "site"):
        (list_p / "work" / proj / "org" / "memory").mkdir(parents=True)
        (list_p / "work" / proj / "org" / "memory" / "AGENTS.md").write_text("# Agents\n")
    listed = subprocess.check_output(["python3", str(list_p / "brain" / "engine" / "where.py"), "--list"], text=True).splitlines()
    expected_projects = [
        str(list_p),
        str(list_p / "work" / "app"),
        str(list_p / "work" / "site"),
    ]
    check("where.py --list finds root and projects", listed == expected_projects, f"got {listed}")

print("bad", bad)
sys.exit(1 if bad else 0)
