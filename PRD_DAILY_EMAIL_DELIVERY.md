# PRD: Daily Podcast Digest Email Delivery

Issue label: `ready-for-agent`

## Problem Statement

使用者希望這個工具的主要成功標準不是只產生本機 digest，而是每天自動寄出一封 Podcast 財經摘要 email。現在專案已能處理 RSS、音檔、摘要、成本與可選寄信，但每日交付流程仍缺少可靠的空摘要 email、部分失敗報告、delivery-aware state、dry-run email preview、log、fallback 與 7 天穩定驗收。

## Solution

建立一條以每日 email 為核心的交付流程。系統每天檢查追蹤頻道，無論是否有新集數都寄出純文字 Markdown email。email 開頭提供 5 行以內總覽，內容分為成功摘要、無新集數、失敗需人工確認。成功摘要必須依 episode 分段呈現，每集各自執行分析 prompt 並產生自己的摘要內容；每日 digest/email 只負責組裝各集結果，不再對多集內容做二次跨集整合。成功寄信後才更新 state；寄信失敗則保留待下次重試。NotebookLM 精簡稿與 HTML email 美化不阻塞主線。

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
18. As a podcast digest user, I want transcription failures to fall back to RSS description when possible, so that I still receive useful context.
19. As a podcast digest user, I want fallback summaries clearly labeled, so that I know they are weaker than transcript-based summaries.
20. As a podcast digest user, I want episodes with neither transcript nor description to appear in the failure section, so that they can be checked manually.
21. As a podcast digest user, I want email failure to prevent state updates, so that missed summaries can be retried.
22. As a podcast digest user, I want successful delivery recorded in state, so that processed episodes are not repeated unnecessarily.
23. As a podcast digest user, I want state to record summary source, email time, digest date, and delivery status, so that state reflects delivery rather than only processing.
24. As a podcast digest user, I want force mode to upgrade fallback summaries to full transcript summaries, so that weak summaries can be corrected later.
25. As a podcast digest user, I want dry-run email preview, so that I can inspect recipient, subject, and body without sending.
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
- Email failure prevents state updates.
- State represents delivered work and records summary source, email timestamp, digest date, and delivery status.
- Full transcript summaries use `summary_source=transcript`.
- RSS-description fallback summaries use `summary_source=description_fallback`.
- Fully failed episodes are not written to state.
- Force mode may reprocess delivered episodes and upgrade fallback summaries to transcript summaries.
- Dry-run with send-email enabled previews email details only.
- Cost and episode warning thresholds are warnings only, not processing limits.
- RSS description fallback is allowed when audio is missing or transcription fails.
- Config validation is a gate before source expansion.
- NotebookLM output and HTML email are nice-to-have.
- Audio cleanup is manual-first, with dry-run and confirm semantics, and should not delete transcripts, digests, cost reports, or state.

## Testing Decisions

Tests should verify external behavior through the highest practical seam: CLI execution, generated email body, state file output, cost JSON output, logs, and config validation. Tests should avoid asserting implementation details such as internal helper call order unless needed to protect delivery semantics.

- CLI dry-run seam: verify dry-run does not write state.
- CLI dry-run email seam: verify recipient, subject, and body preview without SMTP calls or state writes.
- Email renderer seam: verify normal, empty, partial failure, warning threshold, and fallback email sections.
- Episode summary seam: verify multiple pending episodes are summarized independently and remain separate in the daily digest.
- State persistence seam: verify state updates only after successful email delivery.
- Fallback seam: verify transcript, description fallback, and total failure behavior.
- Config validation seam: verify invalid RSS source definitions fail with actionable errors.
- Cost report seam: verify total and per-episode costs are available for email while detailed fields remain in JSON.
- Scheduler seam: verify the registered task uses the correct working directory, Python path, and environment.

There is no formal test suite yet; new tests should use pytest-style naming and focus first on non-network seams with mocks for RSS, OpenAI, and SMTP.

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

Target issue label is `ready-for-agent`. Publishing to GitHub could not be completed in this environment because the GitHub CLI is not installed and no issue-creation tool is available in the active session.
