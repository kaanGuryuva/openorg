#!/usr/bin/env python3
"""Pre-publish leak check for a tree about to go public (command: /release-check).

Read-only on the tree. Every finding is red unless an exceptions file excuses
it with a reason. Personal patterns (owner names, worker names, project names)
come from the config, never from this file.

  release_check.py <tree> [--config JSON ...] [--exceptions JSON] [--history] [--report PATH]

Exit: 0 clean, 1 findings, 2 usage or tool error (e.g. gitleaks missing).
"""
import argparse
import fnmatch
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_CONFIG = HERE / "release_check.default.json"

ALL = ("secret", "owner", "memory-trace", "infra", "email", "host", "hidden-file",
       "image-metadata", "comment-language", "pattern")
KEY_PREFIX = re.compile(r"\b(AIza[0-9A-Za-z_-]{20,}|sk-[A-Za-z0-9_-]{20,}|ghp_[A-Za-z0-9]{20,}"
                        r"|github_pat_[A-Za-z0-9_]{20,}|xox[bpas]-[A-Za-z0-9-]{10,}|AKIA[0-9A-Z]{16})"
                        r"|-----BEGIN [A-Z ]*PRIVATE KEY-----")
TRACE = re.compile(r"\borg/memory\b|\bmemory/(?:backlog|wiki|raw)\b|\bbrain/notes\b"
                   r"|\bwiki/(?:now|INDEX)\.md\b|\braw/20\d\d-\d\d-\d\d\b|\b(?:Decision|Karar)\s+#?\d+\b|\[WIKI\]|\[TASTE\]")
OCT = r"(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)"
PRIVATE_IP = re.compile(r"(?<![\w.])(?:10\." + OCT + r"|172\.(?:1[6-9]|2\d|3[01])|192\.168"
                        r"|100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7]))\." + OCT + r"\." + OCT + r"(?!\w|\.\d)")
RESERVED_TLD = (".test", ".example", ".invalid", ".localhost", ".local")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
URL_HOST = re.compile(r"\b[a-z][a-z0-9+.-]*://(?:[^/@\s]*@)?([A-Za-z0-9.-]+\.[A-Za-z]{2,})", re.I)
TR_LETTERS = re.compile("[\u00e7\u011f\u0131\u015f\u00f6\u00fc\u00c7\u011e\u0130\u015e\u00d6\u00dc]")
DATED = re.compile(r"\b20\d\d-[01]\d-[0-3]\d\b")
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".heic", ".tif", ".tiff", ".webp"}
IMAGE_MARKS = ((b"Exif\x00", "EXIF"), (b"eXIf", "EXIF"), (b"<x:xmpmeta", "XMP"), (b"http://ns.adobe.com/xap/", "XMP"),
               (b"iTXtXML:com.adobe.xmp", "XMP"))
TIFF_HEAD = (b"II*\x00", b"MM\x00*")
SVG_META = re.compile(r"<metadata|inkscape:|sodipodi:|<rdf:", re.I)
AGENT_FILES = {"CLAUDE.md", "AGENTS.md", "GEMINI.md"}


def load_json(path):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError) as e:
        print(f"release-check: cannot read {path}: {e}", file=sys.stderr)
        sys.exit(2)


def merge(base, extra):
    """Lists append, dicts merge, scalars override."""
    out = dict(base)
    for k, v in extra.items():
        if k.startswith("_"):
            continue
        if isinstance(v, list) and isinstance(out.get(k), list):
            out[k] = out[k] + v
        elif isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = {**out[k], **v}
        else:
            out[k] = v
    return out


def matches(rel, globs):
    return any(fnmatch.fnmatch(rel, g) or fnmatch.fnmatch(Path(rel).name, g) for g in globs)


SEEN_SECRETS = set()  # values gitleaks found; masked wherever they appear in the report


def mask(text):
    for v in SEEN_SECRETS:
        if v in text:
            text = text.replace(v, v[:4] + "\u2026")
    return KEY_PREFIX.sub(lambda m: m.group(0)[:4] + "\u2026", text)


