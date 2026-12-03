#!/usr/bin/env python3
"""Nightly taste compile: org/taste/raw/*.md into likes.md, dislikes.md, INDEX.md.

  taste.py              compile, archive the raws, commit org/taste/
  taste.py --no-commit  the same, leaving the result in the working tree

principles.md is only the owner's: it is sent as context and never written. What the
model cannot settle goes to org/taste/QUESTIONS.md, for the owner.
"""

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scan
import where

ROOT = Path(__file__).resolve().parents[2]
TASTE = ROOT / "org" / "taste"
RAW = TASTE / "raw"
PROCESSED = RAW / "processed"
_TASTE_SETTINGS = where.settings().get("taste") or {}
MODEL = _TASTE_SETTINGS.get("model", "claude-opus-5-5")
EFFORT = _TASTE_SETTINGS.get("effort", "high")
OWNER = where.identity()["owner"]
RAW_LIMIT = 150_000
INDEX_LIMIT = 4_000

OUTPUT = {"likes": "likes.md", "dislikes": "dislikes.md", "index": "INDEX.md",
          "questions": "QUESTIONS.md"}
HEADINGS = {"likes": "# Likes", "dislikes": "# Dislikes", "index": "# Taste",
            "questions": "# Taste questions"}
SCHEMA = {
    "type": "object",
    "properties": {**{key: {"type": "string"} for key in OUTPUT},
                   "report": {"type": "string"}},
    "required": [*OUTPUT, "report"],
    "additionalProperties": False,
}

INSTRUCTIONS = """You keep the record of {owner}'s design taste. Below are the current files and
new [TASTE] lines from work sessions. Return the full new text of likes.md,
dislikes.md, INDEX.md and QUESTIONS.md. Write the files in English; keep {owner}'s
own quoted words as they are. Invent nothing: every entry rests on a line here.

Levels:
- A signal seen once is an observation. Seen 2+ times, or across places, it is a
  leaning. Never write "principle": only {owner} promotes one. principles.md is
  given for context and is not yours to change.
- Entry format stays: `- [level] What — evidence / quote (project, date)`.

Conflicts:
- Where a newer signal on the same subject contradicts an older one, the newer
  wins. Keep the older entry and end it with `(superseded YYYY-MM-DD: <new entry
  in a few words>)`. Superseded entries do not count toward any level and do not
  appear in INDEX.md.
- A signal about one context ("only in the blog list") is written as that
  context's exception, not as a general rule and not as a superseding of the
  general rule.
- A signal {owner} reversed within one piece of work counts only as its final state.
- If the new lines leave you unable to tell which holds, whether something is a
  general rule or an exception, do not choose: leave the entries as they are and
  ask in QUESTIONS.md. Ask only about the new lines, never about older entries:
  if {owner} removed a question, they have no view on it, so do not raise it again.

Do not treat these as taste: instructions to agents, notes about how a feature
works, or lines that only state a measurement with no reaction from {owner}. Mention
any you skipped in the report.

QUESTIONS.md starts with `# Taste questions`, then two sections:
- `## For {owner}`: one short plain line per open question, with the entries it
  concerns. Keep open questions already there; drop one only if a new line
  answers it, and apply that answer.
- `## Principle candidates`: signals with 3+ separate pieces of evidence, for
  {owner} to promote or not. Not what principles.md already holds. Evidence count
  is not enough: propose only a way of thinking that would hold in a different
  kind of project (say, a portfolio and a dashboard alike). Leave out a choice
  of a specific colour, element, component or size, and anything whose evidence
  comes from one screen type or one piece of work; those stay leanings. Word the
  candidate as the general rule, and for each one say which different kinds of
  work it would apply to and how many projects the evidence comes from. Evidence
  from one project is allowed, but say so. Fewer is better; none is a fine answer.
- `## Declined candidates`: keep this section word for word; never propose what
  it lists. INDEX.md marks what principles.md holds with "(principle)".

INDEX.md starts with `# Taste`, stays one page (under 4000 characters), and lists
the strongest current signals, most important first. Keep its intro lines. Say
where a signal has a known exception.

report: a few plain lines on what changed.
"""
INSTRUCTIONS = INSTRUCTIONS.replace("{owner}", OWNER)


def log(message):
    print(message, flush=True)


def read(name):
    path = TASTE / name
    return path.read_text(encoding="utf-8") if path.exists() else ""


