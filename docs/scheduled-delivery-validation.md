# Scheduled Delivery Validation

Use this checklist to verify daily KOL Consensus Radar delivery from Windows Task Scheduler. Manual catch-up runs do not count toward the seven-day acceptance period.

## Preflight Checks

Confirm the intended database backend before delivery. The CLI loads the repository `.env`; existing process environment variables take precedence. Keep credentials out of screenshots and validation records.

The read-only database connection/schema check is:

```powershell
.\.venv\Scripts\python.exe .\src\podcast_digest.py --check-database
```

This checks the selected backend; it does not initialize or migrate a missing schema. Completed Turso workflows are operational evidence, but this dedicated connection/schema check should still be recorded separately from mocked/local tests.

Inspect the default task names and their latest results without running them:

```powershell
$podcastTaskName = 'Podcast Finance Digest Daily Radar'
Get-ScheduledTask -TaskName $podcastTaskName | Select-Object TaskName, State
Get-ScheduledTaskInfo -TaskName $podcastTaskName | Select-Object LastRunTime, LastTaskResult, NextRunTime
```

Use the actual names if registration used custom names. Verify the action's Python path, arguments, working directory and triggers against the registration script. A successful scheduler exit code alone does not prove email delivery; inspect logs and the Daily Digest email status as well.

## Dry-Run Commands

Daily radar RSS dry-run:

```powershell
.\.venv\Scripts\python.exe .\src\podcast_digest.py --dry-run --send-email
```

Expected behavior:

- Fetches each configured podcast RSS feed.
- Prints matching episodes for the target date range.
- Does not download audio, transcribe, call OpenAI, call SMTP, or update `data/state.json`.
- Does not write to the selected analysis database or the retry queue.
- Writes only the run log artifact for inspection.

## Register the Daily Task

Register the task from the repository root:

```powershell
.\scripts\Register-PodcastDigestTask.ps1
```

The task runs daily at 00:00 with --date yesterday --send-email. Use -DailyTime to change the time. If upgrading a machine that registered Podcast Finance Digest Synthesis Reports, disable that legacy task in Windows Task Scheduler.

## Manual Production Commands

Daily radar delivery:

```powershell
.\.venv\Scripts\python.exe .\src\podcast_digest.py --date yesterday --send-email
```

## Logs To Inspect

Run logs are written to:

```text
data\logs\
```

Daily radar logs include:

```text
run_type=daily_radar
```

Important statuses to check:

- `daily digest run started`
- `daily radar email delivery failed`

## Seven-Day Validation Checklist

Record one line per calendar day for seven consecutive days.

Do not enter the 2026-09-07 through 2026-09-10 manual catch-up runs in this table. Start Day 1 only after the administrator address is configured and the daily task is registered.

| Date | Daily email received | Daily status | Delivery metadata correct | Log checked | Notes |
| --- | --- | --- | --- | --- | --- |
| Day 1 |  | normal / empty / partial failure |  |  |  |
| Day 2 |  | normal / empty / partial failure |  |  |  |
| Day 3 |  | normal / empty / partial failure |  |  |  |
| Day 4 |  | normal / empty / partial failure |  |  |  |
| Day 5 |  | normal / empty / partial failure |  |  |  |
| Day 6 |  | normal / empty / partial failure |  |  |  |
| Day 7 |  | normal / empty / partial failure |  |  |  |

Stage 3 is complete only if all of these are true:

- A daily notification is received every day: normal results by subscribers; empty, zero-success, and final-transcription-failure results by the administrator only.
- Partial source or episode failures appear in email and logs without blocking successful items.
- Daily Digest is marked `delivered` only after SMTP succeeds; SMTP failure is recorded as `failed`.
- `processed` entries for newly analysed episodes receive successful delivery metadata only after SMTP succeeds. `failed_episodes` retry records may be written or cleared before SMTP; those writes are not evidence of delivery.
- Successful analyses are stored before email delivery and prevent repeated transcription; verify database deduplication separately from email receipt.
- Logs clearly identify the run type and status.
- No API keys, SMTP passwords, tokens, `.env` contents, or credentials are copied into logs, docs, issue comments, or emails.

## Existing Digest and Delivery Recovery

The daily flow still skips output when there are no pending episodes, no processing errors, and a Daily Digest already exists for the date. Do not use an ordinary rerun as delivery recovery.

After confirming that the stored Digest has successful analyses and no unresolved transcription failure, use:

```powershell
.\.venv\Scripts\python.exe .\src\podcast_digest.py --resend-digest YYYY-MM-DD --send-email
```

This command does not fetch RSS, transcribe, or call OpenAI. It adds `[補寄]`, uses the configured subscriber recipient/Bcc, and refuses an already completed or in-progress subscriber delivery. `--force` remains a reprocessing command and can incur model costs.

`--send-email` enables empty-day output, subject to the existing-digest shortcut; empty-day output is sent only to `ADMINISTRATOR_EMAIL`. `SEND_EMPTY_EMAIL=true` also enables empty-day output but does not itself authorize SMTP delivery. Keep the seven-day table blank until actual observations are available.
