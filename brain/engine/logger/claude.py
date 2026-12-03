#!/usr/bin/env python3
"""Daily Logger for Claude Code sessions.

Invoked by the Stop and SessionEnd hooks (see .claude/settings.json). Reads the hook payload
from stdin, extracts the part of the session transcript that has not been
logged yet, asks a cheap model to summarise it, and appends the result to
org/memory/raw/YYYY-MM-DD.md.

Design constraints:
  * Never block or fail the parent session. The shell wrapper backgrounds this
    script and answers the hook immediately, so summarisation never adds
    latency to a turn. A lock keeps concurrent runs from racing on state.
  * Throttled per session so a chatty session does not trigger a summary on
    every turn.
  * Summarisation runs with the configured CLI and model in a neutral working
    directory, with BRAIN_LOGGER_RUNNING=1 so child sessions cannot re-trigger
    this hook.
  * Secrets are masked *before* the excerpt reaches the summariser (see
    brain/engine/scan.py). Masking after the model call would send the key to an
    API a second time by our own hand.

The Antigravity logger (brain/engine/logger/gemini.py) keeps its own state file.
Both append to the same daily raw log.
"""
import json
import os
import sys
import time
from datetime import datetime

from shared import MAX_PAYLOAD_CHARS, PROMPT_HEADER, capture_taste, summarise, valid_summary

try:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    import scan
except Exception:       # a broken scanner must not stop the logging
    scan = None

BRAIN_DIR = os.path.abspath(os.environ["BRAIN_DIR"])
RAW_DIR = os.path.join(BRAIN_DIR, "raw")
SCORECARD_FILE = os.path.join(RAW_DIR, "scorecard.jsonl")   # maintain.sh globs raw/*.md
import where  # noqa: E402  (engine folder is on sys.path via shared)
STATE_FILE = where.state_path(BRAIN_DIR, "claude-state.json", os.path.join(".claude", "daily-logger.state.json"))
LOCK_DIR = where.state_path(BRAIN_DIR, "claude.lock", os.path.join(".claude", ".logger.lock"))
LOCK_STALE_SECONDS = 900

THROTTLE_SECONDS = 600          # do not summarise more often than this
END_LOCK_WAIT_SECONDS = 300     # SessionEnd waits this long for a running Stop run
MIN_NEW_LINES = 6               # skip trivially short increments

def log(msg):
    print(f"[claude-logger] {msg}", file=sys.stderr)


def finish(msg=None, code=0):
    if msg:
        log(msg)
    release_lock()
    print("{}")
    sys.exit(code)


def acquire_lock():
    """Single-writer guard. A lock left behind by a killed run goes stale."""
    try:
        os.makedirs(os.path.dirname(LOCK_DIR), exist_ok=True)
        os.mkdir(LOCK_DIR)
        return True
    except FileExistsError:
        try:
            age = time.time() - os.path.getmtime(LOCK_DIR)
        except OSError:
            return False
        if age < LOCK_STALE_SECONDS:
            return False
        try:
            os.rmdir(LOCK_DIR)
            os.mkdir(LOCK_DIR)
            return True
        except OSError:
            return False
    except OSError:
        return False


def release_lock():
    try:
        os.rmdir(LOCK_DIR)
    except OSError:
        pass


def load_state():
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_state(state):
    # Forget sessions we have not seen in a month so the file cannot grow
    # without bound.
    cutoff = time.time() - 30 * 86400
    state = {k: v for k, v in state.items() if float(v.get("last_run", 0)) >= cutoff}
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)
    os.replace(tmp, STATE_FILE)


def block_text(block):
    """Render one content block as a single compact line, or None to drop it."""
    btype = block.get("type")
    if btype == "text":
        return block.get("text", "").strip() or None
    if btype == "tool_use":
        name = block.get("name", "tool")
        inp = block.get("input", {}) or {}
        for key in ("command", "file_path", "pattern", "path", "prompt", "url"):
            if key in inp:
                return f"[{name}] {str(inp[key])[:200]}"
        return f"[{name}]"
    # thinking, tool_result, images and everything else are noise here
    return None


def extract(lines):
    """Turn raw transcript lines into a compact user/assistant dialogue."""
    out = []
    for line in lines:
        try:
            entry = json.loads(line)
        except Exception:
            continue
        etype = entry.get("type")
        if etype not in ("user", "assistant"):
            continue
        content = (entry.get("message") or {}).get("content")
        parts = []
        if isinstance(content, str):
            text = content.strip()
            # skip harness plumbing that is not real conversation
            if text.startswith(("<local-command-", "<command-name>", "<system-reminder>")):
                continue
            if text:
                parts.append(text)
        elif isinstance(content, list):
            for block in content:
                if isinstance(block, dict):
                    rendered = block_text(block)
                    if rendered:
                        parts.append(rendered)
        if not parts:
            continue
        speaker = "USER" if etype == "user" else "CLAUDE"
        out.append(f"{speaker}: " + "\n".join(parts))
    return out


def daily_file():
    """Path of today's raw log, created with its header if missing."""
    os.makedirs(RAW_DIR, exist_ok=True)
    path = os.path.join(RAW_DIR, datetime.now().strftime("%Y-%m-%d") + ".md")
    if not os.path.exists(path):
        with open(path, "w", encoding="utf-8") as f:
            f.write(f"# Daily Log — {datetime.now():%Y-%m-%d}\n\n")
    return path


