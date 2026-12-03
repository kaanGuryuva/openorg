#!/usr/bin/env python3
"""PreToolUse hook: sessions never write a project's wiki.

Only nightly maintenance writes org/memory/wiki/, org/memory/INDEX.md and
org/memory/QUESTIONS.md, and it does so from Python, not through a session's
tools. A session that wants to correct the wiki writes a [WIKI] line instead.

Role text alone did not prevent direct edits, so this hook blocks them.
Exit 2 blocks the call and shows the reason to the model.
"""
import json
import os
import re
import shlex
import sys

ORG_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
# Checked on the resolved absolute path, so only org/memory/ under the
# organisation root (or work/<project>/) counts; a code repo's own memory/
# folder is untouched.
PROTECTED = re.compile(
    r"^" + re.escape(ORG_ROOT) + r"(?:/work/[^/]+)?/org/memory/(wiki(?:/|$)|INDEX\.md$|QUESTIONS\.md$)"
)
# Shell commands that change the files named in their arguments.
WRITERS = {"tee", "mv", "cp", "rm", "touch", "truncate", "ln"}
INPLACE = {"sed", "perl"}  # only with -i
GIT_WRITES = {"checkout", "restore", "apply", "mv", "rm"}
SEPARATORS = {";", "&&", "||", "|", "&", "\n"}
# The engine's own entry point writes the wiki by design: a segment that runs
# it is allowed; the rest of the command is still checked.
ENGINE = re.compile(r"(^|/)(scripts/maintain\.sh|brain/engine/maintain\.(sh|py)|engine/maintain\.(sh|py))$")

REASON = (
    "Blocked: org/memory/wiki/, INDEX.md and QUESTIONS.md are written only by "
    "nightly maintenance. Write the correction as a [WIKI] line in your reply "
    "instead; maintenance applies it tonight. (~/projects/org/roles/assistant.md)"
)


def protected(path, cwd):
    if not path:
        return False
    full = os.path.realpath(os.path.join(cwd or "/", os.path.expanduser(path)))
    return bool(PROTECTED.search(full))


def shell_writes(command, cwd):
    """True when a shell command writes a protected file: a redirect into it,
    or a writing command (tee, mv, cp, rm, sed -i, git checkout ...) naming
    it. Paths are resolved against the working directory, following `cd` and
    `git -C` inside the command. A tripwire for mistakes, not a sandbox."""
    # A newline ends a command like ";" (shlex would read it as a space).
    # Inside quotes the ";" stays quoted text, so multi-line briefs hold.
    command = command.replace("\n", " ;\n")
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|<>")
        lexer.whitespace_split = True
        tokens = list(lexer)
    except ValueError:
        cwd_real = os.path.realpath(cwd or "/")
        inside = bool(re.match(
            r"^" + re.escape(ORG_ROOT) + r"(?:/work/[^/]+)?/org/memory(?:/|$)",
            cwd_real,
        ))
        return bool(re.search(r"(?:^|[\s'\"/=])org/memory/(wiki/|INDEX\.md\b|QUESTIONS\.md\b)", command)
                    or (inside and re.search(r"(^|[\s'\"/=])(wiki/|INDEX\.md\b|QUESTIONS\.md\b)", command)))
    segment = []
    for i, tok in enumerate(tokens + [";"]):
        if tok in SEPARATORS:
            # Leading VAR=value assignments are not the command.
            while segment and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", segment[0]):
                segment = segment[1:]
            if segment:
                words = [w for w in segment if not w.startswith("-")]
                name = words[0].rsplit("/", 1)[-1] if words else ""
                # The engine runs itself, or through bash/sh/python3 as the
                # first argument; never counted as a cp/mv source.
                runs_engine = bool(words) and bool(
                    ENGINE.search(words[0])
                    or (name in ("bash", "sh", "zsh", "python3", "python") and len(words) > 1
                        and ENGINE.search(words[1])))
                if name == "cd" and len(words) > 1:
                    cwd = os.path.normpath(os.path.join(cwd or "/", os.path.expanduser(words[1])))
                elif not runs_engine:
                    base = cwd
                    args = [w for w in segment[1:] if w and not w.startswith("-")]
                    if name == "git" and "-C" in segment:
                        j = segment.index("-C")
                        if j + 1 < len(segment):
                            base = os.path.normpath(os.path.join(cwd or "/", os.path.expanduser(segment[j + 1])))
                            args = [w for w in args if w != segment[j + 1]]
                    git_sub = [w for w in words[1:] if w in GIT_WRITES]
                    if name == "git":
                        args = [w for w in args if w not in GIT_WRITES]
                    if name in INPLACE and args:
                        args = args[1:]   # sed/perl: the first argument is the script
                    targets = [w for w in args if protected(w, base)]
                    if targets and (
                        name in WRITERS
                        or (name in INPLACE and any(w.startswith("-") and "i" in w for w in segment))
                        or (name == "git" and git_sub)
                    ):
                        return True
            segment = []
            continue
        if tok in (">", ">>", ">|", "&>", "&>>"):
            nxt = tokens[i + 1] if i + 1 < len(tokens) else ""
            if protected(nxt, cwd):
                return True
        segment.append(tok)
    return False


def main():
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return 0
    tool = event.get("tool_name", "")
    args = event.get("tool_input") or {}
    cwd = event.get("cwd") or os.getcwd()
    if tool in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        path = args.get("file_path") or args.get("notebook_path") or ""
        if protected(path, cwd):
            print(REASON, file=sys.stderr)
            return 2
    elif tool == "Bash":
        if shell_writes(args.get("command", ""), cwd):
            print(REASON, file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
