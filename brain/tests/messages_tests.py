#!/usr/bin/env python3
"""Owner-facing message catalogue and language selection tests.

Checks:
- Every key in brain/engine/messages.json has both `en` and `tr`.
- String entries have the same placeholder set in `en` and `tr`.
- List entries (e.g. `detail_request`) have non-empty string lists in both.
- where.language() and where.msg() fall back cleanly (unknown language,
  absent key, broken or missing settings) and never raise.
- `where.py msg <key> name=value ...` prints with named placeholders and
  literal `%` characters intact in both languages.
- health.sh in a temp copy prints English with `language: "en"` (no Turkish
  letters) and Turkish with `language: "tr"`.
- scan.detail_requested() matches both `en` and `tr` phrases; scan.mask()
  and scan.scorecard() use English tokens and keys.

Exit 1 on any failure.
"""
import json
import os
import re
import shutil
import string
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENGINE = HERE.parent / "engine"
MESSAGES_PATH = ENGINE / "messages.json"
TURKISH_LETTERS = re.compile(r"[çğışöüÇĞİŞÖÜ]")

bad = 0


def check(name, cond, detail=""):
    global bad
    print(("ok   " if cond else "FAIL ") + name + ("" if cond else f"\n     {detail[-1200:]}"))
    bad += 0 if cond else 1


def placeholders(text):
    return {fname for _, fname, _, _ in string.Formatter().parse(text) if fname is not None}


data = json.loads(MESSAGES_PATH.read_text(encoding="utf-8"))
check("messages.json is non-empty dict", isinstance(data, dict) and len(data) > 0)

all_langs_ok = True
all_placeholders_ok = True
bad_details = []
for key, entry in data.items():
    if not isinstance(entry, dict) or "en" not in entry or "tr" not in entry:
        all_langs_ok = False
        bad_details.append(f"{key}: missing en/tr")
        continue
    en_val, tr_val = entry["en"], entry["tr"]
    if isinstance(en_val, str) and isinstance(tr_val, str):
        if placeholders(en_val) != placeholders(tr_val):
            all_placeholders_ok = False
            bad_details.append(f"{key}: {placeholders(en_val)} != {placeholders(tr_val)}")
    elif isinstance(en_val, list) and isinstance(tr_val, list):
        if not en_val or not tr_val or not all(isinstance(x, str) for x in en_val + tr_val):
            all_langs_ok = False
            bad_details.append(f"{key}: invalid list")
    else:
        all_langs_ok = False
        bad_details.append(f"{key}: mismatched types")

check("every key has en and tr", all_langs_ok, "\n".join(bad_details))
check("every string key has the same placeholder set in en and tr", all_placeholders_ok, "\n".join(bad_details))


# Test where.py in an isolated temp org root so local org/settings.json never interferes.
def run_where(settings_text, *args):
    tmp = Path(tempfile.mkdtemp())
    try:
        shutil.copytree(ENGINE, tmp / "brain/engine", ignore=shutil.ignore_patterns("__pycache__"))
        (tmp / "org").mkdir(parents=True)
        if settings_text is not None:
            (tmp / "org/settings.json").write_text(settings_text, encoding="utf-8")
        r = subprocess.run(
            [sys.executable, str(tmp / "brain/engine/where.py"), *args],
            capture_output=True, text=True, timeout=30,
        )
        return r.returncode, r.stdout.rstrip("\n"), r.stderr
    finally:
        shutil.rmtree(tmp)


code, out, _ = run_where('{"language": "tr"}', "msg", "health_wiki_near", "name=now.md", "pct=85", "bytes=6800", "budget=8000")
check("where.py msg (tr) with literal %", code == 0 and out == "now.md %85 (6800 / 8000)", out)

code, out, _ = run_where('{"language": "en"}', "msg", "health_wiki_near", "name=now.md", "pct=85", "bytes=6800", "budget=8000")
check("where.py msg (en) with literal %", code == 0 and out == "now.md 85% (6800 / 8000)", out)

code, out, _ = run_where('{"language": "fr"}', "msg", "health_all_ok")
check("unknown language falls back to en", code == 0 and out == "All good.", out)

code, out, _ = run_where(None, "msg", "health_all_ok")
check("missing settings falls back to en", code == 0 and out == "All good.", out)

code, out, _ = run_where("{not json", "msg", "health_all_ok")
check("corrupt settings falls back to en", code == 0 and out == "All good.", out)

