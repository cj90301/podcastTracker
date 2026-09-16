# Podcast Digest

This context describes a personal podcast finance-analysis system. It distinguishes raw podcast episodes, per-episode analysis artifacts, daily delivery summaries, and periodic synthesis reports.

## Language

**Episode Analysis**:
An analysis artifact produced for one podcast episode only after successful transcription. RSS descriptions are episode metadata and must not be used as analysis source material. This is the primary source material for synthesis reports and the local web viewer.
_Avoid_: Summary, digest item, analysis result

**Analysis Created At**:
The time when an episode analysis artifact is successfully produced and becomes available to reporting workflows. Synthesis report periods are based on this time, not on episode publication time, download time, or email delivery time.
_Avoid_: Episode date, digest date, emailed at

**Podcast Source**:
A configured RSS feed that supplies podcast episodes for processing.
_Avoid_: Source, feed

**Daily Digest**:
A daily delivery artifact that assembles independent episode analyses, a lightweight KOL Consensus Radar, and run status for the target day. Assembly does not make a second cross-episode model call; periodic synthesis belongs to Synthesis Reports. The default daily schedule runs at 00:00 for the previous local day.
_Avoid_: Daily synthesis, daily report

**Synthesis Report**:
A periodic report that derives common topics, common companies, viewpoint differences, and traceable source references from multiple episode analyses.
_Avoid_: Digest, summary

**Scheduled Synthesis Report**:
A synthesis report produced by a recurring schedule, such as the Monday and Thursday 08:00 reports.
_Avoid_: Weekly digest, daily report

**Ad-Hoc Synthesis Report**:
A synthesis report manually produced for a user-selected period or condition. It is outside the scheduled report series and should not replace a scheduled synthesis report unless regeneration is explicitly requested.
_Avoid_: Regenerated report, manual digest

**Topic Mention**:
A topic identified in one episode analysis, with enough source context to trace it back to that episode analysis.
_Avoid_: Topic

**Company Mention**:
A company identified in one episode analysis, with enough source context to trace it back to that episode analysis. Company mentions may be normalized to a canonical company.
_Avoid_: Company

**Canonical Company**:
The primary company identity used to group company mentions that refer to the same business. Stock tickers, abbreviations, English names, and alternate Chinese names are aliases or metadata, not the canonical identity.
_Avoid_: Ticker, stock code

**Common Topic**:
A topic that is mentioned by at least two episodes within a synthesis report period.
_Avoid_: Topic, theme

**Common Company**:
A canonical company that is mentioned by at least two episodes within a synthesis report period.
_Avoid_: Company, ticker

**Cross-Source Signal**:
A common topic or common company mentioned by multiple podcast sources within the same synthesis report period. It indicates attention across sources, not merely repeated coverage by one podcast source.
_Avoid_: Popular topic, trending company

**Source Reference**:
A traceable reference from a synthesis report item back to the episode analysis that supports it. A source reference includes the podcast source, episode title, episode link, analysis created at, and optionally an evidence snippet.
_Avoid_: Source

**Traceable**:
Able to navigate from a synthesis report item back to the supporting episode analysis and podcast episode.
_Avoid_: Cited

**Evidence-Backed**:
Supported by a snippet or short excerpt from the episode analysis, in addition to a source reference.
_Avoid_: Traceable

**Analysis Store**:
The backend-neutral database boundary for episodes, successful analyses, daily digests, synthesis reports, mentions, and source references. SQLite is the default local development backend; Turso is the intended production backend under ADR 0003. File artifacts are exports and recovery inputs. Selecting Turso does not require a local SQLite file.
_Avoid_: State file, artifact directory

**KOL Radar Signal**:
Structured information extracted from one Episode Analysis and stored in `metadata_json.kol_radar_signals`: topics, companies, industries, macro keywords, and topic stance. Signals support daily radar and topic/company/source browsing. Report-level mention records link synthesis items to supporting analyses; they are not the entire per-episode signal set.
_Avoid_: Consensus, report mention (when referring to a single episode's raw signal)

**Successful Analysis / Episode Deduplication**:
An existing successful transcript-based Episode Analysis in the selected Analysis Store determines whether an episode needs analysis again. Daily runs can reuse stored analysis text; latest-only runs can skip the episode. Force mode requests reprocessing and can incur new costs. Analysis success does not imply email delivery.
_Avoid_: Delivered episode, processed state (as the analysis deduplication authority)

**Delivery Status**:
Whether a delivery artifact was requested for email, is pending, failed, or was delivered. Daily Digest delivery is tracked separately for the `subscriber` and `administrator` audiences in the Analysis Store; only SMTP success permits an audience to become `delivered`. The legacy Daily Digest `email_status` remains a summary field for the viewer. Synthesis generation status (`completed`, `empty`, `failed`) is separate from its email metadata. A saved report is not proof of receipt.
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

Daily RSS dry-run writes a run log but neither analyses nor delivers. Synthesis dry-run reads the selected store without generating a report or sending email; Turso reads still require connectivity.

The daily existing-digest shortcut can still skip an undelivered digest when no episodes are pending and no processing errors exist. Manual Digest Resend is the explicit recovery path and has mocked SMTP/SQLite/Turso-compatible tests; scheduled production receipt remains a separate validation gate. See [PROJECT_STATUS.md](PROJECT_STATUS.md) for current evidence and [ADR 0003](docs/adr/0003-turso-production-analysis-store.md) for the database decision.