def _key(rel):
    return unicodedata.normalize("NFC", rel).casefold()


IGNORED = {}  # tree -> keys of git-ignored untracked files (computed once per run)


def git_ignored(tree):
    """In a git work tree: keys of untracked files git ignores, which a push never
    carries. Empty outside git. Only these are skipped: a path that fails to match
    (case, Unicode form) is scanned, never dropped."""
    if tree in IGNORED:
        return IGNORED[tree]
    keys = set()
    if (tree / ".git").exists():
        try:
            r = subprocess.run(["git", "-C", str(tree), "ls-files", "-z", "--others", "--ignored", "--exclude-standard"],
                               capture_output=True, text=True)
        except OSError as e:
            raise ToolError(f"git not runnable: {e}") from None
        if r.returncode != 0:
            raise ToolError(f"git ls-files failed: {r.stderr.strip()[-300:]}")
        keys = {_key(f) for f in r.stdout.split("\0") if f}
    IGNORED[tree] = keys
    return keys


def files_of(tree):
    skip = git_ignored(tree)
    for p in sorted(tree.rglob("*")):
        rel = p.relative_to(tree)
        if p.is_file() and not p.is_symlink() and ".git" not in rel.parts and _key(str(rel)) not in skip:
            yield p, str(rel)


def exif_gps(path):
    """GPS detail from exiftool when installed; the byte search above always runs."""
    if not shutil.which("exiftool"):
        return ""
    r = subprocess.run(["exiftool", "-s", "-s", "-s", "-GPSPosition", str(path)], capture_output=True, text=True)
    return "; GPS position present" if r.stdout.strip() else ""


class ToolError(Exception):
    pass


def gitleaks(tree, history):
    if not shutil.which("gitleaks"):
        return None
    found = []
    skip = git_ignored(tree)
    runs = [["--no-git"]]
    if history and (tree / ".git").exists():
        runs.append([])
    for extra in runs:
        with tempfile.TemporaryDirectory() as td:
            rep = Path(td) / "r.json"
            r = subprocess.run(["gitleaks", "detect", "--source", str(tree), "--no-banner",
                                "--exit-code", "3", "--report-format", "json", "--report-path", str(rep), *extra],
                               capture_output=True, text=True)
            if r.returncode not in (0, 3):
                raise ToolError(f"gitleaks failed ({r.returncode}): {(r.stderr or r.stdout).strip()[-300:]}")
            try:
                rows = json.loads(rep.read_text() or "[]")
            except (OSError, ValueError) as e:
                raise ToolError(f"gitleaks report unreadable: {e}") from None
        where = "history" if not extra else "tree"
        SEEN_SECRETS.update(r["Secret"] for r in rows if len(r.get("Secret") or "") >= 8)
        for r in rows:
            f = r.get("File", "?")
            f = str(Path(f).relative_to(tree)) if Path(f).is_absolute() and Path(f).is_relative_to(tree) else f
            if extra and _key(f) in skip:
                continue  # ignored file in the work tree: a push never carries it
            found.append(("secret", f, r.get("StartLine", 0),
                          f"gitleaks {r.get('RuleID', '?')} ({where}{', ' + r['Commit'][:8] if r.get('Commit') else ''})"))
    return found


