#!/usr/bin/env python3
"""Tests for chunked maintenance.

Builds a throwaway org tree (engine copied, one project work/t), a fake HOME
with the state folder, and a stub `claude` that answers from the masked copies.
Never touches the real tree or the real state. Prints one line per case and
"bad <n>"; exit 1 when any case failed.
"""
import json
import re
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REAL = Path(__file__).resolve().parents[2]

STUB = r'''#!/usr/bin/env python3
import json, os, re, sys, pathlib
prompt = sys.stdin.read()
cwd = pathlib.Path.cwd()
log = pathlib.Path(os.environ["STUB_LOG"])
n = sum(1 for _ in open(log)) + 1 if log.exists() else 1
crash = os.environ.get("STUB_CRASH_AT")
if crash and int(crash) == n:
    with open(log, "a") as f: f.write(json.dumps({"call": n, "crash": True}) + "\n")
    print("stub crash", file=sys.stderr); sys.exit(1)
codes, raw_text, notes = [], "", []
for path in sorted(cwd.rglob("*.md")):
    rel = str(path.relative_to(cwd))
    text = path.read_text()
    m = re.search(r"--- END OF FILE ([0-9a-f]+) ---", text)
    codes.append({"path": rel, "code": m.group(1)})
    if rel.startswith("raw/"):
        raw_text += text
    if rel.startswith("notes/"):
        notes.append(path.name)
        raw_text += text
skip = os.environ.get("STUB_SKIP")
if skip and "SKIPREAD" in raw_text:
    flag = pathlib.Path(os.environ["STUB_LOG"] + ".skipped")
    if skip == "always" or not flag.exists():
        flag.write_text("1")
        codes = [c for c in codes if "SKIPREAD" not in (cwd / c["path"]).read_text()]
append = os.environ.get("STUB_APPEND")
if append:
    with open(append, "a") as f: f.write("\n## 23:59\nlate line\n")
heads = re.findall(r"^## (S\d+)", raw_text, re.M)
with open(log, "a") as f: f.write(json.dumps({"call": n, "sections": heads, "notes": notes, "bytes": len(raw_text)}) + "\n")
fail_over = int(os.environ.get("STUB_FAIL_OVER", "0") or 0)
many = ("POISON" in raw_text) or (fail_over and len(raw_text) > fail_over)
now = (cwd / "wiki" / "now.md").read_text()
real = [{"path": "wiki/now.md", "old": "x", "new": "y"}] if "\nx\n" in now else [{"path": "wiki/now.md", "old": "y", "new": "x"}]
edits = [{"path": "wiki/now.md", "old": "x", "new": "y"}] * 120 if many else real
out = {"edits": edits, "newFiles": [], "archiveAppends": [], "notesToArchive": notes,
       "report": f"stub call {n}", "endCodes": codes}
print(json.dumps({"subtype": "success", "is_error": False, "num_turns": 1, "total_cost_usd": 0,
                  "structured_output": out}))
'''


