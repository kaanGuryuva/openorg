#!/usr/bin/env python3
"""Report notes that still use retired names (read-only).

Patterns come from "retired" in org/settings.json: a list of
{"pattern": <regex, case-insensitive>, "why": <one line>}. Scanned:
Claude's local memory notes (~/.claude/projects/*/memory/*.md) and agent
files at <project>/.claude/agents/*.md and <project>/*/.claude/agents/*.md
for every project where.py knows. Prints one line per file with a hit;
problems go to stderr. Never edits anything; always exits 0.
"""
import glob
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import where  # noqa: E402


def patterns():
    out = []
    retired = (where.settings() or {}).get("retired") or []
    if not isinstance(retired, list):
        print("stale_notes: retired in org/settings.json must be a list", file=sys.stderr)
        return out
    for e in retired:
        pat = e.get("pattern") if isinstance(e, dict) else None
        if not isinstance(pat, str) or not pat:
            print(f"stale_notes: bad entry in retired (needs a non-empty pattern): {e!r}", file=sys.stderr)
            continue
        try:
            out.append((re.compile(pat, re.I), e.get("why") or pat))
        except re.error as err:
            print(f"stale_notes: bad entry in retired: {pat!r}: {err}", file=sys.stderr)
    return out


def candidates():
    home = os.path.expanduser("~")
    files = glob.glob(os.path.join(home, ".claude", "projects", "*", "memory", "*.md"))
    for root in where.projects():
        files += glob.glob(os.path.join(root, ".claude", "agents", "*.md"))
        files += glob.glob(os.path.join(root, "*", ".claude", "agents", "*.md"))
    seen, out = set(), []
    for f in sorted(files):
        r = os.path.realpath(f)
        if r not in seen:
            seen.add(r)
            out.append(f)
    return out


def short(path):
    home = os.path.expanduser("~")
    for base, label in ((where.ORG_ROOT + os.sep, ""), (home + os.sep, "~/")):
        if path.startswith(base):
            return label + path[len(base):]
    return path


def main():
    pats = patterns()
    if not pats:
        return 0
    for f in candidates():
        try:
            text = open(f, encoding="utf-8", errors="replace").read()
        except OSError as err:
            print(f"stale_notes: {short(f)}: {err.strerror}", file=sys.stderr)
            continue
        for rx, why in pats:
            if rx.search(text):
                print(f"{short(f)} — {why}")
                break
    return 0


if __name__ == "__main__":
    sys.exit(main())
