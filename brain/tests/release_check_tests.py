#!/usr/bin/env python3
"""Tests for brain/engine/release_check.py. Temp trees only; nothing real is scanned."""
import json
import random
import shutil
import string
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "engine" / "release_check.py"
bad = 0


def check(name, ok, detail=""):
    global bad
    print(("ok   " if ok else "FAIL ") + name)
    if not ok:
        bad += 1
        print("     " + detail[-1500:].replace("\n", "\n     "))


def write(root, rel, text, mode="w"):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    if mode == "wb":
        p.write_bytes(text)
    else:
        p.write_text(text)


def run(tree, *args):
    r = subprocess.run([sys.executable, str(SCRIPT), str(tree), *args], capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


HOME_DIR = "/Us" + "ers/"  # built at run time so this file passes the export check
AT = "@"


def main():
    tmp = Path(tempfile.mkdtemp())
    try:
        conf = tmp / "conf.json"
        conf.write_text(json.dumps({
            "owner_patterns": ["\\balex\\b", "alexexample"],
            "trace_patterns": [{"regex": "\\bpluto\\b", "only_files": ["*.md"]}],
            "patterns": {"home path": HOME_DIR},
            "own_domains": ["acme.app"],
            "internal_hosts": ["box-one"],
            "allowed_hosts": ["acme.app"],
        }))
        args = ("--config", str(conf))

        clean = tmp / "clean"
        write(clean, "README.md", "A tool. See https://github.com/x/y and https://acme.app.\n")
        write(clean, "src/a.py", "# Adds two numbers.\nprint(1 + 1)\n")
        write(clean, ".gitignore", "*.pyc\n")
        code, log = run(clean, *args)
        check("clean tree is CLEAN, exit 0", code == 0 and "RESULT: CLEAN" in log, log)

        # Each kind the five scans of one real release found, planted once.
        t = tmp / "tree"
        shutil.copytree(clean, t)
        plant = {
            "owner in a negative test": ("tests/t.php", "expect($out)->not->toContain('alexexample');\n", "owner"),
            "owner in a workflow": (".github/workflows/r.yml", "      username: alexexample\n", "owner"),
            "decision number": ("src/b.py", "# see Decision 39 for why\n", "memory-trace"),
            "memory path": ("src/c.py", "# from memory/backlog.md\n", "memory-trace"),
            "quoted owner words": ("src/d.py", "# Alex: \"keep this simple\"\n", "owner"),
            "agent name in docs": ("docs/x.md", "Reviewed by pluto.\n", "memory-trace"),
            "internal subdomain": ("scripts/s.sh", "curl https://grafana.acme.app/x\n", "infra"),
            "private IP": ("deploy/h.sh", "ssh pi@10.20.30.40\n", "infra"),
            "internal host": ("deploy/i.sh", "git push box-one main\n", "infra"),
            "dated Turkish comment": ("src/e.js", "// " + "-".join(("2026", "01", "02")) + ": \u00e7\u00f6z\u00fcld\u00fc\n", "comment-language"),
            "unknown host": ("src/f.py", "URL = 'https://tracker.example-corp.io/a'\n", "host"),
            "personal e-mail": ("SECURITY.md", f"Write to alex.e{AT}corp.io\n", "email"),
            "home path": ("src/g.py", f"P = '{HOME_DIR}someone/x'\n", "pattern: home path"),
            "agent file": ("CLAUDE.md", "rules\n", "hidden-file"),
        }
        for _, (rel, text, _) in plant.items():
            p = t / rel
            write(t, rel, (p.read_text() if p.exists() else "") + text)
        write(t, "img/p.jpg", b"\xff\xd8\xff\xe1\x00\x10Exif\x00\x00GPS\x00\xff\xd9", mode="wb")
        key = "ghp_" + "".join(random.choice(string.ascii_letters + string.digits) for _ in range(36))
        write(t, "src/k.py", f'TOKEN = "{key}"\n')
        code, log = run(t, *args)
        check("planted tree is RED, exit 1", code == 1 and "RESULT: RED" in log, log)
        for name, (rel, _, cat) in plant.items():
            section = log.split(f"## {cat} (")[1].split("\n## ")[0] if f"## {cat} (" in log else ""
            check(f"catches: {name}", rel in section, log)
        check("catches: image metadata", "`img/p.jpg` contains EXIF" in log, log)
        check("catches: key prefix, masked", "src/k.py" in log and key not in log, log)
        check("gitleaks paths relative to the tree", str(t) not in log.split("## secret")[-1], log)
        write(t, "composer.lock", '"name": "nesbot/carbon", "alexexample"\n')
        code, log = run(t, *args)
        check("lockfile skipped for names", "composer.lock" not in log, log)
        write(t, "src/h.php", "use Carbon\\Carbon; // pluto\n")
        code, log = run(t, *args)
        check("worker name outside docs not flagged", "src/h.php" not in log, log)

        # Masking holds on every category and past the 160-character cut.
        m = tmp / "mask"
        shutil.copytree(clean, m)
        write(m, "src/m.py", f"# alex uses {key}\n" + "x" * 150 + f" {key}\n")
        stripe = "sk_" + "live_" + "".join(random.choice(string.ascii_letters + string.digits) for _ in range(24))
        write(m, "src/n.py", f'STRIPE = "{stripe}"  # alex\n')
        code, log = run(m, *args)
        check("secret masked on an owner line and near the cut", key not in log and key[:20] not in log, log)
        check("gitleaks-only secret found and masked", "gitleaks" in log and stripe not in log and "src/n.py" in log, log)

        # --history: a secret removed from the tree but left in git history.
        h = tmp / "hist"
        shutil.copytree(clean, h)
        g = ["git", "-C", str(h), "-c", "user.name=t", "-c", "user.email=t" + AT + "example.com"]
        subprocess.run(["git", "init", "-q", str(h)], check=True)
        write(h, "s.py", f'STRIPE = "{stripe}"\n')
        subprocess.run(g + ["add", "-A"], check=True)
        subprocess.run(g + ["commit", "-qm", "a"], check=True)
        (h / "s.py").unlink()
        subprocess.run(g + ["commit", "-qam", "b"], check=True)
        code, log = run(h, *args)
        check("history not scanned without --history", "history" not in log.split("## secret")[-1] if "## secret" in log else True, log)
        code, log = run(h, *args, "--history")
        check("--history finds a removed secret", code == 1 and "history" in log and stripe not in log, log)

        # Git work tree: ignored files are skipped; tracked, untracked-not-ignored,
        # force-added and case-renamed files are still scanned.
        gi = tmp / "gitignored"
        shutil.copytree(clean, gi)
        subprocess.run(["git", "init", "-q", str(gi)], check=True)
        gg = ["git", "-C", str(gi), "-c", "user.name=t", "-c", "user.email=t" + AT + "example.com"]
        write(gi, ".gitignore", "vendor/\nforced.py\n")
        write(gi, "vendor/v.py", f'STRIPE = "{stripe}"\n')
        code, log = run(gi, *args)
        check("ignored vendor/ not reported in a git tree", "vendor/v.py" not in log, log)
        write(gi, "loose.py", f'STRIPE = "{stripe}"\n')
        code, log = run(gi, *args)
        check("untracked, not ignored file scanned", "loose.py" in log, log)
        (gi / "loose.py").unlink()
        write(gi, "forced.py", f'STRIPE = "{stripe}"\n')
        subprocess.run(gg + ["add", "-f", "forced.py", ".gitignore"], check=True)
        subprocess.run(gg + ["commit", "-qm", "f"], check=True)
        code, log = run(gi, *args)
        check("force-added ignored file scanned", "forced.py" in log, log)
        write(gi, "Secret.py", f'STRIPE = "{stripe}"\n')
        subprocess.run(gg + ["add", "Secret.py"], check=True)
        (gi / "Secret.py").rename(gi / "tmpname.py")
        (gi / "tmpname.py").rename(gi / "secret.py")
        code, log = run(gi, *args)
        check("case-renamed tracked file scanned", "ecret.py" in log, log)
        shutil.rmtree(gi / ".git")
        code, log = run(gi, *args)
        check("outside git, vendor/ is scanned", "vendor/v.py" in log, log)

        # Other files: SVG metadata, source maps, .env vs .env.example, nested agent files, PNG eXIf.
        o = tmp / "other"
        shutil.copytree(clean, o)
        write(o, "a.svg", '<svg><metadata><rdf:RDF/></metadata></svg>\n')
        write(o, "b.js.map", '{"sources": ["' + HOME_DIR + 'x/src/b.js"]}\n')
        write(o, ".env", "A=1\n")
        write(o, ".env.example", "A=\n")
        write(o, ".github/CLAUDE.md", "x\n")
        write(o, "p.png", b"\x89PNG\r\n\x1a\n\x00\x00\x00\x10eXIf\x00", mode="wb")
        code, log = run(o, *args)
        for name, ok in (("SVG metadata", "a.svg" in log), ("source map with home path", "b.js.map" in log),
                         (".env flagged", "`.env`" in log), (".env.example allowed", ".env.example" not in log),
                         ("agent file under .github flagged", ".github/CLAUDE.md" in log), ("PNG eXIf", "p.png" in log)):
            check(name, ok, log)

        # Two configs merge; exceptions path may come from the config.
        c2 = tmp / "c2.json"
        exc0 = tmp / "exc0.json"
        exc0.write_text(json.dumps([{"category": "email", "file": "*", "match": "corp.io", "reason": "test"}]))
        c2.write_text(json.dumps({"owner_patterns": ["\\bbobby\\b"], "exceptions": str(exc0)}))
        q = tmp / "q"
        shutil.copytree(clean, q)
        write(q, "r.md", f"bobby and alex, mail x{AT}corp.io\n")
        code, log = run(q, *args, "--config", str(c2))
        check("second config adds patterns; first kept", log.count("`r.md:1`") == 1 and "Excused: 1" in log, log)
        code, log = run(q, *args, "--exceptions", str(tmp / "missing.json"))
        check("missing exceptions file exits 2", code == 2, log)
        code, log = run(q, *args, "--report", str(tmp / "new" / "dir" / "r.md"))
        check("report folder created", (tmp / "new/dir/r.md").exists(), log)

        # Same host in two files: both reported.
        write(q, "s.md", "https://intra.example-corp.io/a\n")
        write(q, "t.md", "https://intra.example-corp.io/b\n")
        code, log = run(q, *args)
        check("host reported per file", "`s.md:1` intra" in log and "`t.md:1` intra" in log, log)

        # Exceptions: with a reason excuse; without are red; unused are stale.
        exc = tmp / "exc.json"
        one = clean.parent / "one"
        shutil.copytree(clean, one)
        write(one, "deploy/h.sh", "ssh pi@10.20.30.40\n")
        exc.write_text(json.dumps([{"category": "infra", "file": "deploy/h.sh", "match": "10.20", "reason": "doc example"}]))
        code, log = run(one, *args, "--exceptions", str(exc))
        check("exception with reason excuses", code == 0 and "Excused: 1" in log, log)
        exc.write_text(json.dumps([{"category": "infra", "file": "deploy/h.sh", "match": "10.20", "reason": ""}]))
        code, log = run(one, *args, "--exceptions", str(exc))
        check("exception without reason is red", code == 1 and "without a reason" in log, log)
        exc.write_text(json.dumps([{"category": "infra", "file": "deploy/h.sh", "match": "10.20", "reason": "x"},
                                   {"category": "email", "file": "*", "match": "gone" + AT + "corp.io", "reason": "old"}]))
        code, log = run(one, *args, "--exceptions", str(exc))
        check("stale exception warns, not red", code == 0 and "Stale exceptions" in log and "gone" + AT + "corp.io" in log, log)

        # Report and exceptions never inside the tree; tree untouched.
        before = sorted(str(p) for p in one.rglob("*"))
        code, log = run(one, *args, "--report", str(one / "r.md"))
        check("report inside the tree refused", code == 2 and not (one / "r.md").exists(), log)
        code, log = run(one, *args, "--exceptions", str(one / "e.json"))
        check("exceptions inside the tree refused", code == 2, log)
        code, log = run(one, *args, "--exceptions", str(exc), "--report", str(tmp / "r.md"))
        check("report written outside", (tmp / "r.md").read_text().startswith("# Release check"), log)
        check("tree untouched", sorted(str(p) for p in one.rglob("*")) == before)

        # gitleaks missing: tool error, exit 2.
        r = subprocess.run([sys.executable, str(SCRIPT), str(clean), *args], capture_output=True, text=True,
                           env={"PATH": "/nonexistent", "HOME": str(tmp)})
        check("gitleaks missing exits 2", r.returncode == 2 and "gitleaks" in r.stderr, r.stdout + r.stderr)
        code, log = run(tmp / "nope")
        check("missing tree exits 2", code == 2, log)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{'all passed' if not bad else str(bad) + ' failed'}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
