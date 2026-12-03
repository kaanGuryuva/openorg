#!/usr/bin/env python3
"""Roles, not models:
the copy's settings presets are complete, and health.sh checks the Gemini
(agy) logger only when the install uses agy. Runs health.sh in a temp copy
of the engine with HOME faked. Exit 1 on any failure."""
import json, os, shutil, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENGINE = HERE.parent / "engine"
OVERLAY = HERE.parent / "templates" / "settings"
ROLES = ["worker", "test", "planner", "reviewer", "low-limit-reviewer", "complex"]
bad = 0


def check(name, cond, detail=""):
    global bad
    print(("ok   " if cond else "FAIL ") + name + ("" if cond else f"\n     {detail[-1200:]}"))
    bad += 0 if cond else 1


presets = {p.name: json.loads(p.read_text()) for p in OVERLAY.glob("*.json")}
check("two presets ship", set(presets) == {"claude.json", "claude-gemini.json"}, str(set(presets)))
for name, s in presets.items():
    w = s.get("workers", {})
    check(f"{name}: every role present", all(r in w for r in ROLES), str(list(w)))
    check(f"{name}: every role has provider and model",
          all(w[r].get("provider") in ("agy", "claude") and w[r].get("model") for r in ROLES if r in w))
    check(f"{name}: agy roles have a pane name",
          all(w[r].get("name") for r in ROLES if r in w and w[r].get("provider") == "agy"))
    check(f"{name}: generic identity, no projects",
          s.get("identity", {}).get("owner") == "Owner" and s.get("projects") == {} and s.get("language") == "en")
    check(f"{name}: logger provider valid", s.get("logging", {}).get("summary_provider") in ("claude", "antigravity"))
claude_only = presets.get("claude.json", {})
check("default preset is Claude only",
      all(v.get("provider") == "claude" for v in claude_only.get("workers", {}).values())
      and claude_only.get("logging", {}).get("summary_provider") == "claude")


def health(settings):
    tmp = Path(tempfile.mkdtemp())
    try:
        root = tmp / "projects"
        shutil.copytree(ENGINE, root / "brain/engine", ignore=shutil.ignore_patterns("__pycache__"))
        (root / "org/memory/raw").mkdir(parents=True)
        (root / "org/settings.json").write_text(settings if isinstance(settings, str) else json.dumps(settings))
        env = {**os.environ, "HOME": str(tmp), "BRAIN_DIR": str(root / "org/memory")}
        r = subprocess.run(["bash", str(root / "brain/engine/health.sh")], env=env, cwd=root,
                           capture_output=True, text=True, timeout=120)
        return r.stdout + r.stderr
    finally:
        shutil.rmtree(tmp)


out = health(presets["claude.json"])
check("Claude-only install: no Gemini logger row", "Gemini" not in out and "Claude logger" in out, out)
out = health(presets["claude-gemini.json"])
check("agy install: Gemini logger checked (broken here: no ~/.gemini)", "Gemini logger" in out, out)
out = health({})
check("empty settings: no agy, no Gemini row", "Gemini" not in out, out)
only_worker = json.loads(json.dumps(presets["claude.json"]))
only_worker["workers"]["worker"]["provider"] = "agy"
check("one agy worker alone turns the Gemini row on", "Gemini logger" in health(only_worker))
only_log = json.loads(json.dumps(presets["claude.json"]))
only_log["logging"]["summary_provider"] = "antigravity"
check("antigravity logger alone turns the Gemini row on", "Gemini logger" in health(only_log))
for label, bad_value in [("string workers", {"workers": "x", "logging": ["y"]}), ("corrupt json", "{not json")]:
    out = health(bad_value)
    check(f"malformed settings ({label}): no crash, no Gemini row", "Gemini" not in out and "Claude logger" in out, out)

print(f"bad {bad}")
sys.exit(1 if bad else 0)