def scan(tree, conf, categories=ALL):
    """Return (findings, notes). A finding is (category, file, line, text)."""
    cats = set(categories)
    out = []
    skip = conf.get("skip_files", [])
    owner = [re.compile(p, re.I) for p in conf.get("owner_patterns", [])]
    extra_trace = [(re.compile(t["regex"], 0 if t.get("case") else re.I), t.get("only_files"))
                   for t in conf.get("trace_patterns", [])]
    pats = []
    for label, spec in conf.get("patterns", {}).items():
        spec = {"regex": spec} if isinstance(spec, str) else spec
        pats.append((label, re.compile(spec["regex"], 0 if spec.get("case") else re.I), spec.get("only_files")))
    own = [d.lower() for d in conf.get("own_domains", [])]
    internal = [h.lower() for h in conf.get("internal_hosts", [])]
    ok_hosts = {h.lower() for h in conf.get("allowed_hosts", [])}
    ok_mail = {e.lower() for e in conf.get("allowed_emails", [])}
    ok_mail_dom = {d.lower() for d in conf.get("allowed_email_domains", [])}
    code_ext = set(conf.get("code_extensions", []))
    tr_ok = conf.get("turkish_ok_files", [])
    ok_hidden = conf.get("allowed_hidden", [])
    lang = {}
    hosts = {}

    def host_ok(h):
        return (h in ok_hosts or h.endswith(RESERVED_TLD)
                or any(h.endswith(a) for a in ok_hosts if a.startswith(".")))

    for path, rel in files_of(tree):
        name = path.name
        if "hidden-file" in cats:
            hidden = [part for part in Path(rel).parts if part.startswith(".")]
            agent = name in AGENT_FILES or any(part in (".claude", ".gemini", ".cursor") for part in hidden)
            if (hidden or agent) and (agent or not any(fnmatch.fnmatch(rel, g) for g in ok_hidden)):
                out.append(("hidden-file", rel, 0, "hidden or agent file"))
        data = path.read_bytes()
        if path.suffix.lower() in IMAGE_EXT:
            if "image-metadata" in cats:
                marks = sorted({label for m, label in IMAGE_MARKS if m in data})
                if data[:4] in TIFF_HEAD:
                    marks = sorted(set(marks) | {"TIFF tags"})
                if marks:
                    out.append(("image-metadata", rel, 0, "contains " + ", ".join(marks) + exif_gps(path)))
            continue
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            continue
        if path.suffix.lower() == ".svg" and "image-metadata" in cats and SVG_META.search(text):
            out.append(("image-metadata", rel, 0, "SVG editor metadata"))
        if path.suffix == ".map" and "hidden-file" in cats and re.search(r"/Us" r"ers/|/home/[a-z]", text):
            out.append(("hidden-file", rel, 0, "source map with absolute paths"))
        skipped = matches(rel, skip)
        for n, line in enumerate(text.splitlines(), 1):
            short = mask(line.strip())[:160]  # mask before cutting, on every category
            if "secret" in cats and KEY_PREFIX.search(line):
                out.append(("secret", rel, n, short))
            if skipped:
                continue
            if "owner" in cats:
                for rx in owner:  # quoted owner words contain the name, so this covers them
                    if rx.search(line):
                        out.append(("owner", rel, n, short))
                        break
            if "memory-trace" in cats:
                hit = TRACE.search(line) or next((rx.search(line) for rx, only in extra_trace
                                                  if (only is None or matches(rel, only)) and rx.search(line)), None)
                if hit:
                    out.append(("memory-trace", rel, n, short))
            if "pattern" in cats:
                for label, rx, only in pats:
                    if (only is None or matches(rel, only)) and rx.search(line):
                        out.append((f"pattern: {label}", rel, n, short))
            if "infra" in cats:
                low = line.lower()
                if PRIVATE_IP.search(line) or any(h in low for h in internal):
                    out.append(("infra", rel, n, short))
                else:
                    for m in re.finditer(r"([a-z0-9-]+(?:\.[a-z0-9-]+)*)\.(" + "|".join(map(re.escape, own)) + r")\b", low) if own else ():
                        full = f"{m.group(1)}.{m.group(2)}"
                        if not host_ok(full):
                            out.append(("infra", rel, n, f"subdomain {full}"))
                            break
            if "email" in cats:
                for m in EMAIL.finditer(line):
                    e = m.group(0).lower()
                    dom = e.split("@")[1]
                    if e not in ok_mail and not dom.endswith(RESERVED_TLD) and not any(
                            dom == d or dom.endswith("." + d) for d in ok_mail_dom):
                        out.append(("email", rel, n, e))
            if "host" in cats:
                for m in URL_HOST.finditer(line):
                    h = m.group(1).lower().rstrip(".")
                    if not host_ok(h):
                        hosts.setdefault((h, rel), n)
            if "comment-language" in cats and path.suffix in code_ext and not matches(rel, tr_ok):
                if TR_LETTERS.search(line) or DATED.search(line):
                    lang[rel] = lang.get(rel, 0) + 1
    for (h, rel), n in sorted(hosts.items()):
        out.append(("host", rel, n, h))
    for rel, c in sorted(lang.items()):
        out.append(("comment-language", rel, 0, f"{c} line(s) with Turkish letters or dates"))
    return out


