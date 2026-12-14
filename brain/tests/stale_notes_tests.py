#!/usr/bin/env python3
"""Tests for brain/engine/stale_notes.py and its line in ops/status.sh.

Runs in a temp HOME and a temp organisation tree; patterns are made up."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
MEM = str(Path(".claude", "projects", "-a-p1", "memory"))  # a temp HOME's Claude memory folder
FAILED = []


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name)
    if not ok:
        FAILED.append(name)
        if detail:
            print("     " + detail.replace("\n", "\n     "))


def write(root, rel, text):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)


def main():
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        org, home = tmp / "org-root", tmp / "home"
        shutil.copytree(REPO / "brain/engine", org / "brain/engine", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(REPO / "ops", org / "ops", ignore=shutil.ignore_patterns("STATUS.md", "inbox"))
        (org / "ops" / "inbox").mkdir()
        (org / "ops/jobs.md").write_text("# Jobs\n\n```jobs\n```\n")
        write(org, "org/memory/AGENTS.md", "x\n")
        write(org, "work/p1/org/memory/AGENTS.md", "x\n")
        env = {**os.environ, "HOME": str(home)}
        script = org / "brain/engine/stale_notes.py"

        def run():
            r = subprocess.run([sys.executable, str(script)], env=env, capture_output=True, text=True)
            return r.returncode, r.stdout, r.stderr

        code, out, err = run()
        check("no settings: silent, exit 0", code == 0 and out == "", out + err)

        write(org, "org/settings.json", json.dumps({"retired": []}))
        write(home, f"{MEM}/old.md", "zorblax\n")
        code, out, err = run()
        check("empty retired: silent, exit 0", code == 0 and out == "" and err == "", out + err)
        for bad in ("true", '"x"', '[{"pattern": ""}, {"why": "no pattern"}, 3]'):
            write(org, "org/settings.json", '{"retired": %s}' % bad)
            code, out, err = run()
            check(f"malformed retired {bad}: stderr, exit 0, no hits", code == 0 and out == "" and "stale_notes:" in err, out + err)

        settings = {"retired": [{"pattern": r"\bzorblax\b", "why": "zorblax retired"},
                                {"pattern": r"every widget request", "why": "routes widgets"}]}
        write(org, "org/settings.json", json.dumps(settings))
        write(home, f"{MEM}/old.md", "Send it to Zorblax for every widget request.\n")
        write(home, f"{MEM}/fine.md", "A zorblaxing day, nothing retired.\n")
        write(org, "work/p1/.claude/agents/w.md", "description: Use for every widget request.\n")
        write(org, "work/p1/repo/.claude/agents/w2.md", "description: Use for every widget request.\n")
        write(org, "work/p1/node_modules/x/.claude/agents/w3.md", "every widget request\n")
        write(org, "work/p1/a/b/.claude/agents/deep.md", "every widget request\n")
        code, out, err = run()
        lines = out.splitlines()
        check("memory note hit, ~/ path, first matching reason once",
              f"~/{MEM}/old.md — zorblax retired" in lines and "routes widgets" not in out.split("old.md")[1].split("\n")[0], out)
        check("word boundary: no hit on a longer word", not any("fine.md" in l for l in lines), out)
        check("agent file at project root", any(l.startswith("work/p1/.claude/agents/w.md") for l in lines), out)
        check("agent file one level down", any("work/p1/repo/.claude/agents/w2.md" in l for l in lines), out)
        check("deeper folders not walked", not any("node_modules" in l or "deep.md" in l for l in lines), out)
        check("each file once", len(lines) == len(set(lines)) == 3, out)

        settings["retired"].append({"pattern": "(", "why": "broken"})
        write(org, "org/settings.json", json.dumps(settings))
        code, out, err = run()
        check("bad regex: stderr, exit 0, others still checked", code == 0 and "bad entry" in err and "old.md" in out, out + err)

        bin_dir = tmp / "bin"
        bin_dir.mkdir()
        (bin_dir / "launchctl").write_text("#!/bin/sh\n")
        (bin_dir / "launchctl").chmod(0o755)
        s_env = {**env, "PATH": f"{bin_dir}:{os.environ['PATH']}"}
        s_r = subprocess.run(["bash", str(org / "ops/status.sh")], env=s_env, capture_output=True, text=True)
        s_out = s_r.stdout
        check("status.sh lists stale notes as info, shows the warning, exits 0",
              s_r.returncode == 0 and "bad entry" in s_r.stderr and "🧹 3" in s_out and "  - work/p1/.claude/agents/w.md" in s_out and "problems: 0" in s_out, s_out)

    print("\nall passed" if not FAILED else f"\n{len(FAILED)} failed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
