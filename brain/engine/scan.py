#!/usr/bin/env python3
"""Scans a session transcript without a model: secret masking and scorecard.

Two jobs in a single pass:

1. **Masking.** Before a transcript is written to the daily log *and before it
   reaches the summariser*, strings matching API-key shapes are replaced with
   `«redacted: …»`. Order matters: masking after the model call would send the
   key to an API a second time by our own hand.

2. **Scorecard.** The same pass counts three things — secrets, replies over the
   length threshold, and risky git commands — and appends one line to
   `raw/scorecard.jsonl`.

**The scorecard counts, it never judges.** There is no "unauthorised push"
metric because a script cannot see whether the user gave permission; it only
records that a push ran in that session.

**Masking does not undo a leak.** The moment a key is pasted it went to the API
with the conversation and was written to the agent's transcript on disk. What
masking buys is that the *permanent* copy — `raw/` -> `wiki/` -> git — stays
clean. The main output is therefore not masking, but the warning: when a key
is seen, a visible line goes into the daily log so rotation is not forgotten.

Scope: known key formats and `.env`-style assignments. It will miss an
arbitrary password or a password inside a URL; it is a net, not a shield.
Email addresses are intentionally not masked — logs legitimately name people
and users, and masking them breaks readability.
"""

from __future__ import annotations

import json
import os
import re

# -------------------------------------------------------------------- secrets

# Order matters: narrower patterns (Anthropic) before broader ones (OpenAI `sk-`).
SECRET_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("private key block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("Anthropic key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}")),
    ("OpenAI key", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}")),
    ("Google key", re.compile(r"\bAIza[0-9A-Za-z_-]{30,}")),
    ("GitHub token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}")),
    ("AWS access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Slack token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}")),
    ("Telegram bot token", re.compile(r"\b\d{8,}:[A-Za-z0-9_-]{30,}")),
    ("Laravel APP_KEY", re.compile(r"\bbase64:[A-Za-z0-9+/]{40,}={0,2}")),
]

# `.env`-style assignment: if the variable name implies a secret, mask its
# value. Requiring at least 8 characters avoids flagging empty lines like
# `DB_PASSWORD=`. Capture group 4 (the value) is masked; group 1 (name) stays.
ENV_ASSIGNMENT = re.compile(
    r"(?i)\b([A-Z0-9_]*(?:API_?KEY|SECRET|TOKEN|PASSWORD|PASSWD|PRIVATE_KEY)[A-Z0-9_]*)"
    r"(\s*[=:]\s*)"
    r"(['\"]?)([^\s'\"#]{8,})\3"
)

# Common non-secret placeholders — reduces false-positive masking noise.
PLACEHOLDERS = re.compile(
    r"(?i)^(your[_-]?\w*|xxx+|yyy+|zzz+|placeholder|example|changeme|redacted|"
    r"null|none|true|false|\*+|\.+|<[^>]+>|\$\{?\w+\}?|«(?:redacted|gizlendi).*)$"
)


def mask(text: str) -> tuple[str, dict[str, int]]:
    """Replace secrets with `«redacted: kind»`.

    Returns (masked_text, {kind: count}). No secret characters leak — the kind
    alone is enough to tell which key needs rotating.
    """
    if not text:
        return text, {}

    findings: dict[str, int] = {}

    def count(kind: str) -> None:
        findings[kind] = findings.get(kind, 0) + 1

    for kind, pattern in SECRET_PATTERNS:
        def replace(m: re.Match, _kind: str = kind) -> str:
            count(_kind)
            return f"«redacted: {_kind}»"
        text = pattern.sub(replace, text)

    def replace_env(m: re.Match) -> str:
        value = m.group(4)
        if PLACEHOLDERS.match(value):
            return m.group(0)
        count(f"env:{m.group(1).upper()}")
        return f"{m.group(1)}{m.group(2)}«redacted»"

    text = ENV_ASSIGNMENT.sub(replace_env, text)
    return text, findings


# --------------------------------------------------------- transcript reading

_FALLBACK_DETAIL_PHRASES = (
    "full output", "in detail", "show me the numbers", "verbose",
    "give me everything", "full report",
)


def _detail_phrases() -> tuple[str, ...]:
    """Union of detail-request phrases across all languages in messages.json."""
    path = os.path.join(os.path.dirname(os.path.realpath(__file__)), "messages.json")
    try:
        with open(path, encoding="utf-8") as handle:
            entry = json.load(handle).get("detail_request")
        if isinstance(entry, dict):
            phrases = [
                p.lower()
                for items in entry.values()
                if isinstance(items, list)
                for p in items
                if isinstance(p, str) and p
            ]
            if phrases:
                return tuple(phrases)
    except (OSError, ValueError):
        pass
    return _FALLBACK_DETAIL_PHRASES


