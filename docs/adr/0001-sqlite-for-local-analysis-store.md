# SQLite for Local Analysis Store

The project will use SQLite as the local query store for episode analyses, synthesis reports, topic mentions, and company mentions. This keeps the local-first CLI workflow simple while giving the weekly synthesis process and local web viewer reliable date, company, topic, and source-reference queries; existing TXT/Markdown/JSON artifacts remain readable backups and debugging material rather than being replaced by the database.

The local web viewer and synthesis workflows should query SQLite. File artifacts remain human-readable backups, debugging material, and a backfill source if the database needs to be rebuilt. If SQLite data and file artifacts disagree, the system should treat that as a data integrity problem instead of silently choosing one side.
