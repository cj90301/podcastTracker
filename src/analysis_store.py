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
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )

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
                    created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                    model, cost_metadata_json, error_summary, output_path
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
            )
            for row in rows
        ]

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.execute("PRAGMA foreign_keys = ON")
        return connection
