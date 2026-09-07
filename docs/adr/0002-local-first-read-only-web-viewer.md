# Local-First Read-Only Web Viewer

## Status — partially superseded

Updated 2026-09-06. [ADR 0003: Turso as the Production Analysis Store](0003-turso-production-analysis-store.md) supersedes the SQLite-only production data-source requirement. The viewer uses the selected Analysis Store: SQLite for local development, or Turso as the intended production backend.

The local, read-only interface remains in scope. Selecting Turso means analysis data is read from a remote database; the original statement that data stays on the user's machine applies only to local SQLite use. Turso does not imply a publicly deployed website, authentication, or editing features. The default viewer binds to `127.0.0.1`.

The original decision below is preserved as historical context. See [Local Web Viewer](../local-web-viewer.md) for backend selection and startup instructions, and [Project Status](../../PROJECT_STATUS.md) for validation evidence.

## Original decision

The first web interface will be a local-first, read-only viewer backed by SQLite. This keeps private podcast analyses and personal reading workflows on the user's machine, avoids authentication and deployment work in the first version, and still leaves a path to expose the same app publicly later once the report and source-reference model is stable.