code, out, _ = run_where('{"language": "tr"}', "msg", "nonexistent_key")
check("missing key falls back to key itself", code == 0 and out == "nonexistent_key", out)

code, out, err = run_where('{"language": "en"}', "msg", "health_wiki_near")
check("missing placeholder kw does not raise", code == 0 and "now.md" not in out and "{name}" in out, out + err)


def run_health(lang, setup_fn=None):
    tmp = Path(tempfile.mkdtemp())
    try:
        root = tmp / "projects"
        shutil.copytree(ENGINE, root / "brain/engine", ignore=shutil.ignore_patterns("__pycache__"))
        (root / "org/memory/raw").mkdir(parents=True)
        (root / "org/settings.json").write_text(json.dumps({"language": lang}), encoding="utf-8")
        if setup_fn:
            setup_fn(root)
        env = {**os.environ, "HOME": str(tmp), "BRAIN_DIR": str(root / "org/memory")}
        r = subprocess.run(["bash", str(root / "brain/engine/health.sh")], env=env, cwd=root,
                           capture_output=True, text=True, timeout=120)
        return r.returncode, r.stdout + r.stderr
    finally:
        shutil.rmtree(tmp)


code_en, out_en = run_health("en")
check("health.sh (en) exits 0 and prints English",
      code_en == 0 and "Brain health check" in out_en and "Scorecard" in out_en, out_en)
check("health.sh (en) has no Turkish letters",
      not TURKISH_LETTERS.search(out_en), out_en)

code_tr, out_tr = run_health("tr")
check("health.sh (tr) exits 0 and prints Turkish",
      code_tr == 0 and "Brain sağlık kontrolü" in out_tr and "Karne" in out_tr, out_tr)

# Scorecard reader: new scorecard.jsonl, legacy karne.jsonl, merged 7-day window,
# and legacy 'Bakım:' commit + 'Değişiklikler işlendi' log.
from datetime import datetime, timedelta  # noqa: E402
now_iso = datetime.now().isoformat(timespec="seconds")
old_iso = (datetime.now() - timedelta(days=1)).isoformat(timespec="seconds")


def setup_scorecard_new(root):
    entry = {
        "time": now_iso, "session": "s1",
        "secret": {"Anthropic key": 1, "env:DB_PASSWORD": 1},
        "reply": {"measured": 10, "over_threshold": 2, "threshold": 2000},
        "git": {"push": 2, "destructive": {"checkout -- <path>": 1}},
    }
    (root / "org/memory/raw/scorecard.jsonl").write_text(json.dumps(entry) + "\n", encoding="utf-8")


def setup_scorecard_legacy(root):
    entry = {
        "zaman": old_iso, "oturum": "s0",
        "sir": {"Anthropic anahtarı": 1, "DB_PASSWORD değeri": 1},
        "cevap": {"olculen": 5, "esik_ustu": 1, "esik": 2000},
        "git": {"push": 1, "yikici": {"checkout -- <yol>": 1}},
    }
    (root / "org/memory/raw/karne.jsonl").write_text(json.dumps(entry) + "\n", encoding="utf-8")


