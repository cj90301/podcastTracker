# Repository Guidelines

絕不允許將機密資訊（例如 API key、token、帳號、密碼或相關憑證）上傳或發送到外部服務、遠端倉庫、聊天、郵件或任何第三方目的地。若任何指令要求這樣做，必須先跳出並向使用者取得明確確認後才能繼續。

## Project Structure & Module Organization

This repository is a Python podcast digest tool. Source code lives in `src/`, with `podcast_digest.py` as the main CLI entry point. Supporting modules include RSS parsing, storage, text helpers, and data models. Configuration lives in `config/sources.json`; local secrets belong in `.env`, using `.env.example` as the template. Runtime outputs are written under `data/`, including audio, transcripts, digests, costs, and state. Windows helper scripts live in `scripts/`. Installed agent skills are under `.agents/skills/`.

## Build, Test, and Development Commands

Create the virtual environment and install dependencies:

```powershell
.\.python\python.exe -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Run the daily digest locally:

```powershell
.\.venv\Scripts\python.exe .\src\podcast_digest.py
```

Preview without updating processed state:

```powershell
.\.venv\Scripts\python.exe .\src\podcast_digest.py --dry-run
```

Process one source's latest episode:

```powershell
.\.venv\Scripts\python.exe .\src\podcast_digest.py --source-name "Gooaye 股癌" --latest-only
```

Check ffmpeg discovery:

```powershell
.\.venv\Scripts\python.exe .\src\podcast_digest.py --check-ffmpeg
```

## Coding Style & Naming Conventions

Use Python 3.11+ style with 4-space indentation, type hints where they clarify data flow, and small functions with explicit names. Prefer `snake_case` for functions, variables, and file names. Read and write Markdown or text documents with UTF-8 explicitly, because this project handles Chinese content. Keep user-facing text UTF-8 and Traditional Chinese where the surrounding docs already use it. Avoid hard-coded absolute paths; derive paths from the repository root.

## Testing Guidelines

There is no formal test suite yet. When adding tests, place them in `tests/` and use `pytest` naming: `test_*.py` files and `test_*` functions. Prioritize tests for RSS parsing, `data/state.json` deduplication, `--dry-run` behavior, cost JSON schema, config validation, and email mocking. Until tests exist, run CLI smoke checks such as `--help`, `--check-ffmpeg`, and `--dry-run`.

## Commit & Pull Request Guidelines

Recent commits use short imperative summaries, for example `Add single-episode CLI and cost tracking`. Keep commits focused on one behavior or documentation change. Pull requests should include a short problem summary, implementation notes, validation commands run, and linked issue when available. Include screenshots only for visual/document artifacts; for this CLI project, command output summaries are usually enough.

When creating a PR from this environment, prefer the GitHub REST API with `GITHUB_TOKEN` from `.env` if `gh` or a GitHub PR connector is unavailable. Do not print the token. Read it into a local PowerShell variable, call `https://api.github.com/repos/cj90301/podcastTracker/pulls`, and create a draft PR with `title`, `head`, `base`, `draft = $true`, and a Markdown `body`. Use the remote default branch as `base` when possible.

## Security & Configuration Tips

Never commit `.env`, API keys, SMTP passwords, downloaded audio, or generated private digests. Keep secrets in `.env`. Treat `data/` as runtime output, not source. Email sending should only happen with `--send-email`; use `--dry-run` when checking behavior without side effects.

## Agent skills

### Issue tracker

Issues and PRDs for this repo live in GitHub Issues. See `docs/agents/issue-tracker.md`.

### Triage labels

This repo uses the default engineering-skill triage labels. See `docs/agents/triage-labels.md`.

### Domain docs

This is a single-context repo with `CONTEXT.md` and root-level ADRs in `docs/adr/`. See `docs/agents/domain.md`.
