# Turso as the Production Analysis Store

Turso is the intended sole writable production database for Episodes, Episode
Analyses, Daily Digests, and their delivery records. Synthesis Reports were retired in PR #93.
SQLite remains the deterministic local development backend and the portable
backup format.

The selected backend is controlled by `DATABASE_BACKEND`, which defaults to
`sqlite`. Selecting `turso` requires `TURSO_DATABASE_URL` and
`TURSO_AUTH_TOKEN`. Production workflows and the read-only Web Viewer use the
same backend-neutral store and must not depend on `data/podcast_tracker.db`
existing when Turso is selected.

File artifacts remain human-readable exports and recovery inputs. They do not
replace a successful database transaction. A Daily Digest is not marked as
delivered until SMTP accepts all recipients for that delivery. Partial acceptance requires manual reconciliation.

This decision supersedes ADR 0001 and ADR 0002 wherever those documents require
SQLite as the production query store. Their local-first and read-only viewer
constraints remain valid for local development.
