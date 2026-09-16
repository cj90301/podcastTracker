# Scheduled Delivery Validation

This checklist validates the local Windows delivery flow for the Daily KOL Consensus Radar and the Monday/Thursday Topic Heat and Consensus Report.

## Current Validation Status

As of 2026-09-14, registration scripts and delivery workflows are implemented. PR #92 adds administrator-only abnormal-result routing and an explicit stored-Digest resend command; it is pending merge. Daily workflows for 2026-09-07 through 2026-09-10 completed on 2026-09-11 with Turso selected, local CUDA transcription, analysis persistence, and email delivery steps recorded in the run logs. These were same-day manual catch-up runs, not scheduled executions, so they do not count toward the seven-day gate.

Both default Windows tasks, `Podcast Finance Digest Daily Radar` and `Podcast Finance Digest Synthesis Reports`, were queried by exact name and were not found. The seven-day validation has therefore not started. SQLite-selected tests passed (143 tests, one deprecation warning). A fresh dedicated Turso `--check-database` was not run during this documentation audit; run it as a preflight before task registration.

## Preflight Checks

Confirm the intended database backend before delivery. The CLI loads the repository `.env`; existing process environment variables take precedence. Keep credentials out of screenshots and validation records.

The read-only database connection/schema check is:

```powershell
.\.venv\Scripts\python.exe .\src\podcast_digest.py --check-database
```

This checks the selected backend; it does not initialize or migrate a missing schema. Completed Turso workflows are operational evidence, but this dedicated connection/schema check should still be recorded separately from mocked/local tests.

Inspect the default task names and their latest results without running them:

```powershell
$podcastTaskNames = @('Podcast Finance Digest Daily Radar', 'Podcast Finance Digest Synthesis Reports')
foreach ($podcastTaskName in $podcastTaskNames) {
    Get-ScheduledTask -TaskName $podcastTaskName -ErrorAction Continue | Select-Object TaskName, State
    Get-ScheduledTaskInfo -TaskName $podcastTaskName -ErrorAction Continue | Select-Object LastRunTime, LastTaskResult, NextRunTime
}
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

Scheduled synthesis dry-run:

```powershell
.\.venv\Scripts\python.exe .\src\podcast_digest.py --generate-synthesis scheduled --dry-run --send-email
```

Expected behavior:

- Computes the Monday or Thursday reporting period.
- Prints report type, period, generated timestamp, input analysis count, whether a recipient is configured, and email subject preview.
- Does not call OpenAI.
- Does not call SMTP.
- Does not write a synthesis report to the selected analysis database. Reads existing analyses; Turso mode requires a live connection even during this dry-run.
- Writes only a run log under `data/logs/`.

For off-day testing, pass an explicit Monday or Thursday timestamp:

```powershell
.\.venv\Scripts\python.exe .\src\podcast_digest.py --generate-synthesis scheduled --dry-run --send-email --synthesis-generated-at "2026-06-22T08:00:00+08:00"
```

## Register Scheduled Tasks

Register both production tasks:

```powershell
.\scripts\Register-PodcastDigestTask.ps1
```

This creates separate tasks:

- `Podcast Finance Digest Daily Radar`: runs daily at 00:00 with `--date yesterday --send-email`.
- `Podcast Finance Digest Synthesis Reports`: runs Monday and Thursday at 08:00 with `--generate-synthesis scheduled --send-email`.

Register only one path when needed:

```powershell
.\scripts\Register-PodcastDigestTask.ps1 -Mode Daily
.\scripts\Register-PodcastDigestTask.ps1 -Mode Synthesis
```

Customize times:

```powershell
.\scripts\Register-PodcastDigestTask.ps1 -DailyTime "00:00" -SynthesisTime "08:00"
```

## Manual Production Commands

Daily radar delivery:

```powershell
.\.venv\Scripts\python.exe .\src\podcast_digest.py --date yesterday --send-email
```

Scheduled synthesis delivery:

```powershell
.\.venv\Scripts\python.exe .\src\podcast_digest.py --generate-synthesis scheduled --send-email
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

Scheduled synthesis logs include:

```text
run_type=scheduled_synthesis
```

Important statuses to check:

- `daily digest run started`
- `daily radar email delivery failed`
- `scheduled synthesis run started`
- `scheduled synthesis report generated | status=completed`
- `scheduled synthesis report generated | status=empty`
- `scheduled synthesis report generated | status=failed`
- `scheduled synthesis email delivery failed`
- `scheduled synthesis email delivered`

## Seven-Day Validation Checklist

Record one line per calendar day for seven consecutive days.

Do not enter the 2026-09-07 through 2026-09-10 manual catch-up runs in this table. Start Day 1 only after PR #92 is merged, its required administrator setting is configured, and the scheduled tasks are registered.

| Date | Daily email received | Daily status | Monday report | Thursday report | Delivery metadata correct | Log checked | Notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Day 1 |  | normal / empty / partial failure | n/a / received | n/a / received |  |  |  |
| Day 2 |  | normal / empty / partial failure | n/a / received | n/a / received |  |  |  |
| Day 3 |  | normal / empty / partial failure | n/a / received | n/a / received |  |  |  |
| Day 4 |  | normal / empty / partial failure | n/a / received | n/a / received |  |  |  |
| Day 5 |  | normal / empty / partial failure | n/a / received | n/a / received |  |  |  |
| Day 6 |  | normal / empty / partial failure | n/a / received | n/a / received |  |  |  |
| Day 7 |  | normal / empty / partial failure | n/a / received | n/a / received |  |  |  |

Stage 3 is complete only if all of these are true:

- A daily notification is received every day: normal results by subscribers; empty, zero-success, and final-transcription-failure results by the administrator only.
- Monday report is received on Monday.
- Thursday report is received on Thursday.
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