def secret_warning(session_id, secrets, agent_name="Claude Code"):
    """Write a visible rotate-me warning into today's log.

    Deliberately independent of the summary: a session the model calls SKIP,
    or one whose summariser fails, must still leave this line. Deduplicated by
    an HTML-comment marker so a retried run cannot warn twice.

    Masking is not a fix. The key already reached the API and the agent's own
    transcript on disk when it was pasted; what masking buys is that the
    *permanent* copy — raw/ to wiki/ to git — stays clean. The action the human
    has to take is to rotate the key, and nothing else here says so.
    """
    raw_types = ", ".join(sorted(secrets))
    marker = f"<!-- sir:{session_id[:8]}:{raw_types} -->"
    path = daily_file()
    try:
        with open(path, "r", encoding="utf-8") as f:
            if marker in f.read():
                return False
    except OSError:
        pass
    local_types = ", ".join(where.secret_label(k) for k in sorted(secrets))
    heading = where.msg("secret_warning_heading", time=datetime.now().strftime("%H:%M"))
    body = where.msg("secret_warning_body", types=local_types, agent=agent_name)
    with open(path, "a", encoding="utf-8") as f:
        f.write(f"{marker}\n{heading}\n\n{body}\n\n---\n\n")
    return True


def write_scorecard(session_id, lines, secrets):
    """Append one scorecard line for this increment. Counts, never verdicts."""
    if scan is None:
        return
    try:
        data = scan.scorecard(lines, secrets)
        data.update({"time": datetime.now().isoformat(timespec="seconds"),
                     "session": session_id[:8]})
        os.makedirs(RAW_DIR, exist_ok=True)
        with open(SCORECARD_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(data, ensure_ascii=False) + "\n")
    except Exception as exc:
        log(f"could not write scorecard: {exc}")


def main():
    if os.environ.get("BRAIN_LOGGER_RUNNING") == "1":
        print("{}")  # we are inside the summariser's own session
        sys.exit(0)

    try:
        payload = json.load(sys.stdin)
    except Exception:
        payload = None

    # SessionEnd is the last chance to log this session: it skips the throttle
    # and waits for a Stop run that may still hold the lock.
    is_end = isinstance(payload, dict) and payload.get("hook_event_name") == "SessionEnd"
    deadline = time.time() + (END_LOCK_WAIT_SECONDS if is_end else 0)
    while not acquire_lock():
        if time.time() >= deadline:
            print("{}")
            sys.exit(0)
        time.sleep(2)

    if payload is None:
        finish("could not parse hook payload")

    session_id = payload.get("session_id") or "unknown"
    transcript = payload.get("transcript_path")
    if not transcript or not os.path.isfile(transcript):
        finish(f"transcript not found: {transcript}")

    state = load_state()
    entry = state.get(session_id, {})
    last_line = int(entry.get("last_line", 0))
    last_run = float(entry.get("last_run", 0))
    now = time.time()

    if not is_end and last_run and now - last_run < THROTTLE_SECONDS:
        finish(f"throttled ({int(now - last_run)}s since last run)")

    with open(transcript, "r", encoding="utf-8", errors="replace") as f:
        all_lines = f.readlines()

    if len(all_lines) <= last_line + MIN_NEW_LINES:
        finish("not enough new transcript lines")

    dialogue = extract(all_lines[last_line:])
    if not dialogue:
        state[session_id] = {"last_line": len(all_lines), "last_run": last_run}
        save_state(state)
        finish("nothing loggable in the new lines")

    text = "\n\n".join(dialogue)
    if scan is None:
        finish("masking scanner unavailable")

    # Mask before anything leaves this process. Done on the full text rather
    # than the truncated tail, so the scorecard counts every secret in the
    # increment even when only the tail is sent to the model.
    secrets = {}
    try:
        text, secrets = scan.mask(text)
    except Exception as exc:
        log(f"masking failed, summary skipped: {exc}")
        finish("masking failed")     # never send an unmasked excerpt
    if secrets:
        secret_warning(session_id, secrets)
        log(f"masked: {secrets}")

    capture_taste(text)

    new_lines = all_lines[last_line:]

    raw_text = text
    if len(text) > MAX_PAYLOAD_CHARS:
        text = text[-MAX_PAYLOAD_CHARS:]

    prompt = PROMPT_HEADER.replace("{time}", datetime.now().strftime("%H:%M")) + text
    summary, err = summarise(prompt)
    if err or not valid_summary(summary, raw_text):
        log(err or "summariser output invalid")
        summary = (f"## {datetime.now():%H:%M} — Claude Code raw log\n\n"
                   "Summariser unavailable; the conversation below is masked.\n\n"
                   + raw_text)
    elif summary.strip().upper() != "SKIP":
        summary, _ = scan.mask(summary)

    write_scorecard(session_id, new_lines, secrets)

    if not summary or summary.strip().upper().startswith("SKIP"):
        state[session_id] = {"last_line": len(all_lines), "last_run": now}
        save_state(state)
        finish("model reported nothing durable")

    log_file = daily_file()
    with open(log_file, "a", encoding="utf-8") as f:
        f.write(summary.rstrip() + "\n\n---\n\n")

    state[session_id] = {"last_line": len(all_lines), "last_run": now}
    save_state(state)
    finish(f"appended summary to {log_file}")


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as exc:  # never break the parent session
        finish(f"unexpected error: {exc}")
