# Engine tests

Run all engine tests (Python stdlib only; the `/release-check` and
memory-push tests also need `gitleaks` on `PATH`):

```bash
for t in brain/tests/*_tests.py; do python3 "$t" || break; done
```

All tests run in temporary folders with a fake `HOME`, make no network calls, and never touch the real `~/.claude`, `~/.gemini`, or `launchd`.
