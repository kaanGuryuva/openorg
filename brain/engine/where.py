#!/usr/bin/env python3
"""Finds a project's memory from any folder, without wrapper scripts.

A project root is a folder holding `org/memory/AGENTS.md`. `AGENTS.md` is the
marker because people write it; maintenance never creates it (it does create
QUESTIONS.md).

    where.py <folder> [--field memory|project|id|org]   one project, walking up
    where.py --list                                     every project root
    where.py msg <key> [name=value ...]                 one owner-facing message

Exits 1 and prints nothing when <folder> is not inside a project.
The organisation root is two levels above this file (<root>/brain/engine).
"""
import json
import os
import sys

ENGINE = os.path.dirname(os.path.realpath(__file__))
ORG_ROOT = os.path.dirname(os.path.dirname(ENGINE))
MEMORY_FORMS = (os.path.join("org", "memory"),)
# Where projects live below the organisation root.
PROJECT_PARENTS = ("work",)


def memory_of(folder):
    """The memory dir of a project root, or None."""
    for form in MEMORY_FORMS:
        candidate = os.path.join(folder, form)
        if os.path.isfile(os.path.join(candidate, "AGENTS.md")):
            return candidate
    return None


def project_id(project_root):
    rel = os.path.relpath(project_root, ORG_ROOT)
    return "root" if rel == "." else rel.replace(os.sep, "-")


def _inside_org(path):
    return path == ORG_ROOT or path.startswith(ORG_ROOT + os.sep)


def resolve(start=None):
    """(project_root, memory_dir, project_id) for a folder, or None.

    BRAIN_DIR, when set, names the memory dir directly (the old wrappers and
    nightly.sh set it)."""
    env = os.environ.get("BRAIN_DIR")
    if env and start is None:
        memory = os.path.realpath(env)
        parent = os.path.dirname(memory)
        root = os.path.dirname(parent) if os.path.basename(parent) == "org" else parent
        if not _inside_org(root):
            return None
        return root, memory, project_id(root)
    if start == "":
        return None
    folder = os.path.realpath(start or os.getcwd())
    if not _inside_org(folder):
        return None
    parents = tuple(os.path.join(ORG_ROOT, p) for p in PROJECT_PARENTS)
    while True:
        # Only the places projects live count (the root, work/*), so a
        # memory/ folder deep inside a code repo is never taken for a project.
        memory = memory_of(folder) if (folder == ORG_ROOT or os.path.dirname(folder) in parents) else None
        if memory:
            return folder, memory, project_id(folder)
        if folder == ORG_ROOT:
            return None
        parent = os.path.dirname(folder)
        # A folder under work/ without a Brain is not the root's:
        # stop there rather than log it into the organisation's memory.
        if parent in (os.path.join(ORG_ROOT, p) for p in PROJECT_PARENTS):
            return None
        folder = parent


def projects():
    """Every project root: the organisation root, then work/*."""
    found = []
    if memory_of(ORG_ROOT):
        found.append(ORG_ROOT)
    for parent in PROJECT_PARENTS:
        base = os.path.join(ORG_ROOT, parent)
        if not os.path.isdir(base):
            continue
        for name in sorted(os.listdir(base)):
            folder = os.path.join(base, name)
            if os.path.isdir(folder) and memory_of(folder):
                found.append(folder)
    return found


