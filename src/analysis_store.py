from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from database_backend import (
    ConnectionFactory,
    DatabaseSettings,
    build_connection_factory,
    check_analysis_schema,
    open_connection,
)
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
class DailyDigestRecord:
    digest_date: str
    generated_at: datetime
    digest_markdown: str
    checked_sources: list[str]
    no_new_sources: list[str]
    errors: list[dict]
    episode_analysis_ids: list[int]
    output_path: Path | None = None
    cost_path: Path | None = None
    cost_metadata: dict | None = None
    email_subject: str | None = None
    email_status: str = "not_requested"
    emailed_at: datetime | None = None


@dataclass
class StoredDailyDigest:
    id: int
    digest_date: str
    generated_at: datetime
    digest_markdown: str
    checked_sources: list[str]
    no_new_sources: list[str]
    errors: list[dict]
    episode_analysis_ids: list[int]
    output_path: Path | None
    cost_path: Path | None
    cost_metadata: dict
    email_subject: str | None
    email_status: str
    emailed_at: datetime | None


@dataclass
class StoredDailyDigestDelivery:
    audience: str
    status: str
    reason: str | None
    emailed_at: datetime | None
    error: str | None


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
    def __init__(
        self,
        path: Path,
        *,
        settings: DatabaseSettings | None = None,
        connection_factory: ConnectionFactory | None = None,
    ) -> None:
        self.path = path
        self.settings = settings or DatabaseSettings(
            backend="sqlite",
            sqlite_path=path,
        )
        self._connection_factory = connection_factory or build_connection_factory(self.settings)
        self._initialized = False

    @classmethod
    def from_environment(
        cls,
        path: Path,
        *,
        environ: dict[str, str] | None = None,
        turso_connect=None,
    ) -> EpisodeAnalysisStore:
        settings = DatabaseSettings.from_environment(path, environ)
        return cls(
            path,
            settings=settings,
            connection_factory=build_connection_factory(
                settings,
                turso_connect=turso_connect,
            ),
        )

    @property
    def backend(self) -> str:
        return self.settings.backend

    def check_schema(self) -> set[str]:
        return check_analysis_schema(self._connection_factory)

    def initialize(self) -> None:
        if self._initialized:
            return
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

                CREATE TABLE IF NOT EXISTS daily_digests (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    digest_date TEXT NOT NULL UNIQUE,
                    generated_at TEXT NOT NULL,
                    digest_markdown TEXT NOT NULL,
                    checked_sources_json TEXT NOT NULL DEFAULT '[]',
                    no_new_sources_json TEXT NOT NULL DEFAULT '[]',
                    errors_json TEXT NOT NULL DEFAULT '[]',
                    output_path TEXT,
                    cost_path TEXT,
                    cost_metadata_json TEXT NOT NULL DEFAULT '{}',
                    email_subject TEXT,
                    email_status TEXT NOT NULL,
                    emailed_at TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS daily_digest_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    daily_digest_id INTEGER NOT NULL,
                    episode_analysis_id INTEGER NOT NULL,
                    position INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(daily_digest_id, episode_analysis_id),
                    FOREIGN KEY (daily_digest_id) REFERENCES daily_digests(id) ON DELETE CASCADE,
                    FOREIGN KEY (episode_analysis_id) REFERENCES episode_analyses(id)
                );

                CREATE TABLE IF NOT EXISTS daily_digest_deliveries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    daily_digest_id INTEGER NOT NULL,
                    audience TEXT NOT NULL,
                    status TEXT NOT NULL,
                    reason TEXT,
                    emailed_at TEXT,
                    error TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(daily_digest_id, audience),
                    FOREIGN KEY (daily_digest_id) REFERENCES daily_digests(id) ON DELETE CASCADE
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
        self._initialized = True

    def save_episode_analysis(self, record: EpisodeAnalysisRecord) -> int:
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
            row = connection.execute(
                """
                SELECT id FROM episode_analyses
                WHERE episode_key = ? AND analysis_created_at = ?
                """,
                (episode.key, record.analysis_created_at.isoformat()),
            ).fetchone()
            if row is None:
                raise RuntimeError("Episode analysis was not saved.")
            return int(row[0])

    def list_episode_analyses(
        self,
        *,
        period_start: datetime,
        period_end: datetime,
        generated_at: datetime,
    ) -> list[StoredEpisodeAnalysis]:
        self._prepare_read()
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
                  AND ea.summary_source = 'transcript'
                  AND ea.transcription_error IS NULL
                  AND NOT EXISTS (
                      SELECT 1
                      FROM episode_analyses newer
                      WHERE newer.episode_key = ea.episode_key
                        AND newer.summary_source = 'transcript'
                        AND newer.transcription_error IS NULL
                        AND newer.analysis_created_at <= ?
                        AND (
                            newer.analysis_created_at > ea.analysis_created_at
                            OR (
                                newer.analysis_created_at = ea.analysis_created_at
                                AND newer.id > ea.id
                            )
                        )
                  )
                ORDER BY ea.analysis_created_at, e.podcast_source, e.title
                """,
                (
                    period_start.isoformat(),
                    period_end.isoformat(),
                    generated_at.isoformat(),
                    generated_at.isoformat(),
                ),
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

    def has_successful_episode_analysis(self, episode_key: str) -> bool:
        self._prepare_read()
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT 1
                FROM episode_analyses
                WHERE episode_key = ?
                  AND summary_source = 'transcript'
                  AND transcription_error IS NULL
                LIMIT 1
                """,
                (episode_key,),
            ).fetchone()
        return row is not None

    def get_latest_successful_episode_analysis(
        self, episode_key: str
    ) -> StoredEpisodeAnalysis | None:
        self._prepare_read()
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT
                    ea.id, ea.episode_key, e.podcast_source, e.title, e.link,
                    ea.analysis_text, ea.analysis_created_at, ea.summary_source,
                    ea.digest_date, ea.metadata_json
                FROM episode_analyses ea
                JOIN episodes e ON e.episode_key = ea.episode_key
                WHERE ea.episode_key = ?
                  AND ea.summary_source = 'transcript'
                  AND ea.transcription_error IS NULL
                ORDER BY ea.analysis_created_at DESC, ea.id DESC
                LIMIT 1
                """,
                (episode_key,),
            ).fetchone()
        if row is None:
            return None
        return StoredEpisodeAnalysis(
            id=row[0], episode_key=row[1], podcast_source=row[2],
            episode_title=row[3], episode_link=row[4], analysis_text=row[5],
            analysis_created_at=datetime.fromisoformat(row[6]), summary_source=row[7],
            digest_date=row[8], metadata=json.loads(row[9] or "{}"),
        )

    def get_episode(self, episode_key: str) -> Episode | None:
        self._prepare_read()
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT podcast_source, title, guid, link, published_at,
                       description, audio_url, duration_seconds
                FROM episodes
                WHERE episode_key = ?
                """,
                (episode_key,),
            ).fetchone()
        if row is None:
            return None
        return Episode(
            source_name=row[0], title=row[1], guid=row[2], link=row[3],
            pub_dt=datetime.fromisoformat(row[4]), description=row[5],
            audio_url=row[6], duration_seconds=row[7],
        )

    def list_episode_keys_for_digest_date(self, digest_date: str) -> list[str]:
        self._prepare_read()
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT episode_key, MIN(analysis_created_at) AS first_created_at
                FROM episode_analyses
                WHERE digest_date = ?
                GROUP BY episode_key
                ORDER BY first_created_at, episode_key
                """,
                (digest_date,),
            ).fetchall()
        return [str(row[0]) for row in rows]

    def list_latest_episode_analysis_ids_for_digest_date(self, digest_date: str) -> list[int]:
        self._prepare_read()
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT ea.id
                FROM episode_analyses ea
                WHERE ea.digest_date = ?
                  AND NOT EXISTS (
                      SELECT 1
                      FROM episode_analyses newer
                      WHERE newer.episode_key = ea.episode_key
                        AND newer.digest_date = ea.digest_date
                        AND (
                            newer.analysis_created_at > ea.analysis_created_at
                            OR (
                                newer.analysis_created_at = ea.analysis_created_at
                                AND newer.id > ea.id
                            )
                        )
                  )
                ORDER BY ea.analysis_created_at, ea.id
                """,
                (digest_date,),
            ).fetchall()
        return [int(row[0]) for row in rows]

    def save_daily_digest(self, record: DailyDigestRecord) -> int:
        self.initialize()
        now = datetime.now(record.generated_at.tzinfo).isoformat()
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO daily_digests (
                    digest_date, generated_at, digest_markdown,
                    checked_sources_json, no_new_sources_json, errors_json,
                    output_path, cost_path, cost_metadata_json,
                    email_subject, email_status, emailed_at, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(digest_date) DO UPDATE SET
                    generated_at = excluded.generated_at,
                    digest_markdown = excluded.digest_markdown,
                    checked_sources_json = excluded.checked_sources_json,
                    no_new_sources_json = excluded.no_new_sources_json,
                    errors_json = excluded.errors_json,
                    output_path = excluded.output_path,
                    cost_path = excluded.cost_path,
                    cost_metadata_json = excluded.cost_metadata_json,
                    email_subject = excluded.email_subject,
                    email_status = excluded.email_status,
                    emailed_at = excluded.emailed_at,
                    updated_at = excluded.updated_at
                """,
                (
                    record.digest_date,
                    record.generated_at.isoformat(),
                    record.digest_markdown,
                    json.dumps(record.checked_sources, ensure_ascii=False),
                    json.dumps(record.no_new_sources, ensure_ascii=False),
                    json.dumps(record.errors, ensure_ascii=False),
                    str(record.output_path) if record.output_path else None,
                    str(record.cost_path) if record.cost_path else None,
                    json.dumps(record.cost_metadata or {}, ensure_ascii=False),
                    record.email_subject,
                    record.email_status,
                    record.emailed_at.isoformat() if record.emailed_at else None,
                    now,
                    now,
                ),
            )
            digest_row = connection.execute(
                "SELECT id FROM daily_digests WHERE digest_date = ?",
                (record.digest_date,),
            ).fetchone()
            if digest_row is None:
                raise RuntimeError("Daily digest was not saved.")
            digest_id = int(digest_row[0])
            connection.execute("DELETE FROM daily_digest_items WHERE daily_digest_id = ?", (digest_id,))
            for position, analysis_id in enumerate(record.episode_analysis_ids, start=1):
                connection.execute(
                    """
                    INSERT INTO daily_digest_items (
                        daily_digest_id, episode_analysis_id, position, created_at
                    )
                    VALUES (?, ?, ?, ?)
                    """,
                    (digest_id, analysis_id, position, now),
                )
            return digest_id

    def update_daily_digest_email_status(
        self,
        *,
        digest_date: str,
        email_status: str,
        emailed_at: datetime | None = None,
    ) -> None:
        self.initialize()
        now = datetime.now(emailed_at.tzinfo if emailed_at else None).isoformat()
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE daily_digests
                SET email_status = ?, emailed_at = ?, updated_at = ?
                WHERE digest_date = ?
                """,
                (
                    email_status,
                    emailed_at.isoformat() if emailed_at else None,
                    now,
                    digest_date,
                ),
            )

    def update_daily_digest_delivery(
        self,
        *,
        digest_date: str,
        audience: str,
        status: str,
        reason: str | None = None,
        emailed_at: datetime | None = None,
        error: str | None = None,
    ) -> None:
        self.initialize()
        now = datetime.now(emailed_at.tzinfo if emailed_at else None).isoformat()
        with self._connect() as connection:
            digest_row = connection.execute(
                "SELECT id FROM daily_digests WHERE digest_date = ?",
                (digest_date,),
            ).fetchone()
            if digest_row is None:
                raise RuntimeError(f"Daily digest does not exist: {digest_date}")
            connection.execute(
                """
                INSERT INTO daily_digest_deliveries (
                    daily_digest_id, audience, status, reason, emailed_at,
                    error, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(daily_digest_id, audience) DO UPDATE SET
                    status = excluded.status,
                    reason = excluded.reason,
                    emailed_at = excluded.emailed_at,
                    error = excluded.error,
                    updated_at = excluded.updated_at
                """,
                (
                    int(digest_row[0]),
                    audience,
                    status,
                    reason,
                    emailed_at.isoformat() if emailed_at else None,
                    error,
                    now,
                    now,
                ),
            )

    def get_daily_digest_delivery(
        self,
        *,
        digest_date: str,
        audience: str,
    ) -> StoredDailyDigestDelivery | None:
        self._prepare_read()
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT d.audience, d.status, d.reason, d.emailed_at, d.error
                FROM daily_digest_deliveries d
                JOIN daily_digests digest ON digest.id = d.daily_digest_id
                WHERE digest.digest_date = ? AND d.audience = ?
                """,
                (digest_date, audience),
            ).fetchone()
        if row is None:
            return None
        return StoredDailyDigestDelivery(
            audience=str(row[0]),
            status=str(row[1]),
            reason=str(row[2]) if row[2] is not None else None,
            emailed_at=datetime.fromisoformat(row[3]) if row[3] else None,
            error=str(row[4]) if row[4] is not None else None,
        )

    def claim_daily_digest_delivery(
        self,
        *,
        digest_date: str,
        audience: str,
        reason: str,
    ) -> bool:
        self.initialize()
        now = datetime.now().isoformat()
        with self._connect() as connection:
            digest_row = connection.execute(
                "SELECT id FROM daily_digests WHERE digest_date = ?",
                (digest_date,),
            ).fetchone()
            if digest_row is None:
                raise RuntimeError(f"Daily digest does not exist: {digest_date}")
            claimed = connection.execute(
                """
                INSERT INTO daily_digest_deliveries (
                    daily_digest_id, audience, status, reason, emailed_at,
                    error, created_at, updated_at
                )
                VALUES (?, ?, 'sending', ?, NULL, NULL, ?, ?)
                ON CONFLICT(daily_digest_id, audience) DO UPDATE SET
                    status = 'sending',
                    reason = excluded.reason,
                    emailed_at = NULL,
                    error = NULL,
                    updated_at = excluded.updated_at
                WHERE daily_digest_deliveries.status NOT IN ('delivered', 'sending')
                RETURNING id
                """,
                (int(digest_row[0]), audience, reason, now, now),
            ).fetchone()
        return claimed is not None

    def get_daily_digest(self, digest_date: str) -> StoredDailyDigest | None:
        self._prepare_read()
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT
                    id, digest_date, generated_at, digest_markdown,
                    checked_sources_json, no_new_sources_json, errors_json,
                    output_path, cost_path, cost_metadata_json,
                    email_subject, email_status, emailed_at
                FROM daily_digests
                WHERE digest_date = ?
                """,
                (digest_date,),
            ).fetchone()
            if row is None:
                return None
            item_rows = connection.execute(
                """
                SELECT episode_analysis_id
                FROM daily_digest_items
                WHERE daily_digest_id = ?
                ORDER BY position, id
                """,
                (row[0],),
            ).fetchall()

        return StoredDailyDigest(
            id=row[0],
            digest_date=row[1],
            generated_at=datetime.fromisoformat(row[2]),
            digest_markdown=row[3],
            checked_sources=json.loads(row[4] or "[]"),
            no_new_sources=json.loads(row[5] or "[]"),
            errors=json.loads(row[6] or "[]"),
            episode_analysis_ids=[item_row[0] for item_row in item_rows],
            output_path=Path(row[7]) if row[7] else None,
            cost_path=Path(row[8]) if row[8] else None,
            cost_metadata=json.loads(row[9] or "{}"),
            email_subject=row[10],
            email_status=row[11],
            emailed_at=datetime.fromisoformat(row[12]) if row[12] else None,
        )

    def save_synthesis_report(
        self,
        record: SynthesisReportRecord,
        *,
        topics: list[MentionRecord] | None = None,
        companies: list[MentionRecord] | None = None,
    ) -> int:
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
            report_id = int(cursor.lastrowid)
            if topics is not None or companies is not None:
                self._replace_mentions(
                    connection,
                    report_id=report_id,
                    topics=topics or [],
                    companies=companies or [],
                    now=now,
                )
            return report_id

    def list_synthesis_reports(self) -> list[StoredSynthesisReport]:
        self._prepare_read()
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
            self._replace_mentions(
                connection,
                report_id=report_id,
                topics=topics,
                companies=companies,
                now=now,
            )

    def list_mentions(self, *, report_id: int) -> dict[str, list[MentionRecord]]:
        self._prepare_read()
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
        connection: Any,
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

    def _replace_mentions(
        self,
        connection: Any,
        *,
        report_id: int,
        topics: list[MentionRecord],
        companies: list[MentionRecord],
        now: str,
    ) -> None:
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

    def connect(self):
        return self._connect()

    def _prepare_read(self) -> None:
        if self.backend == "sqlite":
            self.initialize()

    def _connect(self):
        return open_connection(self._connection_factory)