# Prompts that are not user questions: slash-command wrappers and headless
# maintenance runs. Both point to a command definition file; the user never
# sees the headless run's output anyway.
NOT_A_PROMPT = (
    "<command-name>", "<local-command-stdout>",
    ".claude/commands/",
    "That file is the canonical definition of this command",
)


def _lines(source):
    """Accept a transcript file path or an existing iterable of lines."""
    if hasattr(source, "open"):                        # pathlib.Path
        with source.open(encoding="utf-8", errors="replace") as f:
            yield from f
    elif isinstance(source, str):                      # plain path
        with open(source, encoding="utf-8", errors="replace") as f:
            yield from f
    else:
        yield from source


def turns(source):
    """Yield {at, prompt, chars, first} from transcript lines.

    Measures the total character count of **user-visible prose** in a turn: all
    `text` blocks from one prompt until the next prompt. Tool calls and their
    outputs are excluded — the user does not read them.
    """
    cur = None
    for line in _lines(source):
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if d.get("isSidechain"):        # sub-agent turn, not user-facing
            continue
        kind, msg = d.get("type"), d.get("message") or {}

        if kind == "user":
            content = msg.get("content")
            if isinstance(content, list):
                if any(isinstance(b, dict) and b.get("type") == "tool_result"
                       for b in content):
                    continue            # tool result, not a prompt
                content = " ".join(b.get("text", "") for b in content
                                   if isinstance(b, dict))
            if not isinstance(content, str):
                continue
            if any(m in content for m in NOT_A_PROMPT):
                continue
            if cur:
                yield cur
            cur = {"at": d.get("timestamp"), "prompt": content.strip(),
                   "chars": 0, "first": ""}

        elif kind == "assistant" and cur is not None:
            for b in msg.get("content", []):
                if isinstance(b, dict) and b.get("type") == "text":
                    text = b.get("text", "")
                    cur["chars"] += len(text)
                    if not cur["first"] and text.strip():
                        cur["first"] = text.strip().split("\n")[0]
    if cur:
        yield cur


def detail_requested(prompt: str) -> bool:
    """True when the user explicitly asked for a long/detailed reply."""
    low = (prompt or "").lower()
    return any(phrase in low for phrase in _detail_phrases())


# -------------------------------------------------------------- command trace

PUSH = re.compile(r"\bgit\s+(?:-\S+\s+)*push\b")
DESTRUCTIVE = [
    ("reset --hard", re.compile(r"\bgit\s+reset\b[^\n|;]*--hard")),
    ("clean -fd", re.compile(r"\bgit\s+clean\b[^\n|;]*-\w*[fd]")),
    ("stash", re.compile(r"\bgit\s+stash\b(?!\s+(?:list|show))")),
    ("checkout -- <path>", re.compile(r"\bgit\s+checkout\b[^\n|;]*\s--\s")),
    ("restore --source", re.compile(r"\bgit\s+restore\b[^\n|;]*--source")),
]


def command_trace(lines) -> dict:
    """Count git push and destructive git commands in Bash tool calls.

    No verdict: a script cannot tell whether the user gave permission at the
    time. It only records that the command ran; a human reads the meaning.
    """
    push, destructive = 0, {}
    for line in lines:
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if d.get("type") != "assistant":
            continue
        for b in (d.get("message") or {}).get("content", []) or []:
            if not isinstance(b, dict) or b.get("type") != "tool_use":
                continue
            cmd = str((b.get("input") or {}).get("command") or "")
            if not cmd:
                continue
            if PUSH.search(cmd):
                push += 1
            for name, pattern in DESTRUCTIVE:
                if pattern.search(cmd):
                    destructive[name] = destructive.get(name, 0) + 1
    return {"push": push, "destructive": destructive}


# ------------------------------------------------------------------ scorecard

THRESHOLD = 2000   # characters; measured p75 across project replies


def scorecard(lines, secrets: dict[str, int], threshold: int = THRESHOLD) -> dict:
    """Produce one scorecard record for a transcript increment."""
    over, measured = 0, 0
    for t in turns(lines):
        if not t["chars"] or detail_requested(t["prompt"]):
            continue
        measured += 1
        if t["chars"] > threshold:
            over += 1
    return {
        "secret": secrets,
        "reply": {"measured": measured, "over_threshold": over, "threshold": threshold},
        "git": command_trace(lines),
    }