def apply_exceptions(findings, exceptions):
    """Split findings into (open, excused); also return exceptions that are bad or stale."""
    used = [False] * len(exceptions)
    bad = [e for e in exceptions if not str(e.get("reason", "")).strip()]
    open_, excused = [], []
    for f in findings:
        cat, rel, _, text = f
        hit = None
        for i, e in enumerate(exceptions):
            if (e.get("category") in (cat, cat.split(":")[0], "*") and fnmatch.fnmatch(rel, e.get("file", "*"))
                    and e.get("match", "") in text and str(e.get("reason", "")).strip()):
                hit = i
                break
        if hit is None:
            open_.append(f)
        else:
            used[hit] = True
            excused.append(f)
    stale = [e for i, e in enumerate(exceptions) if not used[i] and e not in bad]
    return open_, excused, bad, stale


def report(tree, open_, excused, bad, stale):
    lines = [f"# Release check: {tree}", "", f"- Date: {date.today()}",
             f"- Open findings: {len(open_)}", f"- Excused: {len(excused)}", ""]
    by = {}
    for cat, rel, n, text in open_:
        by.setdefault(cat, []).append(f"- `{rel}{':' + str(n) if n else ''}` {text}")
    for cat in sorted(by):
        lines += [f"## {cat} ({len(by[cat])})", "", *by[cat], ""]
    if bad:
        lines += ["## Exceptions without a reason (red)", "", *[f"- `{json.dumps(e)}`" for e in bad], ""]
    if stale:
        lines += ["## Stale exceptions (match nothing; warning)", "", *[f"- `{json.dumps(e)}`" for e in stale], ""]
    lines.append("RESULT: " + ("CLEAN" if not open_ and not bad else "RED"))
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Pre-publish leak check (read-only).")
    ap.add_argument("tree")
    ap.add_argument("--config", action="append", default=[], help="merged over the defaults, in order")
    ap.add_argument("--exceptions")
    ap.add_argument("--history", action="store_true", help="also scan git history with gitleaks")
    ap.add_argument("--report")
    a = ap.parse_args(argv)
    tree = Path(a.tree).expanduser().resolve()
    if not tree.is_dir():
        print(f"release-check: not a folder: {tree}", file=sys.stderr)
        return 2
    conf = load_json(DEFAULT_CONFIG)
    for c in a.config:
        conf = merge(conf, load_json(c))
    exc_path = a.exceptions or conf.get("exceptions")
    for p, what in ((a.report, "report"), (exc_path, "exceptions file")):
        if p and Path(p).expanduser().resolve().is_relative_to(tree):
            print(f"release-check: the {what} must not be inside the tree (it would ship): {p}", file=sys.stderr)
            return 2
    if exc_path and not Path(exc_path).expanduser().is_file():
        print(f"release-check: exceptions file not found: {exc_path}", file=sys.stderr)
        return 2
    try:
        leaks = gitleaks(tree, a.history)
    except ToolError as e:
        print(f"release-check: {e}", file=sys.stderr)
        return 2
    if leaks is None:
        print("release-check: gitleaks is not installed; install it (brew install gitleaks) and run again.", file=sys.stderr)
        return 2
    exceptions = load_json(Path(exc_path).expanduser()) if exc_path else []
    findings = leaks + scan(tree, conf)
    open_, excused, bad, stale = apply_exceptions(findings, exceptions)
    text = report(tree, open_, excused, bad, stale)
    print(text, end="")
    if a.report:
        rp = Path(a.report).expanduser()
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(text)
    return 1 if open_ or bad else 0


if __name__ == "__main__":
    sys.exit(main())