def ask(prompt):
    env = dict(os.environ)
    env["BRAIN_LOGGER_RUNNING"] = "1"
    env["PATH"] = str(Path.home() / ".local/bin") + os.pathsep + env.get("PATH", "")
    with tempfile.TemporaryDirectory(prefix="taste-") as folder:
        result = subprocess.run(
            ["claude", "-p", "--model", MODEL, "--effort", EFFORT, "--restricted",
             "--tools", "Read", "--strict-mcp-config", "--no-session-persistence",
             "--output-format", "json", "--json-schema", json.dumps(SCHEMA)],
            cwd=folder, env=env, input=prompt, capture_output=True, text=True, timeout=1800)
    if result.returncode != 0:
        raise RuntimeError(f"claude exited {result.returncode}: {(result.stderr or result.stdout)[-600:]}")
    wrapper = json.loads(result.stdout)
    if wrapper.get("is_error") or wrapper.get("subtype") != "success":
        raise RuntimeError(f"claude returned {wrapper.get('subtype')}: {str(wrapper.get('result', ''))[:300]}")
    proposal = wrapper.get("structured_output")
    if not isinstance(proposal, dict):
        raise ValueError("claude returned no structured_output")
    log(f"Model: ${wrapper.get('total_cost_usd', 0):.2f}.")
    return proposal


def validate(proposal):
    for key, heading in HEADINGS.items():
        if not proposal.get(key, "").startswith(heading):
            raise ValueError(f"{OUTPUT[key]} does not start with {heading!r}")
    if len(proposal["index"]) > INDEX_LIMIT:
        raise ValueError(f"INDEX.md is {len(proposal['index'])} characters, over {INDEX_LIMIT}")
    for key in ("likes", "dislikes"):
        if "[principle]" in proposal[key]:
            raise ValueError(f"{OUTPUT[key]} promotes a principle; only {OWNER} does")
        # Compiling adds to the record; a shorter file means entries were lost.
        if len(proposal[key]) < len(read(OUTPUT[key])):
            raise ValueError(f"{OUTPUT[key]} would shrink; entries must be kept")


def main():
    no_commit = sys.argv[1:] == ["--no-commit"]
    pending = sorted(RAW.glob("*.md"))
    if not pending:
        log("No unprocessed raw log. Maintenance complete.")
        return
    watched = [*pending, *(TASTE / name for name in OUTPUT.values() if (TASTE / name).exists())]
    fingerprints = {p: p.stat().st_mtime_ns for p in watched}
    raw = "\n\n".join(scan.mask(p.read_text(encoding="utf-8"))[0] for p in pending)
    if len(raw) > RAW_LIMIT:
        raise RuntimeError(f"raw is {len(raw)} characters, over {RAW_LIMIT}")
    log(f"Processing {len(pending)} raw log(s) with {MODEL}.")
    current = "".join(f"\n===== {name} =====\n{read(name)}\n"
                      for name in ["principles.md", *OUTPUT.values()])
    proposal = ask(f"{INSTRUCTIONS}\nCurrent files:\n{current}\n===== new lines =====\n{raw}\n")
    validate(proposal)
    if any(p.stat().st_mtime_ns != stamp for p, stamp in fingerprints.items()):
        raise RuntimeError("a taste file changed during the model call; retry next run")
    for key, name in OUTPUT.items():
        (TASTE / name).write_text(proposal[key].rstrip() + "\n", encoding="utf-8")
    PROCESSED.mkdir(exist_ok=True)
    for path in pending:
        path.rename(PROCESSED / f"{path.stem}_{int(time.time())}.md")
    if not no_commit:
        # org/taste is either inside the organisation's repo (an older install)
        # or its own repo (setup.py): commit in whichever repo holds it.
        top = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=TASTE,
                             capture_output=True, text=True, check=True).stdout.strip()
        rel = os.path.relpath(TASTE, top)
        subprocess.run(["git", "add", "--", rel], cwd=top, check=True)
        subprocess.run(["git", "commit", "-q", "-m",
                        f"Taste: {time.strftime('%Y-%m-%d')} compiled", "--", rel],
                       cwd=top, check=True)
    log(proposal["report"])
    log("Maintenance complete.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Maintenance failed: {exc}", file=sys.stderr)
        sys.exit(1)
