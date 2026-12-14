#!/usr/bin/env python3
"""Tests for brain/engine/push-memory.sh. Temp repos and a local bare remote only."""
import json
import random
import shutil
import string
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "engine" / "push-memory.sh"
bad = 0


def check(name, ok, detail=""):
    global bad
    print(("ok   " if ok else "FAIL ") + name)
    if not ok:
        bad += 1
        print("     " + detail[-1200:])


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t" + "@" + "example.com", *args],
                          capture_output=True, text=True)


def commit(repo, name, text):
    (repo / name).write_text(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", name)


def run(root, *args, env=None):
    r = subprocess.run(["/bin/bash", str(root / "brain/engine/push-memory.sh"), *map(str, args)],
                       capture_output=True, text=True, env=env)
    global last_code
    last_code = r.returncode
    return r.stdout + r.stderr


last_code = 0


tmp = Path(tempfile.mkdtemp())
try:
    root = tmp / "org-root"
    (root / "brain/engine").mkdir(parents=True)
    (root / "org").mkdir()
    shutil.copy2(SCRIPT, root / "brain/engine/push-memory.sh")
    settings = root / "org/settings.json"
    remote = tmp / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)], check=True)
    repo = tmp / "mem"
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    commit(repo, "a.md", "one\n")
    git(repo, "remote", "add", "origin", str(remote))
    git(repo, "push", "-q", "-u", "origin", "main")
    commit(repo, "b.md", "two\n")

    ahead = lambda r: git(r, "rev-list", "--count", "@{u}..HEAD").stdout.strip()
    settings.write_text(json.dumps({"maintenance": {"model": "m"}}))
    out = run(root)
    check("off by default: nothing pushed, nothing said", out == "" and ahead(repo) == "1", out)

    settings.write_text(json.dumps({"maintenance": {"push": True}}))
    out = run(root)
    check("old push: true alone: nothing pushed, says why", "push_repos" in out and ahead(repo) == "1", out)
    settings.write_text(json.dumps({"maintenance": {"push": True, "push_repos": []}}))
    out = run(root)
    check("empty push_repos (with old push: true): nothing pushed, nothing said", out == "" and ahead(repo) == "1", out)
    settings.write_text(json.dumps({"maintenance": {"push_repos": None}}))
    out = run(root)
    check("push_repos null: nothing pushed", "must be a list" in out and ahead(repo) == "1", out)
    settings.write_text(json.dumps({"maintenance": "x"}))
    out = run(root)
    check("malformed maintenance: nothing pushed, no traceback", "unreadable" in out and "Traceback" not in out, out)
    settings.write_text(json.dumps({"maintenance": {"push_repos": str(repo)}}))
    out = run(root)
    check("push_repos not a list: nothing pushed", "must be a list" in out and ahead(repo) == "1", out)

    other = tmp / "other"
    subprocess.run(["git", "clone", "-q", str(remote), str(other)], check=True)
    commit(other, "o.md", "o\n")
    settings.write_text(json.dumps({"maintenance": {"push_repos": [str(repo)]}}))
    out = run(root, "--dry-run")
    check("dry run: says would push, pushes nothing", "would push 1" in out and ahead(repo) == "1", out)
    out = run(root, "--only", other)
    check("--only filters the list: unlisted argument not pushed", out == "" and ahead(other) == "1" and ahead(repo) == "1", out)
    out = run(root)
    check("unlisted repo never pushed", ahead(other) == "1", out)
    check("listed repo pushed", "pushed 1 commit" in out and ahead(repo) == "0", out)
    commit(repo, "b2.md", "two\n")
    out = run(root, repo)
    check("bare repo argument without --only: nothing pushed", "need --only" in out and ahead(repo) == "1", out)
    out = run(root, "--only")
    check("--only with no repos: nothing pushed", out == "" and ahead(repo) == "1", out)
    out = run(root, "--only", repo, "--dry-run")
    check("--dry-run after other arguments still a dry run", "would push 1" in out and ahead(repo) == "1", out)
    out = run(root, "--only", repo)
    check("argument that is listed: pushed", "pushed 1 commit" in out and ahead(repo) == "0", out)
    out = run(root)
    check("up to date said once", "up to date" in out, out)

    key = "ghp_" + "".join(random.choice(string.ascii_letters + string.digits) for _ in range(36))
    commit(repo, "c.py", f'TOKEN = "{key}"\n')
    out = run(root)
    check("secret in outgoing commit: not pushed", "not pushed" in out and key not in out
          and git(repo, "rev-list", "--count", "@{u}..HEAD").stdout.strip() == "1", out)
    git(repo, "reset", "-q", "--hard", "HEAD~1")

    commit(repo, "d.md", "three\n")
    git(repo, "remote", "set-url", "origin", str(tmp / "gone.git"))
    out = run(root)
    check("unreachable remote: one line, exit 0", "push failed, will retry" in out and last_code == 0
          and len(out.strip().splitlines()) == 1, out)

    lone = tmp / "lone"
    subprocess.run(["git", "init", "-q", str(lone)], check=True)
    commit(lone, "a.md", "x\n")
    home = tmp / "home"
    home.mkdir()
    lone_home = home / "lone"
    shutil.move(str(lone), str(lone_home))
    (root / "rel").mkdir()
    subprocess.run(["git", "init", "-q", str(root / "rel")], check=True)
    commit(root / "rel", "r.md", "r\n")
    settings.write_text(json.dumps({"maintenance": {"push_repos": ["~/lone", "rel", str(repo / "sub"), str(tmp / "missing"), 3]}}))
    (repo / "sub").mkdir(exist_ok=True)
    import os
    out = run(root, env={**os.environ, "HOME": str(home)})
    check("~/ path resolved: no upstream, skipped", "lone: no upstream, skipped" in out, out)
    check("relative path resolved against the organisation root", "rel: no upstream, skipped" in out, out)
    check("sub-folder of a repo: not a top folder, skipped", "sub is not a git repository's top folder" in out, out)
    check("missing path: skipped", "missing is not a git repository's top folder" in out, out)
    check("non-string entry: said, skipped", "not a path: 3" in out, out)

    home_remote = tmp / "home.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(home_remote)], check=True)
    tracked = tmp / "tracked"
    subprocess.run(["git", "init", "-q", "-b", "main", str(tracked)], check=True)
    commit(tracked, "t.md", "t\n")
    git(tracked, "remote", "add", "home", str(home_remote))
    git(tracked, "remote", "add", "origin", str(tmp / "nowhere.git"))
    git(tracked, "push", "-q", "-u", "home", "main")
    commit(tracked, "t2.md", "t2\n")
    settings.write_text(json.dumps({"maintenance": {"push_repos": [str(tracked)]}}))
    out = run(root)
    check("pushes to the tracked remote, not origin", "pushed 1 commit" in out and ahead(tracked) == "0", out)

    spaced = tmp / "with space"
    subprocess.run(["git", "clone", "-q", str(remote), str(spaced)], check=True)
    commit(spaced, "s.md", "s\n")
    settings.write_text(json.dumps({"maintenance": {"push_repos": [str(spaced)]}}))
    out = run(root, "--only", spaced)
    check("path with a space: pushed", "pushed 1 commit" in out and ahead(spaced) == "0", out)
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print(f"\n{'all passed' if not bad else str(bad) + ' failed'}")
raise SystemExit(1 if bad else 0)