def section(i, size=1000):
    body = f"## S{i}\n" + ("lorem ipsum " * (size // 12)) + "\n"
    return body


class Tree:
    def __init__(self, round_bytes=40000):
        self.tmp = Path(tempfile.mkdtemp(prefix="chunk-test-"))
        self.root = self.tmp / "projects"
        shutil.copytree(REAL / "brain" / "engine", self.root / "brain" / "engine",
                        ignore=shutil.ignore_patterns("__pycache__"))
        (self.root / "org").mkdir(parents=True)
        settings = json.loads((REAL / "brain" / "templates" / "settings" / "claude.json").read_text())
        settings["maintenance"]["round_bytes"] = round_bytes
        (self.root / "org" / "settings.json").write_text(json.dumps(settings))
        self.mem = self.root / "work" / "t" / "org" / "memory"
        for d in ("raw", "notes", "wiki"):
            (self.mem / d).mkdir(parents=True)
        (self.mem / "AGENTS.md").write_text("# agents\n")
        (self.mem / "INDEX.md").write_text("# index\n")
        (self.mem / "QUESTIONS.md").write_text("# Open questions\n\n## For Alex\n\n## For the code\n")
        (self.mem / "wiki" / "now.md").write_text("# now\n\nx\n")
        proj = self.root / "work" / "t"
        subprocess.run(["git", "init", "-q"], cwd=proj, check=True)
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A"], cwd=proj, check=True)
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "init"], cwd=proj, check=True)
        self.home = self.tmp / "home"
        (self.home / ".local" / "bin").mkdir(parents=True)
        stub = self.home / ".local" / "bin" / "claude"
        stub.write_text(STUB)
        stub.chmod(0o755)
        self.state = self.home / ".local" / "state" / "openorg" / "work-t"
        self.state.mkdir(parents=True)
        self.stub_log = self.tmp / "stub.jsonl"

    def run(self, **env):
        e = dict(os.environ)
        e.update({"HOME": str(self.home), "BRAIN_DIR": str(self.mem), "STUB_LOG": str(self.stub_log),
                  "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                  "GIT_COMMITTER_EMAIL": "t@t", "BRAIN_TIDY_TONIGHT": "0"})
        e.update({k: str(v) for k, v in env.items()})
        r = subprocess.run([sys.executable, str(self.root / "brain" / "engine" / "maintain.py")],
                           cwd=self.mem, env=e, capture_output=True, text=True, timeout=300)
        return r.returncode, r.stdout + r.stderr

    def calls(self):
        if not self.stub_log.exists():
            return []
        return [json.loads(l) for l in self.stub_log.read_text().splitlines()]

    def cursor(self):
        p = self.state / "maintain-cursor.json"
        return json.loads(p.read_text()) if p.exists() else {}

    def raw(self, name, n, start=0, size=1000, poison=None):
        text = f"# Daily Log — {name}\n\n" + "".join(
            section(i, size) + ("POISON\n" if i == poison else "") for i in range(start, start + n))
        (self.mem / "raw" / f"{name}.md").write_text(text)

    def done(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


bad = 0


def case(name, ok, detail=""):
    global bad
    if not ok:
        bad += 1
    print(("ok   " if ok else "BAD  ") + name + ("" if ok else f"\n     {detail[-1500:]}"))


# 1. 30k raw + 2 notes -> one raw round, one notes round, all archived.
t = Tree()
t.raw("1999-12-01", 30)
(t.mem / "notes" / "a.md").write_text("note a " * 1400)
(t.mem / "notes" / "b.md").write_text("note b " * 1400)
code, out = t.run()
c = t.calls()
case("raw then notes rounds", code == 0 and len(c) == 2 and c[0]["notes"] == [] and c[1]["notes"] == ["a.md", "b.md"]
     and not list((t.mem / "raw").glob("*.md")) and not list((t.mem / "notes").glob("*.md"))
     and out.strip().endswith("Maintenance complete."), out)
t.done()

# 2. 90k raw -> 3 rounds, in order, archived; backups do not collide.
t = Tree()
t.raw("1999-12-01", 90)
code, out = t.run()
c = t.calls()
secs = [s for call in c for s in call["sections"]]
case("90k in 3 rounds", code == 0 and len(c) == 3 and secs == [f"S{i}" for i in range(90)]
     and not list((t.mem / "raw").glob("*.md")), out)
t.done()

# 3. Halving: answers over 15k fail -> 40k rounds halve until they fit; nothing deferred.
t = Tree()
t.raw("1999-12-01", 40)
code, out = t.run(STUB_FAIL_OVER=15000)
c = t.calls()
ok_secs = [s for call in c if call["bytes"] <= 15000 for s in call["sections"]]
case("halving until it fits", code == 0 and sorted(ok_secs, key=lambda s: int(s[1:])) == [f"S{i}" for i in range(40)]
     and not (t.mem / "raw" / "deferred").exists() and "retrying as two halves" in out, out)
t.done()

# 4. One poisoned section -> deferred to raw/deferred/, the rest compiled, file archived, exit 0.
t = Tree()
t.raw("1999-12-01", 20, poison=7)
code, out = t.run()
deferred = list((t.mem / "raw" / "deferred").glob("*.md"))
c = t.calls()
compiled = {s for call in c if "S7" not in call["sections"] for s in call["sections"]}
case("single section deferred", code == 0 and len(deferred) == 1 and "## S7" in deferred[0].read_text()
     and compiled == {f"S{i}" for i in range(20)} - {"S7"}
     and not list((t.mem / "raw").glob("*.md")) and "1 deferred" in out
     and out.strip().endswith("Maintenance complete."), out)
status = subprocess.run(["git", "status", "--porcelain"], cwd=t.mem.parent.parent, capture_output=True, text=True).stdout
case("deferred file committed", "deferred" not in status, status)
t.done()

# 5. Crash on call 2 -> exit 1, cursor after round 1; rerun continues without resending round 1.
t = Tree()
t.raw("1999-12-01", 90)
code, out = t.run(STUB_CRASH_AT=2)
cur = t.cursor().get("raw", {}).get("1999-12-01.md", {})
first = t.calls()[0]["sections"]
case("crash leaves cursor", code == 1 and cur.get("offset", 0) > 0 and (t.mem / "raw" / "1999-12-01.md").exists(), out)
t.stub_log.unlink()
code, out = t.run()
again = [s for call in t.calls() for s in call["sections"]]
case("resume from cursor", code == 0 and not set(first) & set(again)
     and set(first) | set(again) == {f"S{i}" for i in range(90)}
     and not list((t.mem / "raw").glob("*.md")), out)
t.done()

# 6. Rewritten prefix -> file left alone with a log line.
t = Tree()
t.raw("1999-12-01", 90)
t.run(STUB_CRASH_AT=2)
p = t.mem / "raw" / "1999-12-01.md"
p.write_text(p.read_text().replace("lorem", "LOREM", 1))
t.stub_log.unlink()
code, out = t.run()
case("prefix mismatch stops that file", code == 0 and "changed before the point" in out and p.exists()
     and t.calls() == [], out)
t.done()

# 7. Today's file grows during the call -> late part kept for the next run.
t = Tree()
today = time.strftime("%Y-%m-%d")
t.raw(today, 10)
code, out = t.run(STUB_APPEND=t.mem / "raw" / f"{today}.md")
late = list((t.mem / "raw").glob(f"{today}.late-*.md"))
case("growing today's file", code == 0 and len(late) == 1 and "late line" in late[0].read_text(), out)
t.done()

# 8. A poisoned note alone -> deferred until it changes; health shows it.
t = Tree()
t.raw("1999-12-01", 2)
(t.mem / "notes" / "p.md").write_text("POISON note\n")
code, out = t.run()
cur = t.cursor()
case("note deferred", code == 0 and "p.md" in cur.get("deferred_notes", {}) and (t.mem / "notes" / "p.md").exists(), out)
t.raw("1999-12-02", 2)
t.stub_log.unlink()
code, out = t.run()
case("deferred note not offered again", code == 0 and all(c["notes"] == [] for c in t.calls()), out)
t.done()

# 9. A note offered on its 7th night -> log line.
t = Tree()
t.raw("1999-12-01", 2)
(t.mem / "notes" / "old.md").write_text("old\n")
(t.state / "maintain-cursor.json").write_text(json.dumps(
    {"raw": {}, "deferred_notes": {}, "notes_seen": {"old.md": [f"1999-11-0{i}" for i in range(1, 7)]}}))
# The stub archives every note it sees; keep this one by poisoning nothing and checking the log line only.
code, out = t.run()
case("7 nights note warning", code == 0 and "offered on 7 nights" in out, out)
t.done()

# 10. Call limit: 5k rounds over 105k -> 20 calls, the rest left, cursor kept.
t = Tree(round_bytes=5000)
t.raw("1999-12-01", 105)
code, out = t.run()
case("20-call limit", code == 0 and len(t.calls()) == 20 and "left for the next run" in out
     and (t.mem / "raw" / "1999-12-01.md").exists() and t.cursor()["raw"]["1999-12-01.md"]["offset"] > 0, out)
t.done()

# 11. Header joins the first section: no call without a section; empty raw archived.
t = Tree()
t.raw("1999-12-01", 3, size=30000)
(t.mem / "raw" / "1999-12-02.md").write_text("")
code, out = t.run()
case("no header-only round; empty log archived", code == 0 and all(c["sections"] for c in t.calls())
     and not list((t.mem / "raw").glob("*.md")), out)
t.done()

# 12. 60-minute window reached -> no new call, work left.
t = Tree()
t.raw("1999-12-01", 10)
code, out = t.run(BRAIN_MAINTAIN_WINDOW=0)
case("time window stop", code == 0 and t.calls() == [] and "left for the next run" in out
     and out.strip().endswith("Maintenance complete."), out)
t.done()

# 13. Notes left by the call limit run next time without any raw log.
t = Tree(round_bytes=5000)
t.raw("1999-12-01", 95)
for i in range(3):
    (t.mem / "notes" / f"n{i}.md").write_text("note " * 1200)
code, out = t.run()
left = t.cursor().get("notes_left")
t.stub_log.unlink()
code2, out2 = t.run()
case("notes left run alone next time", code == 0 and left is True and code2 == 0
     and any(c["notes"] for c in t.calls()) and not list((t.mem / "notes").glob("*.md")), out + out2)
t.done()

# 14. A deferred note that changes is offered again, even with no raw log.
t = Tree()
t.raw("1999-12-01", 2)
note = t.mem / "notes" / "p.md"
note.write_text("POISON note\n")
t.run()
time.sleep(0.01)
note.write_text("fixed note\n")
t.stub_log.unlink()
code, out = t.run()
case("changed deferred note offered again", code == 0 and any(c["notes"] == ["p.md"] for c in t.calls())
     and not note.exists() and "p.md" not in t.cursor()["deferred_notes"], out)
t.done()

# 15. Archived note leaves notes_seen.
t = Tree()
t.raw("1999-12-01", 2)
(t.mem / "notes" / "old.md").write_text("old\n")
code, out = t.run()
case("archived note leaves notes_seen", code == 0 and "old.md" not in t.cursor()["notes_seen"], out)
t.done()

# 16. Same-name log after archive (day run, then more logging) starts at 0.
t = Tree()
today = time.strftime("%Y-%m-%d")
t.raw(today, 3)
t.run()
t.raw(today, 3, start=50)
t.stub_log.unlink()
code, out = t.run()
case("same-name log after archive", code == 0 and "changed before" not in out
     and [s for c in t.calls() for s in c["sections"]] == ["S50", "S51", "S52"], out)
t.done()

# 17. Two raw logs halved across files.
t = Tree()
t.raw("1999-12-01", 10)
t.raw("1999-12-02", 10, start=10)
code, out = t.run(STUB_FAIL_OVER=6000)
ok_secs = {s for c in t.calls() if c["bytes"] <= 6000 for s in c["sections"]}
case("halving across files", code == 0 and ok_secs == {f"S{i}" for i in range(20)}
     and not list((t.mem / "raw").glob("*.md")), out)
t.done()

# 18. Sunday: the tidy after the chunked run still ends with "Maintenance complete."
#     and health's last block (from the last "Processing N ") has it.
t = Tree()
t.raw("1999-12-01", 30)
code, out = t.run(BRAIN_TIDY_TONIGHT=1)
lines = out.splitlines()
last = max(i for i, l in enumerate(lines) if re.match(r"^Processing [0-9]+ ", l))
case("tidy after chunked run", code == 0 and "weekly tidy" in out
     and any("Maintenance complete" in l for l in lines[last:]), out)
t.done()

# 19. health.sh on a copy shows deferrals and a half-done log as info, never ✗ for them.
t = Tree(round_bytes=5000)
t.raw("1999-12-01", 30, poison=2)
t.run(BRAIN_MAINTAIN_WINDOW=1, STUB_FAIL_OVER=0)
e = dict(os.environ, HOME=str(t.home), BRAIN_DIR=str(t.mem))
h = subprocess.run(["bash", str(t.root / "brain" / "engine" / "health.sh")], cwd=t.mem, env=e,
                   capture_output=True, text=True).stdout
case("health shows deferral info", "deferred section(s)" in h and not any("✗" in l and "deferred" in l for l in h.splitlines()), h)
t.done()

# 20. The model skips a file once -> same round retried, compiled, exit 0.
t = Tree()
t.raw("1999-12-01", 3)
(t.mem / "notes" / "s.md").write_text("SKIPREAD note\n")
code, out = t.run(STUB_SKIP="once")
case("not read once -> retried", code == 0 and "retrying the same round once" in out
     and not (t.mem / "notes" / "s.md").exists(), out)
t.done()

# 21. The model always skips one note -> retried, then deferred; the others archived.
t = Tree()
t.raw("1999-12-01", 3)
(t.mem / "notes" / "a.md").write_text("fine note\n")
(t.mem / "notes" / "s.md").write_text("SKIPREAD note\n")
code, out = t.run(STUB_SKIP="always")
case("not read always -> deferred", code == 0 and "s.md" in t.cursor()["deferred_notes"]
     and not (t.mem / "notes" / "a.md").exists() and out.strip().endswith("Maintenance complete."), out)
t.done()

print("bad", bad)
sys.exit(1 if bad else 0)
