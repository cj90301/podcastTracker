# Scheduled Delivery Validation

This checklist validates the local Windows delivery flow for the Daily KOL Consensus Radar and the Monday/Thursday Topic Heat and Consensus Report.

## Dry-Run Commands

Daily radar RSS dry-run:

```powershell
.\.venv\Scripts\python.exe .\src\podcast_digest.py --dry-run --send-email
```

Expected behavior:

- Fetches each configured podcast RSS feed.
- Prints matching episodes for the target date range.
- Does not download audio, transcribe, call OpenAI, call SMTP, or update `data/state.json`.
- Does not write Daily Digest delivery state to SQLite.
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
- Does not write a synthesis report to SQLite.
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

| Date | Daily email received | Daily status | Monday report | Thursday report | State updated only after delivery | Log checked | Notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Day 1 |  | normal / empty / partial failure | n/a / received | n/a / received |  |  |  |
| Day 2 |  | normal / empty / partial failure | n/a / received | n/a / received |  |  |  |
| Day 3 |  | normal / empty / partial failure | n/a / received | n/a / received |  |  |  |
| Day 4 |  | normal / empty / partial failure | n/a / received | n/a / received |  |  |  |
| Day 5 |  | normal / empty / partial failure | n/a / received | n/a / received |  |  |  |
| Day 6 |  | normal / empty / partial failure | n/a / received | n/a / received |  |  |  |
| Day 7 |  | normal / empty / partial failure | n/a / received | n/a / received |  |  |  |

Stage 3 is complete only if all of these are true:

- Daily email is received every day, including empty-day reports.
- Monday report is received on Monday.
- Thursday report is received on Thursday.
- Partial source or episode failures appear in email and logs without blocking successful items.
- `data/state.json` is updated only after successful daily email delivery.
- Logs clearly identify the run type and status.
- No API keys, SMTP passwords, tokens, `.env` contents, or credentials are copied into logs, docs, issue comments, or emails.
