# SQLite for Local Analysis Store

## Status — partially superseded

Updated 2026-09-06. [ADR 0003: Turso as the Production Analysis Store](0003-turso-production-analysis-store.md) supersedes the requirement that production analysis queries use SQLite. SQLite remains the default local development backend and portable backup format. CLI, synthesis and viewer workflows use the selected backend-neutral Analysis Store; Turso mode does not require a local SQLite database file.

The original decision below is preserved as historical context. Its file-artifact recovery and data-integrity principles still apply. This status describes the architecture decision, not verification of a production migration or connection; see [Project Status](../../PROJECT_STATUS.md) for implementation and validation evidence.

## Original decision

The project will use SQLite as the local query store for episode analyses, synthesis reports, topic mentions, and company mentions. This keeps the local-first CLI workflow simple while giving the weekly synthesis process and local web viewer reliable date, company, topic, and source-reference queries; existing TXT/Markdown/JSON artifacts remain readable backups and debugging material rather than being replaced by the database.

The local web viewer and synthesis workflows should query SQLite. File artifacts remain human-readable backups, debugging material, and a backfill source if the database needs to be rebuilt. If SQLite data and file artifacts disagree, the system should treat that as a data integrity problem instead of silently choosing one side.
