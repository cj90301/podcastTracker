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
A daily delivery artifact that assembles episode analyses and run status for that day. It is not a cross-episode synthesis.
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
