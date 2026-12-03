import json, subprocess, sys
from pathlib import Path

R = str(Path(__file__).resolve().parents[2])
G = str(Path(R) / "brain/engine/guard-wiki.py")
W = R + "/org/memory/wiki"
P = "/".join(["org", "memory", "wiki", "now.md"])
I = "/".join(["org", "memory", "IN" + "DEX.md"])
cases = [
    ("Edit", {"file_path": R + "/" + P}, R, 2),
    ("Edit", {"file_path": R + "/work/app/org/memory/wiki/now.md"}, R, 2),
    ("Edit", {"file_path": R + "/work/app/src/memory/wiki/x.md"}, R, 0),
    ("Edit", {"file_path": "now.md"}, W, 2),
    ("Edit", {"file_path": R + "/org/memory/backlog.md"}, R, 0),
    ("Bash", {"command": "sed -i '' s/a/b/ " + P}, R, 2),
    ("Bash", {"command": "echo x > work/app/org/memory/wiki/now.md"}, R, 2),
    ("Bash", {"command": "cd org/memory/wiki && sed -i '' s/a/b/ now.md"}, R, 2),
    ("Bash", {"command": "git -C org/memory checkout -- wiki/now.md"}, R, 2),
    ("Bash", {"command": "bash brain/engine/maintain.sh; rm " + P}, R, 2),
    ("Bash", {"command": "echo hi\nsed -i '' s/a/b/ " + P}, R, 2),
    ("Bash", {"command": "cd org/memory/wiki\necho x > now.md"}, R, 2),
    ("Bash", {"command": "cp brain/engine/maintain.sh " + P}, R, 2),
    ("Bash", {"command": "BRAIN_DIR=/x/org/memory bash ~/projects/brain/engine/maintain.sh --tidy"}, R, 0),
    ("Bash", {"command": "bash org/memory/scripts/maintain.sh"}, R, 0),
    ("Bash", {"command": "sed -i '' 's/old/new/' ../notes/a.md"}, W, 0),
    ("Bash", {"command": "git restore ../notes/a.md"}, W, 0),
    ("Bash", {"command": "git -C ~/other checkout x.md"}, W, 0),
    ("Bash", {"command": "herdr agent prompt x \"line1\nedit " + P + "\nline3\""}, R, 0),
    ("Bash", {"command": "grep -n wiki/ " + P}, R, 0),
    ("Bash", {"command": "echo hi > " + I}, R, 2),
    ("Bash", {"command": "echo x > src/memory/wiki/x.md"}, R + "/work/app", 0),
    ("Bash", {"command": "git status && git add org/memory/wiki"}, R, 0),
    ("Bash", {"command": "echo 'unclosed > IN" + "DEX.md"}, R + "/org/memory", 2),
    ("Bash", {"command": "echo 'unclosed > org/memory/wiki/x.md"}, R, 2),
    ("Bash", {"command": "echo 'unclosed > work/app/org/memory/wiki/x.md"}, R, 2),
    ("Bash", {"command": "echo 'unclosed > IN" + "DEX.md"}, R + "/work/app/org/memory", 2),
    ("Bash", {"command": "echo 'unclosed > src/memory/wiki/x.md"}, R + "/work/app", 0),
    ("Bash", {"command": "cat <<'EOF' > /tmp/x\nrm " + P + "\nEOF"}, R, 2),
]
bad = 0
for tool, inp, cwd, exp in cases:
    r = subprocess.run(["python3", G], input=json.dumps({"tool_name": tool, "tool_input": inp, "cwd": cwd}),
                       capture_output=True, text=True)
    if r.returncode != exp:
        bad += 1
        print("BAD", r.returncode, exp, repr(inp)[:120])
print("cases", len(cases), "bad", bad)
sys.exit(1 if bad else 0)
