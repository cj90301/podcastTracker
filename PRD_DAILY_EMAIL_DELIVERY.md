# PRD: Daily Podcast Digest Email Delivery

Historical target issue label: `ready-for-agent`; related GitHub issue status was reviewed on 2026-09-11.

## Revision Status — 2026-09-11

This PRD retains the original delivery goal and story numbers. The current contract supersedes RSS-description fallback, email-body dry-run preview, and state-file-based analysis deduplication. Core implementation, SQLite tests, and Turso-backed manual daily runs exist; resend recovery and seven-day scheduled delivery remain unverified. See [PROJECT_STATUS.md](PROJECT_STATUS.md).

| Original requirement | Current contract |
| --- | --- |
| Stories 18–20: RSS fallback | Successful transcript required; description is metadata only. Failed episodes enter retry/manual confirmation. |
| Stories 21–23: state and deduplication | Analysis Store success determines deduplication; delivery metadata is recorded only after SMTP success. Retry state may change earlier. |
| Story 24: upgrade fallback | Force requests reprocessing after a transcript becomes available; no new fallback analyses are allowed. |
| Story 25: email dry-run preview | Daily dry-run is RSS-only; no digest body or recipient preview. |

Known gap: an existing Daily Digest can cause a run with no pending episodes and no processing errors to skip output regardless of email status. Retrying after SMTP failure or after a non-email run does not guarantee a resend. This gap does not relax the delivery-assurance goal.

## Problem Statement

使用者希望這個工具的主要成功標準不是只產生本機 digest，而是每天自動寄出一封 Podcast 財經摘要 email。原始立案時，每日交付尚缺空日報告、部分失敗處理、交付狀態、日誌與持續驗收。如今主要流程已實作；RSS fallback 與 Email body dry-run preview 已被取代，補寄恢復與 7 天驗收仍未完成。

## Solution

建立一條以每日 email 為核心的交付流程。系統每天檢查追蹤頻道，無論是否有新集數都寄出純文字 Markdown email。email 開頭提供 5 行以內總覽，內容分為成功摘要、無新集數、失敗需人工確認。成功摘要必須依 episode 分段呈現，每集各自執行分析 prompt 並產生自己的摘要內容；每日 digest/email 只負責組裝各集結果，不再對多集內容做二次跨集整合。分析先存入 Analysis Store；成功寄信後才標記成功交付，retry queue 可提前更新。寄信失敗應可補寄是驗收目標，目前既有 digest 的跳過條件仍會阻礙恢復。NotebookLM 精簡稿與 HTML email 美化不阻塞主線。

## User Stories

1. As a podcast digest user, I want to receive an email every day, so that I know the automation ran.
2. As a podcast digest user, I want an email even when there are no new episodes, so that I can manually confirm all sources were checked.
3. As a podcast digest user, I want the email to list all checked sources, so that I know which feeds were included.
4. As a podcast digest user, I want successful episode summaries in the email, so that I can read the day’s key financial notes quickly.
5. As a podcast digest user, I want each episode summary to include the original episode link, so that I can verify the source.
6. As a podcast digest user, I want each episode to be analyzed independently, so that topics, companies, and opinions from different episodes are not mixed together.
7. As a podcast digest user, I want feeds with no new episodes listed separately, so that empty days are not ambiguous.
8. As a podcast digest user, I want RSS or episode failures listed separately, so that I know what needs manual attention.
9. As a podcast digest user, I want partial failures to still produce an email, so that one broken feed does not hide successful summaries.
10. As a podcast digest user, I want a short email overview, so that I can understand the day’s status on mobile.
11. As a podcast digest user, I want the overview to include successful summary count, no-new-source count, failure count, estimated cost, and status, so that I can assess the run at a glance.
12. As a podcast digest user, I want the email to be plain-text Markdown, so that it is stable and easy to read across clients.
13. As a podcast digest user, I do not want attachments, so that email delivery remains simple and reliable.
14. As a podcast digest user, I want total estimated cost and per-episode cost subtotal, so that I can monitor spend without reading token details.
15. As a podcast digest user, I want detailed cost data kept outside the email, so that the message stays readable.
16. As a podcast digest user, I want cost and episode-count warning thresholds, so that unusual days are visible without blocking processing.
17. As a podcast digest user, I do not want a hard episode limit, so that all available new episodes can be processed.
18. **Historical wording — superseded by the revision table above.** As a podcast digest user, I want transcription failures to fall back to RSS description when possible, so that I still receive useful context.
19. **Historical wording — superseded by the revision table above.** As a podcast digest user, I want fallback summaries clearly labeled, so that I know they are weaker than transcript-based summaries.
20. **Historical wording — superseded by the revision table above.** As a podcast digest user, I want episodes with neither transcript nor description to appear in the failure section, so that they can be checked manually.
21. **Historical wording — superseded by the revision table above.** As a podcast digest user, I want email failure to prevent state updates, so that missed summaries can be retried.
22. **Historical wording — superseded by the revision table above.** As a podcast digest user, I want successful delivery recorded in state, so that processed episodes are not repeated unnecessarily.
23. **Historical wording — superseded by the revision table above.** As a podcast digest user, I want state to record summary source, email time, digest date, and delivery status, so that state reflects delivery rather than only processing.
24. **Historical wording — superseded by the revision table above.** As a podcast digest user, I want force mode to upgrade fallback summaries to full transcript summaries, so that weak summaries can be corrected later.
25. **Historical wording — superseded by the revision table above.** As a podcast digest user, I want dry-run email preview, so that I can inspect recipient, subject, and body without sending.
26. As a podcast digest user, I want dry-run to avoid SMTP and state writes, so that tests are safe.
27. As a podcast digest user, I want logs for every run, so that scheduler, feed, API, and email failures can be diagnosed.
28. As a podcast digest user, I want config validation before scaling sources, so that broken configuration fails clearly.
29. As a podcast digest user, I want Windows Task Scheduler to run the workflow, so that the digest is delivered without manual action.
30. As a podcast digest user, I want Stage 3 completion to require 7 consecutive days of email delivery, so that automation is proven stable.
31. As a future user, I want NotebookLM output to remain optional, so that it does not delay reliable email delivery.
32. As a future user, I want HTML email to remain optional, so that visual polish does not complicate the first reliable version.