def settings():
    """org/settings.json as a dict ({} when missing or unreadable)."""
    try:
        with open(os.path.join(ORG_ROOT, "org", "settings.json"), encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def language():
    """Organisation language from org/settings.json ('en' or 'tr', default 'en')."""
    lang = settings().get("language")
    return lang if lang in ("en", "tr") else "en"


def _messages():
    try:
        with open(os.path.join(ENGINE, "messages.json"), encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def msg(key, **kw):
    """Owner-facing message for `key` in the organisation's language.

    Falls back to 'en', then to `key` itself; never raises.
    """
    entry = _messages().get(key)
    if not isinstance(entry, dict):
        return key
    lang = language()
    template = entry.get(lang)
    if not isinstance(template, str):
        template = entry.get("en")
    if not isinstance(template, str):
        return key
    if not kw:
        return template
    try:
        return template.format_map(kw)
    except Exception:
        return template


_SECRET_TYPE_KEYS = {
    "private key block": "secret_type_private_key_block",
    "Anthropic key": "secret_type_anthropic_key",
    "OpenAI key": "secret_type_openai_key",
    "Google key": "secret_type_google_key",
    "GitHub token": "secret_type_github_token",
    "AWS access key": "secret_type_aws_access_key",
    "Slack token": "secret_type_slack_token",
    "Telegram bot token": "secret_type_telegram_bot_token",
    "Laravel APP_KEY": "secret_type_laravel_app_key",
}
_LEGACY_SECRET_TYPES = {
    "\u00f6zel anahtar blo\u011fu": "private key block",
    "Anthropic anahtar\u0131": "Anthropic key",
    "OpenAI anahtar\u0131": "OpenAI key",
    "Google anahtar\u0131": "Google key",
    "AWS eri\u015fim anahtar\u0131": "AWS access key",
}
_LEGACY_ENV_SUFFIX = " de\u011feri"


def canonical_secret_type(kind):
    """Normalise legacy Turkish or English secret type names to a canonical key."""
    if kind.startswith("env:"):
        return kind
    if kind.endswith(_LEGACY_ENV_SUFFIX):
        return "env:" + kind[:-len(_LEGACY_ENV_SUFFIX)]
    if kind.endswith(" value"):
        return "env:" + kind[:-len(" value")]
    return _LEGACY_SECRET_TYPES.get(kind, kind)


def secret_label(kind):
    """Owner-facing label for a canonical or legacy secret type."""
    canon = canonical_secret_type(kind)
    if canon.startswith("env:"):
        return msg("secret_type_env", name=canon[4:])
    key = _SECRET_TYPE_KEYS.get(canon)
    return msg(key) if key else canon


def identity():
    """Who owns the organisation: {"owner", "label_prefix"} from the
    `identity` block of org/settings.json, then the old top-level `owner`,
    then the generic defaults."""
    org = settings()
    block = org.get("identity")
    block = block if isinstance(block, dict) else {}

    def text(value):
        return value.strip() if isinstance(value, str) and value.strip() else None

    return {
        "owner": text(block.get("owner")) or text(org.get("owner")) or "Owner",
        "label_prefix": text(block.get("label_prefix")) or "com.openorg.brain",
    }


def engine_settings(memory):
    """The engine's settings for one project from org/settings.json.
    Keys: project_name, maintenance, logging, owner."""
    org = settings()
    root = _project_root_from_memory(memory)
    pid = project_id(root)
    name = org.get("projects", {}).get(pid, {}).get("name") or os.path.basename(root)
    return {
        "project_name": name,
        "maintenance": org.get("maintenance"),
        "logging": org.get("logging"),
        "owner": identity()["owner"],
    }


def state_dir(pid):
    """Machine-local state for one project, outside every repo."""
    return os.path.join(os.path.expanduser("~/.local/state/openorg"), pid)


def _project_root_from_memory(memory):
    memory = os.path.realpath(memory)
    parent = os.path.dirname(memory)
    return os.path.dirname(parent) if os.path.basename(parent) == "org" else parent


def state_path(memory, new_name, old_rel=None):
    """A logger/engine state file in ~/.local/state/openorg/<id>, created on demand."""
    pid = project_id(_project_root_from_memory(memory))
    folder = state_dir(pid)
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, new_name)


def main(argv):
    if argv[:1] == ["--list"]:
        for root in projects():
            print(root)
        return 0
    if argv[:1] == ["msg"]:
        if len(argv) < 2:
            return 1
        kw = {}
        for item in argv[2:]:
            if "=" in item:
                k, v = item.split("=", 1)
                kw[k] = v
        print(msg(argv[1], **kw))
        return 0
    # --at <folder> takes any string (a hook's cwd may start with "-");
    # a bare first argument is the folder too.
    if "--at" in argv:
        i = argv.index("--at")
        start = argv[i + 1] if i + 1 < len(argv) else ""
        if start and not os.path.isabs(start):
            return 1   # a hook's cwd is always absolute
    else:
        start = argv[0] if argv and not argv[0].startswith("--") else None
    field = "memory"
    if "--field" in argv:
        field = argv[argv.index("--field") + 1]
    if start is not None:
        os.environ.pop("BRAIN_DIR", None)
    found = resolve(start)
    if not found:
        return 1
    root, memory, pid = found
    print({"memory": memory, "project": root, "id": pid, "org": ORG_ROOT}[field])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
