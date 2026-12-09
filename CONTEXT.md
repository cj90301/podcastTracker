# Podcast Digest

This context describes a personal podcast finance-analysis system. It distinguishes raw podcast episodes, per-episode analysis artifacts, and daily delivery summaries.

## Language

**Episode Analysis**:
An analysis artifact produced for one podcast episode only after successful transcription. RSS descriptions are episode metadata and must not be used as analysis source material. This is the primary source material for the daily radar and local web viewer.
_Avoid_: Summary, digest item, analysis result

**Analysis Created At**:
The time when an episode analysis artifact is successfully produced and becomes available to reporting workflows.
_Avoid_: Episode date, digest date, emailed at

**Podcast Source**:
A configured RSS feed that supplies podcast episodes for processing.
_Avoid_: Source, feed

**Daily Digest**:
A daily delivery artifact from 財經Podcast追蹤器. The model synthesizes successful Episode Analyses; empty days and model failures use local rendering. The default daily schedule runs at 03:00 for the previous local day.
_Avoid_: Daily synthesis, daily report

**Canonical Company**:
The primary company identity used to group company mentions that refer to the same business. Stock tickers, abbreviations, English names, and alternate Chinese names are aliases or metadata, not the canonical identity.
_Avoid_: Ticker, stock code

**Source Reference**:
A traceable reference from a radar item back to the episode analysis that supports it. A source reference includes the podcast source, episode title, episode link, analysis created at, and optionally an evidence snippet.
_Avoid_: Source

**Traceable**:
Able to navigate from a radar item back to the supporting episode analysis and podcast episode.
_Avoid_: Cited

**Evidence-Backed**:
Supported by a snippet or short excerpt from the episode analysis, in addition to a source reference.
_Avoid_: Traceable

**Analysis Store**:
The backend-neutral database boundary for episodes, successful analyses, daily digests, and deliveries. SQLite is the default local development backend; Turso is the intended production backend under ADR 0003. File artifacts are exports and recovery inputs. Selecting Turso does not require a local SQLite file.
_Avoid_: State file, artifact directory

**KOL Radar Signal**:
Structured information extracted from one Episode Analysis and stored in `metadata_json.kol_radar_signals`: topics, companies, industries, macro keywords, and topic stance. Signals support daily radar and topic/company/source browsing.
_Avoid_: Consensus, report mention (when referring to a single episode's raw signal)

**Successful Analysis / Episode Deduplication**:
An existing successful transcript-based Episode Analysis in the selected Analysis Store determines whether an episode needs analysis again. Daily runs can reuse stored analysis text; latest-only runs can skip the episode. Force mode requests reprocessing and can incur new costs. Analysis success does not imply email delivery.
_Avoid_: Delivered episode, processed state (as the analysis deduplication authority)

**Delivery Status**:
Whether a delivery artifact was requested for email, is pending, failed, or was delivered. Daily Digest delivery is tracked separately for the `subscriber` and `administrator` audiences in the Analysis Store; only SMTP success permits an audience to become `delivered`. The legacy Daily Digest `email_status` remains a summary field for the viewer.
_Avoid_: Analysis success, report completion

**Daily Digest Delivery Audience**:
The recipient class selected for one Daily Digest run. Normal runs with at least one successful Episode Analysis and no final transcription failure use the configured subscriber recipient and Bcc. No-episode, zero-success, and final-transcription-failure runs use only `ADMINISTRATOR_EMAIL`; subscriber headers and SMTP envelope recipients must be excluded. The actual administrator address is never persisted or logged.
_Avoid_: Recipient address, delivery status

**Manual Digest Resend**:
An explicit subscriber delivery of an already stored Daily Digest using `--resend-digest YYYY-MM-DD --send-email`. It does not fetch RSS, transcribe audio, or call OpenAI. It refuses missing or unsafe artifacts and uses an atomic delivery claim to prevent concurrent duplicate sends.
_Avoid_: Force reprocessing, automatic retry

**Episode Retry Queue**:
Persistent `state.json.failed_episodes` records for failed episodes, with attempt counts, backoff and manual-confirmation status. Eligible failures can be retried across dates; a successful stored analysis removes the corresponding retry record. Queue changes can be saved before email delivery.
_Avoid_: Delivery retry queue

**Processed Delivery Record**:
A `state.json.processed` entry with summary source, digest date and successful delivery metadata, written for newly analysed episodes after SMTP succeeds. This is separate from the Analysis Store's deduplication decision and is not a complete ledger of every reused analysis delivery.
_Avoid_: Analysis database

## Current Operational Boundary

Daily RSS dry-run writes a run log but neither analyses nor delivers.

The daily existing-digest shortcut can still skip an undelivered digest when no episodes are pending and no processing errors exist. Manual Digest Resend is the explicit recovery path and has mocked SMTP/SQLite/Turso-compatible tests; scheduled production receipt remains a separate validation gate. See [PROJECT_STATUS.md](PROJECT_STATUS.md) for current evidence and [ADR 0003](docs/adr/0003-turso-production-analysis-store.md) for the database decision.