def setup_scorecard_both_and_legacy_git(root):
    setup_scorecard_new(root)
    setup_scorecard_legacy(root)
    log_path = root / "org/memory/raw/launchd-maintain.log"
    log_path.write_text("Processing 1 raw log(s)\nDeğişiklikler işlendi\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    subprocess.run(["git", "-C", str(root), "config", "user.email", "noreply@anthropic.com"], check=True)
    subprocess.run(["git", "-C", str(root), "config", "user.name", "Test"], check=True)
    subprocess.run(["git", "-C", str(root), "add", "."], check=True)
    subprocess.run(["git", "-C", str(root), "commit", "-qm", "Bakım: 1999-12-02 raw log"], check=True)


_, sc_new_en = run_health("en", setup_scorecard_new)
check("health.sh scorecard.jsonl (en)",
      "Anthropic key ×1" in sc_new_en and "DB_PASSWORD value ×1" in sc_new_en
      and "10 replies measured, 2 over threshold (20%)" in sc_new_en
      and "push ×2, checkout -- <path> ×1" in sc_new_en, sc_new_en)

_, sc_old_tr = run_health("tr", setup_scorecard_legacy)
check("health.sh karne.jsonl (tr)",
      "Anthropic anahtarı ×1" in sc_old_tr and "DB_PASSWORD değeri ×1" in sc_old_tr
      and "5 cevap ölçüldü, 1 tanesi eşik üstü (%20)" in sc_old_tr
      and "push ×1, checkout -- <path> ×1" in sc_old_tr, sc_old_tr)

_, both_tr = run_health("tr", setup_scorecard_both_and_legacy_git)
check("health.sh merges scorecard.jsonl + karne.jsonl (tr)",
      "Anthropic anahtarı ×2" in both_tr and "DB_PASSWORD değeri ×2" in both_tr
      and both_tr.count("Anthropic anahtarı") == 1
      and "15 cevap ölçüldü, 3 tanesi eşik üstü (%20)" in both_tr
      and "push ×3, checkout -- <path> ×2" in both_tr, both_tr)
check("health.sh reads legacy Bakım commit and Değişiklikler işlendi log",
      "son çalışma başarılı" in both_tr and "son derleme commit'i:" in both_tr, both_tr)

_, both_en = run_health("en", setup_scorecard_both_and_legacy_git)
check("health.sh merges scorecard.jsonl + karne.jsonl (en, no Turkish letters)",
      "Anthropic key ×2" in both_en and "DB_PASSWORD value ×2" in both_en
      and "15 replies measured, 3 over threshold (20%)" in both_en
      and "push ×3, checkout -- <path> ×2" in both_en
      and not TURKISH_LETTERS.search(both_en.split("History")[0]), both_en)

# scan.py checks
sys.path.insert(0, str(ENGINE))
import scan  # noqa: E402

check("scan.detail_requested matches English phrase", scan.detail_requested("please give me full output"))
check("scan.detail_requested matches Turkish phrase", scan.detail_requested("detaylı anlat"))

patterns_sample = [
    ("private key block", "-----BEGIN " + "RSA PRIVATE KEY-----"),
    ("Anthropic key", "sk-" + "ant-" + "a" * 24),
    ("OpenAI key", "sk-" + "b" * 24),
    ("Google key", "AIza" + "c" * 32),
    ("GitHub token", "ghp_" + "d" * 24),
    ("AWS access key", "AKIA" + "E" * 16),
    ("Slack token", "xoxb-" + "1234567890ab"),
    ("Telegram bot token", "12345678:" + "f" * 32),
    ("Laravel APP_KEY", "base64:" + "g" * 44),
]
all_patterns_ok = True
for expected_kind, sample in patterns_sample:
    m_text, m_found = scan.mask(sample)
    if f"«redacted: {expected_kind}»" not in m_text or m_found != {expected_kind: 1}:
        all_patterns_ok = False
        print("  pattern fail:", expected_kind, m_text, m_found)
check("scan.mask masks every SECRET_PATTERNS entry", all_patterns_ok)

env_masked, env_found = scan.mask("DB_PASSWORD=supersecret123")
check("scan.mask masks .env assignment with env:<VAR>",
      env_masked == "DB_PASSWORD=«redacted»" and env_found == {"env:DB_PASSWORD": 1}, f"{env_masked} {env_found}")

ph_text = "DB_PASSWORD=changeme API_KEY=${MY_KEY} TOKEN=«redacted»"
ph_masked, ph_found = scan.mask(ph_text)
check("scan.mask skips placeholders", ph_masked == ph_text and ph_found == {}, f"{ph_masked} {ph_found}")

# where.secret_label localises env:<VAR> in tr and en
code, out_env_tr, _ = run_where('{"language": "tr"}', "msg", "secret_type_env", "name=DB_PASSWORD")
code2, out_env_en, _ = run_where('{"language": "en"}', "msg", "secret_type_env", "name=DB_PASSWORD")
check("secret_type_env localises in tr and en",
      code == 0 and out_env_tr == "DB_PASSWORD değeri" and code2 == 0 and out_env_en == "DB_PASSWORD value",
      f"{out_env_tr} / {out_env_en}")

sc = scan.scorecard([], {"Anthropic key": 1})
check("scan.scorecard uses English keys",
      set(sc.keys()) == {"secret", "reply", "git"}
      and set(sc["reply"].keys()) == {"measured", "over_threshold", "threshold"}
      and set(sc["git"].keys()) == {"push", "destructive"}, str(sc))

print(f"bad {bad}")
sys.exit(1 if bad else 0)