## Implementation Decisions

- The main delivery contract is daily plain-text Markdown email.
- Email sections are: overview, successful summaries, no-new-episode sources, and failures requiring manual confirmation.
- Successful summaries are episode-scoped: one episode gets one analysis prompt call and one summary section.
- The daily digest/email renderer must not send multiple episode summaries into another model call for cross-episode synthesis.
- Empty-day emails are required and must list all tracked sources.
- Partial-failure emails are required and must preserve successful summaries.
- Email is sent without attachments.
- Email failure prevents successful delivery metadata; it does not prevent analysis persistence or episode retry queue updates.
- `state.json.processed` records delivery metadata for newly analysed episodes. `failed_episodes` holds retry records; Analysis Store success determines episode deduplication.
- Full transcript summaries use `summary_source=transcript`.
- RSS description is metadata only; new analyses require successful transcription.
- Failed episodes must not create successful analyses or successful delivery records; they may create persistent retry records.
- Force mode may reprocess episodes with a transcript and incur additional model costs; it is not a resend-only operation.
- Daily dry-run with send-email enabled ignores delivery: check RSS, list matching episodes, and write a run log only. No analysis database/state writes, audio downloads, OpenAI or SMTP calls.
- Cost and episode warning thresholds are warnings only, not processing limits.
- Missing audio or failed transcription must be reported as a failure, even when an RSS description exists.
- Config validation is a gate before source expansion.
- NotebookLM output and HTML email are nice-to-have.
- Audio cleanup is manual-first, with dry-run and confirm semantics, and should not delete transcripts, digests, cost reports, or state.

## Testing Decisions

Tests should verify external behavior through the highest practical seam: CLI execution, generated email body, state file output, cost JSON output, logs, and config validation. Tests should avoid asserting implementation details such as internal helper call order unless needed to protect delivery semantics.

- CLI dry-run seam: verify dry-run does not write state.
- CLI dry-run email seam: verify the send-email flag is ignored, matching RSS episodes are listed, and no body preview, SMTP, OpenAI, analysis database or state writes occur.
- Email renderer seam: verify normal, empty, partial failure, warning threshold, and transcript-failure email sections.
- Episode summary seam: verify multiple pending episodes are summarized independently and remain separate in the daily digest.
- Persistence seam: verify successful delivery metadata only after SMTP, independent analysis persistence, and retry queue updates before delivery. Verify database success prevents duplicate analysis without implying successful delivery.
- Transcript quality seam: verify missing/failed transcripts never become analyses, even with rich RSS descriptions.
- Config validation seam: verify invalid RSS source definitions fail with actionable errors.
- Cost report seam: verify total and per-episode costs are available for email while detailed fields remain in JSON.
- Scheduler seam: verify the registered task uses the correct working directory, Python path, and environment.

The pytest suite exists. Use SQLite explicitly for local tests and mocks for external services; see [AGENTS.md](AGENTS.md#testing-guidelines). The 2026-09-11 local result was 133 passed with one deprecation warning. Turso-backed manual daily runs provide operational evidence but do not replace resend testing or scheduled-delivery validation. Resolve the existing-digest resend gap before declaring reliability complete.

## Out of Scope

- HTML email design and styling.
- NotebookLM精簡稿 as a blocking requirement.
- Adding 5 to 10 RSS sources before the reliability gate is complete.
- Hard daily episode processing limits.
- Automatic audio cleanup in the daily scheduled job.
- Real email attachment delivery.
- Full OpenAI model benchmarking.

## Further Notes

The PRD assumes the core user value is delivery assurance: the user must receive one daily email unless SMTP itself fails. A day with no new episodes is still a successful delivery if the email lists checked sources. A day with partial feed or episode failures is still a successful delivery if successful work, empty sources, and failures are clearly separated.

Historical publication note: initial issue publication was blocked by tooling at the time. Related GitHub issues were reviewed on 2026-09-11; issue status is tracked separately from this requirements document. Scheduled defaults are daily 00:00 for yesterday and Monday/Thursday 08:00 for synthesis; actual seven-day receipt records belong in [delivery validation](docs/scheduled-delivery-validation.md).
