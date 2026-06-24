# Issue 45 Baseline Verification

Date: 2026-06-24
Branch: `codex/issue-45-baseline-verify`

## Summary

The latest master baseline is healthy for the automated test suite. The current pytest suite passes, including SQLite analysis storage, mention extraction, synthesis periods, synthesis reports, and local web viewer tests.

## Commands Run

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Result: `56 passed, 1 warning`.

Warning: FastAPI/Starlette test client dependency warning about `httpx` / `httpx2`.

```powershell
.\.venv\Scripts\python.exe .\src\podcast_digest.py --help
```

Result: passed.

```powershell
.\.venv\Scripts\python.exe .\src\podcast_digest.py --check-ffmpeg
```

Result: passed. ffmpeg was discovered through `imageio_ffmpeg`.

```powershell
.\.venv\Scripts\python.exe .\src\podcast_digest.py --config <temp disabled-source config> --dry-run
```

Result: passed with escalated filesystem access. The run wrote digest, cost, and log artifacts under `data/`.

```powershell
.\.venv\Scripts\python.exe .\src\podcast_digest.py --config <temp disabled-source config> --dry-run --send-email
```

Result: passed with escalated filesystem access. No SMTP send was observed.

## Follow-Up TODOs

- `--dry-run` writes runtime digest/cost/log artifacts. This is currently expected by the implementation, but should be explicit in docs because `--dry-run` only guarantees no state update and no external send.
- A source configured with `enabled=false` was still fetched during the disabled-source smoke check. Confirm intended behavior; if disabled sources should be skipped, file/fix a follow-up.
- `--dry-run --send-email` did not print a distinct recipient/subject/body preview in the observed smoke output. This is already part of the Stage 1.8 / daily email acceptance criteria and should be handled before delivery validation.
- JSON configs written with a UTF-8 BOM fail to load. Project config files should be saved as UTF-8 without BOM, or the loader should explicitly accept `utf-8-sig`.
