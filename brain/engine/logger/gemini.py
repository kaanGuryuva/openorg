#!/usr/bin/env python3
"""Antigravity PostInvocation logger using the shared Brain summary settings."""

import json
import os
import re
import sys
import time

import claude as shared
import scan


import where  # noqa: E402
STATE_FILE = where.state_path(shared.BRAIN_DIR, "gemini-state", os.path.join(".gemini", "daily-logger.state"))
LOCK_DIR = where.state_path(shared.BRAIN_DIR, "gemini.lock", os.path.join(".gemini", ".logger.lock"))
TRANSCRIPTS = os.path.realpath(os.path.expanduser("~/.gemini/antigravity-cli/brain"))
GEMINI_HOME = os.path.realpath(os.path.expanduser("~/.gemini"))
CONVERSATION_ID = re.compile(r"^[0-9a-fA-F-]{36}$")


def extract(lines):
    dialogue = []
    for line in lines:
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if item.get("status") != "DONE":
            continue
        kind, source = item.get("type"), item.get("source")
        if kind == "USER_INPUT" and source == "USER_EXPLICIT":
            speaker = "USER"
        elif kind == "GENERIC" and source == "MODEL":
            speaker = "GEMINI"
        else:
            continue
        content = item.get("content")
        if isinstance(content, str) and content.strip():
            dialogue.append(f"{speaker}: {content.strip()}")
    return dialogue


def load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as handle:
            return dict(line.rstrip("\n").split("=", 1) for line in handle
                        if "=" in line)
    except FileNotFoundError:
        return {}


def save_state(state):
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        for key, value in state.items():
            handle.write(f"{key}={value}\n")
    os.replace(tmp, STATE_FILE)


def main():
    if os.environ.get("BRAIN_LOGGER_RUNNING") == "1":
        return
    payload = json.load(sys.stdin)
    conversation_id = payload.get("conversationId") or os.environ.get("ANTIGRAVITY_CONVERSATION_ID")
    if not isinstance(conversation_id, str) or not CONVERSATION_ID.fullmatch(conversation_id):
        shared.log("Gemini conversation id missing or invalid")
        return
    # The payload names the transcript (its folder differs per Antigravity
    # product: antigravity-cli, antigravity, antigravity-ide). It must be a
    # file under ~/.gemini; the old fixed path is the fallback.
    transcript = None
    named = payload.get("transcriptPath")
    if isinstance(named, str) and named:
        named = os.path.realpath(os.path.expanduser(named))
        if not (named.startswith(GEMINI_HOME + os.sep) and conversation_id in named
                and os.path.isfile(named)):
            shared.log("Gemini transcriptPath rejected (outside ~/.gemini, other conversation, or missing)")
            return
        transcript = named
    if transcript is None:
        transcript = os.path.realpath(os.path.join(
            TRANSCRIPTS, conversation_id, ".system_generated", "logs", "transcript.jsonl"))
        if not transcript.startswith(TRANSCRIPTS + os.sep) or not os.path.isfile(transcript):
            shared.log("Gemini transcript missing")
            return
    shared.LOCK_DIR = LOCK_DIR
    if not shared.acquire_lock():
        return
    try:
        state = load_state()
        line_key = conversation_id + "_LAST_LINE"
        run_key = conversation_id + "_LAST_RUN"
        last_line = int(state.get(line_key, 0))
        last_run = int(state.get(run_key, 0))
        now = int(time.time())
        if last_run and now - last_run < shared.THROTTLE_SECONDS:
            return
        with open(transcript, encoding="utf-8", errors="replace") as handle:
            lines = handle.readlines()
        if len(lines) <= last_line:
            return
        dialogue = extract(lines[last_line:])
        if dialogue:
            excerpt, secrets = scan.mask("\n\n".join(dialogue))
            if secrets:
                shared.secret_warning(conversation_id, secrets, "Gemini")
            shared.capture_taste(excerpt)
            model_excerpt = excerpt
            if len(model_excerpt) > shared.MAX_PAYLOAD_CHARS:
                markers = [line for line in excerpt.splitlines() if line.startswith("[WIKI]")]
                model_excerpt = "\n".join(markers) + "\n\n" + model_excerpt[-shared.MAX_PAYLOAD_CHARS:]
            prompt = shared.PROMPT_HEADER.replace("Claude Code", "Gemini").replace(
                "{time}", time.strftime("%H:%M")) + model_excerpt
            summary, error = shared.summarise(prompt)
            if error or not shared.valid_summary(summary, excerpt):
                shared.log("Gemini " + (error or "summariser output invalid"))
                summary = (f"## {time.strftime('%H:%M')} — Gemini raw log\n\n"
                           "Summariser unavailable; the conversation below is masked.\n\n"
                           + excerpt)
            elif summary.strip().upper() == "SKIP":
                summary = None
            else:
                summary, _ = scan.mask(summary)
            if summary:
                with open(shared.daily_file(), "a", encoding="utf-8") as handle:
                    handle.write(summary.rstrip() + "\n\n---\n\n")
        state[line_key] = len(lines)
        state[run_key] = now
        save_state(state)
    finally:
        shared.release_lock()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        shared.log(f"Gemini logger error: {exc}")
