# Engine tests

Run all engine tests with Python stdlib only:

```bash
for t in brain/tests/*_tests.py; do python3 "$t" || break; done
```

All tests run in temporary folders with a fake `HOME`, make no network calls, and never touch the real `~/.claude`, `~/.gemini`, or `launchd`.
