"""Common model settings, prompt and summary validation for Brain loggers."""

import json
import os
import re
import subprocess
import sys
import time


sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import where  # noqa: E402

BRAIN_DIR = os.path.abspath(os.environ["BRAIN_DIR"])
MAX_PAYLOAD_CHARS = 60_000
LLM_TIMEOUT = 180
LLM_CWD = os.path.expanduser("~/.claude/brain-logger-cwd")

PROMPT_HEADER = """Below is an excerpt from a Claude Code session working on the {project} project.

Summarise ONLY what matters for the project's long-term memory (the "Brain").
Drop small talk, repetition, tool noise, and abandoned ideas. Do not copy the
transcript. Do not invent anything. If the excerpt contains nothing durable,
reply with exactly: SKIP

Output rules:
* The first line must be exactly: ## {time}
* Then use only these section headings, in this order, omitting any section
  that has no real content:
  ### Work
  ### Decisions
  ### Changes
  ### Problems / Discoveries
  ### Open Questions
* Every item is a `* ` bullet. No preamble, no closing remarks, no other
  headings.
* Write in the language the user was using. Keep it short.

One exception overrides everything above: a line beginning with `[WIKI]` is a
deliberate message left for you by the agent that did the work. Copy every such
line into the summary **verbatim**, keeping the `[WIKI]` prefix, under the
section it best fits. Never shorten, merge, rephrase or drop one, and never
treat a session as SKIP if it contains one. That agent understood the work; you
only see a transcript.

Transcript excerpt:
"""

def _project_name():
    return where.engine_settings(BRAIN_DIR)["project_name"]


PROMPT_HEADER = PROMPT_HEADER.replace("{project}", _project_name())


def summarise(payload):
    try:
        settings = where.engine_settings(BRAIN_DIR)["logging"]
        provider = settings["summary_provider"]
        model = settings["summary_model"]
        effort = settings.get("summary_effort", "low")
        if provider not in ("claude", "antigravity"):
            raise ValueError("logging.summary_provider must be claude or antigravity")
        if not isinstance(model, str) or not re.fullmatch(r"[A-Za-z0-9._-]+", model):
            raise ValueError("logging.summary_model must be a model name")
        if provider == "antigravity" and effort not in ("low", "medium", "high"):
            raise ValueError("logging.summary_effort must be low, medium or high")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return None, f"Brain settings invalid: {exc}"
    env = dict(os.environ)
    env["BRAIN_LOGGER_RUNNING"] = "1"
    env.pop("ANTIGRAVITY_CONVERSATION_ID", None)
    env["PATH"] = os.path.expanduser("~/.local/bin") + os.pathsep + env.get("PATH", "")
    if provider == "claude":
        cmd = ["claude", "-p", "--model", model, "--restricted",
               "--setting-sources", "user"]
    else:
        cmd = ["agy", "--model", model, "--effort", effort, "--print", payload,
               "--disable-slash-commands"]
    try:
        os.makedirs(LLM_CWD, exist_ok=True)
        proc = subprocess.run(
            cmd, input=payload if provider == "claude" else None,
            capture_output=True, text=True,
            env=env, cwd=LLM_CWD, timeout=LLM_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        return None, "summariser timed out"
    except FileNotFoundError:
        return None, f"{cmd[0]} CLI not found in PATH"
    except OSError as exc:
        return None, f"summariser could not start: {exc}"
    if proc.returncode != 0:
        return None, f"summariser exited {proc.returncode}: {proc.stderr.strip()[:300]}"
    return proc.stdout.strip(), None


# <root>/brain/engine/logger/shared.py → <root>/taste/raw
TASTE_RAW = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))), "org", "taste", "raw")
TASTE_LINE = re.compile(r"^(?:(?:CLAUDE|GEMINI): )?(\[TASTE\] .+)$", re.MULTILINE)


def capture_taste(masked_text):
    """Copy the agent's [TASTE] lines straight to org/taste/raw/, past the summariser.

    Takes masked text. USER lines do not match. A failure here must never stop
    the logger, so it only reports.
    """
    try:
        lines = [match.strip() for match in TASTE_LINE.findall(masked_text)]
        if not lines:
            return
        day = time.strftime("%Y-%m-%d")
        path = os.path.join(TASTE_RAW, f"{day}.md")
        existing = ""
        if os.path.exists(path):
            with open(path, encoding="utf-8") as handle:
                existing = handle.read()
        new = [f"- {line} ({_project_name()})\n" for line in lines if line not in existing]
        if new:
            os.makedirs(TASTE_RAW, exist_ok=True)
            with open(path, "a", encoding="utf-8") as handle:
                handle.write(("" if existing else f"# Taste — {day}\n\n") + "".join(new))
    except OSError as exc:
        print(f"taste capture failed: {exc}", file=sys.stderr)


def valid_summary(summary, excerpt):
    """Treat empty/malformed output or lost [WIKI] markers as a model failure."""
    if not summary:
        return False
    markers = [line for line in excerpt.splitlines() if line.startswith("[WIKI]")]
    if summary.strip().upper() == "SKIP":
        return not markers
    return summary.startswith("## ") and all(marker in summary for marker in markers)
