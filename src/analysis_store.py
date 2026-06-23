from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from podcast_models import Episode


@dataclass
class EpisodeAnalysisRecord:
    episode: Episode
    analysis_text: str
    analysis_created_at: datetime
    summary_source: str
    digest_date: str
    prompt_version: str | None = None
    model: str | None = None
    digest_path: Path | None = None
    cost_path: Path | None = None
    transcript_path: Path | None = None
    transcription_error: str | None = None
    metadata: dict | None = None


@dataclass
class StoredEpisodeAnalysis:
    id: int
    episode_key: str
    podcast_source: str
    episode_title: str
    episode_link: str
    analysis_text: str
    analysis_created_at: datetime
    summary_source: str
    digest_date: str
    metadata: dict


@dataclass
class SynthesisReportRecord:
    report_type: str
    status: str
    period_start: datetime
    period_end: datetime
    generated_at: datetime
    website_markdown: str
    email_markdown: str
    email_subject: str
    input_analysis_ids: list[int]
    input_analysis_count: int
    prompt_version: str | None = None
    model: str | None = None
    cost_metadata: dict | None = None
    error_summary: str | None = None
    output_path: Path | None = None
    email_delivery_status: str = "not_sent"
    emailed_at: datetime | None = None
    email_error: str | None = None


@dataclass
class StoredSynthesisReport:
    id: int
    report_type: str
    status: str
    period_start: datetime
    period_end: datetime
    generated_at: datetime
    website_markdown: str
    email_markdown: str
    email_subject: str
    input_analysis_ids: list[int]
    input_analysis_count: int
    prompt_version: str | None
    model: str | None
    cost_metadata: dict
    error_summary: str | None
    output_path: Path | None
    email_delivery_status: str
    emailed_at: datetime | None
    email_error: str | None


@dataclass
class MentionSourceRecord:
    episode_analysis_id: int
    podcast_source: str
    episode_title: str
    episode_link: str
    analysis_created_at: str
    evidence_snippet: str


@dataclass
class MentionRecord:
    canonical_name: str
    display_name: str
    aliases: list[str]
    source_count: int
    episode_count: int
    importance_rank: int
    summary: str
    source_references: list[MentionSourceRecord]
    id: int | None = None


class EpisodeAnalysisStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS episodes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    episode_key TEXT NOT NULL UNIQUE,
                    podcast_source TEXT NOT NULL,
                    title TEXT NOT NULL,
                    guid TEXT NOT NULL,
                    link TEXT NOT NULL,
                    published_at TEXT NOT NULL,
                    description TEXT NOT NULL,
                    audio_url TEXT,
                    duration_seconds INTEGER,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS episode_analyses (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    episode_key TEXT NOT NULL,
                    analysis_text TEXT NOT NULL,
                    analysis_created_at TEXT NOT NULL,
                    summary_source TEXT NOT NULL,
                    digest_date TEXT NOT NULL,
                    prompt_version TEXT,
                    model TEXT,
                    digest_path TEXT,
                    cost_path TEXT,
                    transcript_path TEXT,
                    transcription_error TEXT,
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(episode_key, analysis_created_at),
                    FOREIGN KEY (episode_key) REFERENCES episodes(episode_key)
                );

                CREATE TABLE IF NOT EXISTS synthesis_reports (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    report_type TEXT NOT NULL,
                    status TEXT NOT NULL,
                    period_start TEXT NOT NULL,
                    period_end TEXT NOT NULL,
                    generated_at TEXT NOT NULL,
                    website_markdown TEXT NOT NULL,
                    email_markdown TEXT NOT NULL,
                    email_subject TEXT NOT NULL,
                    input_analysis_ids_json TEXT NOT NULL,
                    input_analysis_count INTEGER NOT NULL,
                    prompt_version TEXT,
                    model TEXT,
                    cost_metadata_json TEXT NOT NULL DEFAULT '{}',
                    error_summary TEXT,
                    output_path TEXT,
                    email_delivery_status TEXT NOT NULL DEFAULT 'not_sent',
                    emailed_at TEXT,
                    email_error TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS topic_mentions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    report_id INTEGER NOT NULL,
                    canonical_topic TEXT NOT NULL,
                    display_name TEXT NOT NULL,
                    source_count INTEGER NOT NULL,
                    episode_count INTEGER NOT NULL,
                    importance_rank INTEGER NOT NULL,
                    summary TEXT NOT NULL,
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (report_id) REFERENCES synthesis_reports(id)
                );

                CREATE TABLE IF NOT EXISTS company_mentions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    report_id INTEGER NOT NULL,
                    canonical_company TEXT NOT NULL,
                    display_name TEXT NOT NULL,
                    aliases_json TEXT NOT NULL,
                    source_count INTEGER NOT NULL,
                    episode_count INTEGER NOT NULL,
                    importance_rank INTEGER NOT NULL,
                    summary TEXT NOT NULL,
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (report_id) REFERENCES synthesis_reports(id)
                );

                CREATE TABLE IF NOT EXISTS source_references (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    report_id INTEGER NOT NULL,
                    mention_type TEXT NOT NULL,
                    mention_id INTEGER NOT NULL,
                    episode_analysis_id INTEGER NOT NULL,
                    podcast_source TEXT NOT NULL,
                    episode_title TEXT NOT NULL,
                    episode_link TEXT NOT NULL,
                    analysis_created_at TEXT NOT NULL,
                    evidence_snippet TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (report_id) REFERENCES synthesis_reports(id),
                    FOREIGN KEY (episode_analysis_id) REFERENCES episode_analyses(id)
                );
                """
            )
            self._ensure_column(connection, "synthesis_reports", "email_delivery_status", "TEXT NOT NULL DEFAULT 'not_sent'")
            self._ensure_column(connection, "synthesis_reports", "emailed_at", "TEXT")
            self._ensure_column(connection, "synthesis_reports", "email_error", "TEXT")

    def save_episode_analysis(self, record: EpisodeAnalysisRecord) -> None:
        self.initialize()
        now = datetime.now(record.analysis_created_at.tzinfo).isoformat()
        episode = record.episode
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO episodes (
                    episode_key, podcast_source, title, guid, link, published_at,
                    description, audio_url, duration_seconds, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(episode_key) DO UPDATE SET
                    podcast_source = excluded.podcast_source,
                    title = excluded.title,
                    guid = excluded.guid,
                    link = excluded.link,
                    published_at = excluded.published_at,
                    description = excluded.description,
                    audio_url = excluded.audio_url,
                    duration_seconds = excluded.duration_seconds,
                    updated_at = excluded.updated_at
                """,
                (
                    episode.key,
                    episode.source_name,
                    episode.title,
                    episode.guid,
                    episode.link,
                    episode.pub_dt.isoformat(),
                    episode.description,
                    episode.audio_url,
                    episode.duration_seconds,
                    now,
                    now,
                ),
            )
            connection.execute(
                """
                INSERT INTO episode_analyses (
                    episode_key, analysis_text, analysis_created_at, summary_source,
                    digest_date, prompt_version, model, digest_path, cost_path,
                    transcript_path, transcription_error, metadata_json, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(episode_key, analysis_created_at) DO UPDATE SET
                    analysis_text = excluded.analysis_text,
                    summary_source = excluded.summary_source,
                    digest_date = excluded.digest_date,
                    prompt_version = excluded.prompt_version,
                    model = excluded.model,
                    digest_path = excluded.digest_path,
                    cost_path = excluded.cost_path,
                    transcript_path = excluded.transcript_path,
                    transcription_error = excluded.transcription_error,
                    metadata_json = excluded.metadata_json,
                    updated_at = excluded.updated_at
                """,
                (
                    episode.key,
                    record.analysis_text,
                    record.analysis_created_at.isoformat(),
                    record.summary_source,
                    record.digest_date,
                    record.prompt_version,
                    record.model,
                    str(record.digest_path) if record.digest_path else None,
                    str(record.cost_path) if record.cost_path else None,
                    str(record.transcript_path) if record.transcript_path else None,
                    record.transcription_error,
                    json.dumps(record.metadata or {}, ensure_ascii=False),
                    now,
                    now,
                ),
            )

    def list_episode_analyses(
        self,
        *,
        period_start: datetime,
        period_end: datetime,
        generated_at: datetime,
    ) -> list[StoredEpisodeAnalysis]:
        self.initialize()
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT
                    ea.id,
                    ea.episode_key,
                    e.podcast_source,
                    e.title,
                    e.link,
                    ea.analysis_text,
                    ea.analysis_created_at,
                    ea.summary_source,
                    ea.digest_date,
                    ea.metadata_json
                FROM episode_analyses ea
                JOIN episodes e ON e.episode_key = ea.episode_key
                WHERE ea.analysis_created_at >= ?
                  AND ea.analysis_created_at <= ?
                  AND ea.analysis_created_at <= ?
                ORDER BY ea.analysis_created_at, e.podcast_source, e.title
                """,
                (period_start.isoformat(), period_end.isoformat(), generated_at.isoformat()),
            ).fetchall()

        return [
            StoredEpisodeAnalysis(
                id=row[0],
                episode_key=row[1],
                podcast_source=row[2],
                episode_title=row[3],
                episode_link=row[4],
                analysis_text=row[5],
                analysis_created_at=datetime.fromisoformat(row[6]),
                summary_source=row[7],
                digest_date=row[8],
                metadata=json.loads(row[9] or "{}"),
            )
            for row in rows
        ]

    def save_synthesis_report(self, record: SynthesisReportRecord) -> int:
        self.initialize()
        now = datetime.now(record.generated_at.tzinfo).isoformat()
        with self._connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO synthesis_reports (
                    report_type, status, period_start, period_end, generated_at,
                    website_markdown, email_markdown, email_subject,
                    input_analysis_ids_json, input_analysis_count, prompt_version,
                    model, cost_metadata_json, error_summary, output_path,
                    email_delivery_status, emailed_at, email_error,
                    created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.report_type,
                    record.status,
                    record.period_start.isoformat(),
                    record.period_end.isoformat(),
                    record.generated_at.isoformat(),
                    record.website_markdown,
                    record.email_markdown,
                    record.email_subject,
                    json.dumps(record.input_analysis_ids, ensure_ascii=False),
                    record.input_analysis_count,
                    record.prompt_version,
                    record.model,
                    json.dumps(record.cost_metadata or {}, ensure_ascii=False),
                    record.error_summary,
                    str(record.output_path) if record.output_path else None,
                    record.email_delivery_status,
                    record.emailed_at.isoformat() if record.emailed_at else None,
                    record.email_error,
                    now,
                    now,
                ),
            )
            return int(cursor.lastrowid)

    def list_synthesis_reports(self) -> list[StoredSynthesisReport]:
        self.initialize()
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT
                    id, report_type, status, period_start, period_end, generated_at,
                    website_markdown, email_markdown, email_subject,
                    input_analysis_ids_json, input_analysis_count, prompt_version,
                    model, cost_metadata_json, error_summary, output_path,
                    email_delivery_status, emailed_at, email_error
                FROM synthesis_reports
                ORDER BY generated_at, id
                """
            ).fetchall()

        return [
            StoredSynthesisReport(
                id=row[0],
                report_type=row[1],
                status=row[2],
                period_start=datetime.fromisoformat(row[3]),
                period_end=datetime.fromisoformat(row[4]),
                generated_at=datetime.fromisoformat(row[5]),
                website_markdown=row[6],
                email_markdown=row[7],
                email_subject=row[8],
                input_analysis_ids=json.loads(row[9] or "[]"),
                input_analysis_count=row[10],
                prompt_version=row[11],
                model=row[12],
                cost_metadata=json.loads(row[13] or "{}"),
                error_summary=row[14],
                output_path=Path(row[15]) if row[15] else None,
                email_delivery_status=row[16],
                emailed_at=datetime.fromisoformat(row[17]) if row[17] else None,
                email_error=row[18],
            )
            for row in rows
        ]

    def get_synthesis_report(self, report_id: int) -> StoredSynthesisReport | None:
        return next((report for report in self.list_synthesis_reports() if report.id == report_id), None)

    def update_synthesis_email_delivery(
        self,
        report_id: int,
        *,
        status: str,
        emailed_at: datetime | None = None,
        email_error: str | None = None,
    ) -> None:
        self.initialize()
        now = datetime.now(emailed_at.tzinfo if emailed_at else None).isoformat()
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE synthesis_reports
                SET email_delivery_status = ?,
                    emailed_at = ?,
                    email_error = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    status,
                    emailed_at.isoformat() if emailed_at else None,
                    email_error,
                    now,
                    report_id,
                ),
            )

    def save_mentions(
        self,
        *,
        report_id: int,
        topics: list[MentionRecord],
        companies: list[MentionRecord],
    ) -> None:
        self.initialize()
        now = datetime.now().isoformat()
        with self._connect() as connection:
            connection.execute("DELETE FROM source_references WHERE report_id = ?", (report_id,))
            connection.execute("DELETE FROM topic_mentions WHERE report_id = ?", (report_id,))
            connection.execute("DELETE FROM company_mentions WHERE report_id = ?", (report_id,))

            for topic in topics:
                cursor = connection.execute(
                    """
                    INSERT INTO topic_mentions (
                        report_id, canonical_topic, display_name, source_count,
                        episode_count, importance_rank, summary, metadata_json,
                        created_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        report_id,
                        topic.canonical_name,
                        topic.display_name,
                        topic.source_count,
                        topic.episode_count,
                        topic.importance_rank,
                        topic.summary,
                        "{}",
                        now,
                        now,
                    ),
                )
                self._save_source_references(
                    connection,
                    report_id=report_id,
                    mention_type="topic",
                    mention_id=int(cursor.lastrowid),
                    references=topic.source_references,
                    now=now,
                )

            for company in companies:
                cursor = connection.execute(
                    """
                    INSERT INTO company_mentions (
                        report_id, canonical_company, display_name, aliases_json,
                        source_count, episode_count, importance_rank, summary,
                        metadata_json, created_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        report_id,
                        company.canonical_name,
                        company.display_name,
                        json.dumps(company.aliases, ensure_ascii=False),
                        company.source_count,
                        company.episode_count,
                        company.importance_rank,
                        company.summary,
                        "{}",
                        now,
                        now,
                    ),
                )
                self._save_source_references(
                    connection,
                    report_id=report_id,
                    mention_type="company",
                    mention_id=int(cursor.lastrowid),
                    references=company.source_references,
                    now=now,
                )

    def list_mentions(self, *, report_id: int) -> dict[str, list[MentionRecord]]:
        self.initialize()
        with self._connect() as connection:
            topic_rows = connection.execute(
                """
                SELECT id, canonical_topic, display_name, source_count,
                       episode_count, importance_rank, summary
                FROM topic_mentions
                WHERE report_id = ?
                ORDER BY source_count DESC, episode_count DESC, importance_rank, display_name
                """,
                (report_id,),
            ).fetchall()
            company_rows = connection.execute(
                """
                SELECT id, canonical_company, display_name, aliases_json, source_count,
                       episode_count, importance_rank, summary
                FROM company_mentions
                WHERE report_id = ?
                ORDER BY source_count DESC, episode_count DESC, importance_rank, display_name
                """,
                (report_id,),
            ).fetchall()
            source_rows = connection.execute(
                """
                SELECT mention_type, mention_id, episode_analysis_id, podcast_source,
                       episode_title, episode_link, analysis_created_at, evidence_snippet
                FROM source_references
                WHERE report_id = ?
                ORDER BY id
                """,
                (report_id,),
            ).fetchall()

        refs_by_key: dict[tuple[str, int], list[MentionSourceRecord]] = {}
        for row in source_rows:
            refs_by_key.setdefault((row[0], row[1]), []).append(
                MentionSourceRecord(
                    episode_analysis_id=row[2],
                    podcast_source=row[3],
                    episode_title=row[4],
                    episode_link=row[5],
                    analysis_created_at=row[6],
                    evidence_snippet=row[7],
                )
            )

        return {
            "topics": [
                MentionRecord(
                    id=row[0],
                    canonical_name=row[1],
                    display_name=row[2],
                    aliases=[],
                    source_count=row[3],
                    episode_count=row[4],
                    importance_rank=row[5],
                    summary=row[6],
                    source_references=refs_by_key.get(("topic", row[0]), []),
                )
                for row in topic_rows
            ],
            "companies": [
                MentionRecord(
                    id=row[0],
                    canonical_name=row[1],
                    display_name=row[2],
                    aliases=json.loads(row[3] or "[]"),
                    source_count=row[4],
                    episode_count=row[5],
                    importance_rank=row[6],
                    summary=row[7],
                    source_references=refs_by_key.get(("company", row[0]), []),
                )
                for row in company_rows
            ],
        }

    def _save_source_references(
        self,
        connection: sqlite3.Connection,
        *,
        report_id: int,
        mention_type: str,
        mention_id: int,
        references: list[MentionSourceRecord],
        now: str,
    ) -> None:
        for reference in references:
            connection.execute(
                """
                INSERT INTO source_references (
                    report_id, mention_type, mention_id, episode_analysis_id,
                    podcast_source, episode_title, episode_link,
                    analysis_created_at, evidence_snippet, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    report_id,
                    mention_type,
                    mention_id,
                    reference.episode_analysis_id,
                    reference.podcast_source,
                    reference.episode_title,
                    reference.episode_link,
                    reference.analysis_created_at,
                    reference.evidence_snippet,
                    now,
                ),
            )

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def _ensure_column(
        self,
        connection: sqlite3.Connection,
        table: str,
        column: str,
        definition: str,
    ) -> None:
        columns = {row[1] for row in connection.execute(f"PRAGMA table_info({table})").fetchall()}
        if column not in columns:
            connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
