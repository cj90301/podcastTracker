import sqlite3
import sys
from datetime import datetime
from pathlib import Path

import pytest
import libsql

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fastapi.testclient import TestClient

from analysis_store import (
    DailyDigestRecord,
    EpisodeAnalysisRecord,
    EpisodeAnalysisStore,
    MentionRecord,
    MentionSourceRecord,
    SynthesisReportRecord,
)
from database_backend import (
    DatabaseConfigurationError,
    DatabaseConnectionError,
    DatabaseSettings,
    EXPECTED_ANALYSIS_TABLES,
    build_connection_factory,
)
from podcast_models import Episode
from web_app import create_app


def sample_episode(guid: str = "guid-1") -> Episode:
    return Episode(
        source_name="Backend Test",
        title=f"Episode {guid}",
        guid=guid,
        link=f"https://example.test/{guid}",
        pub_dt=datetime.fromisoformat("2026-07-28T08:00:00+08:00"),
        description="description",
        audio_url=None,
        duration_seconds=None,
    )


def sample_record(guid: str = "guid-1", text: str = "analysis") -> EpisodeAnalysisRecord:
    return EpisodeAnalysisRecord(
        episode=sample_episode(guid),
        analysis_text=text,
        analysis_created_at=datetime.fromisoformat("2026-07-28T09:00:00+08:00"),
        summary_source="transcript",
        digest_date="2026-07-28",
    )


def turso_store(tmp_path: Path) -> tuple[EpisodeAnalysisStore, Path, Path]:
    remote_path = tmp_path / "turso-compatible.db"
    unused_local_path = tmp_path / "must-not-exist.db"
    settings = DatabaseSettings.from_environment(
        unused_local_path,
        {
            "DATABASE_BACKEND": "turso",
            "TURSO_DATABASE_URL": "libsql://staging.example.test",
            "TURSO_AUTH_TOKEN": "test-secret-token",
        },
    )

    def connect_fake_turso(*, database: str, auth_token: str):
        assert database == "libsql://staging.example.test"
        assert auth_token == "test-secret-token"
        connection = libsql.connect(str(remote_path))
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    return (
        EpisodeAnalysisStore(
            unused_local_path,
            settings=settings,
            connection_factory=build_connection_factory(
                settings,
                turso_connect=connect_fake_turso,
            ),
        ),
        remote_path,
        unused_local_path,
    )


def test_database_settings_default_to_sqlite(tmp_path):
    settings = DatabaseSettings.from_environment(tmp_path / "local.db", {})

    assert settings.backend == "sqlite"
    assert not settings.is_turso


@pytest.mark.parametrize(
    "environment, expected_name",
    [
        ({"DATABASE_BACKEND": "turso"}, "TURSO_DATABASE_URL"),
        (
            {
                "DATABASE_BACKEND": "turso",
                "TURSO_DATABASE_URL": "libsql://db.example.test",
            },
            "TURSO_AUTH_TOKEN",
        ),
        (
            {
                "DATABASE_BACKEND": "turso",
                "TURSO_DATABASE_URL": "not-a-url",
                "TURSO_AUTH_TOKEN": "secret-value",
            },
            "TURSO_DATABASE_URL",
        ),
    ],
)
def test_turso_configuration_errors_are_actionable_without_secrets(
    tmp_path,
    environment,
    expected_name,
):
    with pytest.raises(DatabaseConfigurationError) as error:
        DatabaseSettings.from_environment(tmp_path / "local.db", environment)

    assert expected_name in str(error.value)
    assert "secret-value" not in str(error.value)


def test_turso_compatible_store_round_trips_with_stable_ids_and_no_local_file(tmp_path):
    store, remote_path, unused_local_path = turso_store(tmp_path)

    first_id = store.save_episode_analysis(sample_record(text="first"))
    second_id = store.save_episode_analysis(sample_record(text="updated"))
    stored = store.get_latest_successful_episode_analysis(sample_episode().key)

    assert first_id == second_id
    assert stored is not None
    assert stored.id == first_id
    assert stored.analysis_text == "updated"
    assert remote_path.exists()
    assert not unused_local_path.exists()
    assert store.check_schema() == set()


def test_episode_and_analysis_rollback_as_one_transaction(tmp_path):
    store = EpisodeAnalysisStore(tmp_path / "local.db")
    store.initialize()
    with sqlite3.connect(tmp_path / "local.db") as connection:
        connection.execute(
            """
            CREATE TRIGGER reject_analysis
            BEFORE INSERT ON episode_analyses
            BEGIN
                SELECT RAISE(ABORT, 'reject analysis');
            END
            """
        )

    with pytest.raises(DatabaseConnectionError, match="Database operation failed"):
        store.save_episode_analysis(sample_record("rollback-guid"))

    with sqlite3.connect(tmp_path / "local.db") as connection:
        episode_count = connection.execute(
            "SELECT COUNT(*) FROM episodes WHERE episode_key = ?",
            (sample_episode("rollback-guid").key,),
        ).fetchone()[0]
    assert episode_count == 0


def test_turso_connection_failure_does_not_expose_credentials(tmp_path):
    secret = "never-print-this-token"
    settings = DatabaseSettings.from_environment(
        tmp_path / "unused.db",
        {
            "DATABASE_BACKEND": "turso",
            "TURSO_DATABASE_URL": "libsql://staging.example.test",
            "TURSO_AUTH_TOKEN": secret,
        },
    )

    def failing_connector(**_kwargs):
        raise RuntimeError(f"network failed for {secret}")

    store = EpisodeAnalysisStore(
        tmp_path / "unused.db",
        settings=settings,
        connection_factory=build_connection_factory(
            settings,
            turso_connect=failing_connector,
        ),
    )

    with pytest.raises(DatabaseConnectionError) as error:
        store.check_schema()

    assert secret not in str(error.value)


def test_turso_native_panic_is_converted_without_exposing_credentials(tmp_path):
    class SimulatedNativePanic(BaseException):
        pass

    secret = "native-panic-secret"
    settings = DatabaseSettings.from_environment(
        tmp_path / "unused.db",
        {
            "DATABASE_BACKEND": "turso",
            "TURSO_DATABASE_URL": "libsql://staging.example.test",
            "TURSO_AUTH_TOKEN": secret,
        },
    )

    def panicking_connector(**_kwargs):
        raise SimulatedNativePanic(f"native failure with {secret}")

    store = EpisodeAnalysisStore(
        tmp_path / "unused.db",
        settings=settings,
        connection_factory=build_connection_factory(
            settings,
            turso_connect=panicking_connector,
        ),
    )

    with pytest.raises(DatabaseConnectionError) as error:
        store.check_schema()

    assert "SimulatedNativePanic" in str(error.value)
    assert secret not in str(error.value)


def test_web_viewer_returns_controlled_error_without_credentials(tmp_path):
    secret = "web-secret-token"
    settings = DatabaseSettings.from_environment(
        tmp_path / "unused.db",
        {
            "DATABASE_BACKEND": "turso",
            "TURSO_DATABASE_URL": "libsql://staging.example.test",
            "TURSO_AUTH_TOKEN": secret,
        },
    )

    def failing_connector(**_kwargs):
        raise RuntimeError(f"connection failed with {secret}")

    store = EpisodeAnalysisStore(
        tmp_path / "unused.db",
        settings=settings,
        connection_factory=build_connection_factory(
            settings,
            turso_connect=failing_connector,
        ),
    )

    response = TestClient(create_app(store=store)).get("/analyses")

    assert response.status_code == 503
    assert secret not in response.text
    assert "temporarily unavailable" in response.text


def test_health_check_reports_missing_schema_without_creating_it(tmp_path):
    store, remote_path, unused_local_path = turso_store(tmp_path)
    sqlite3.connect(remote_path).close()

    missing = store.check_schema()

    assert missing == set(EXPECTED_ANALYSIS_TABLES)
    assert not unused_local_path.exists()
    with sqlite3.connect(remote_path) as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type = 'table'"
        ).fetchone()[0] == 0


def test_turso_backed_daily_synthesis_and_radar_views_are_traceable(tmp_path):
    store, _remote_path, unused_local_path = turso_store(tmp_path)
    analysis_id = store.save_episode_analysis(sample_record())
    failed_id = store.save_episode_analysis(
        EpisodeAnalysisRecord(
            episode=sample_episode("failed-guid"),
            analysis_text="fallback",
            analysis_created_at=datetime.fromisoformat("2026-07-28T09:30:00+08:00"),
            summary_source="description_fallback",
            digest_date="2026-07-28",
            transcription_error="timeout",
        )
    )
    digest_id = store.save_daily_digest(
        DailyDigestRecord(
            digest_date="2026-07-28",
            generated_at=datetime.fromisoformat("2026-07-28T10:00:00+08:00"),
            digest_markdown="# Daily Digest",
            checked_sources=["Backend Test"],
            no_new_sources=["Quiet Source"],
            errors=[{"source": "Failed Source", "stage": "rss", "reason": "timeout"}],
            episode_analysis_ids=[analysis_id, failed_id],
            email_status="not_requested",
        )
    )
    source_reference = MentionSourceRecord(
        episode_analysis_id=analysis_id,
        podcast_source="Backend Test",
        episode_title="Episode guid-1",
        episode_link="https://example.test/guid-1",
        analysis_created_at="2026-07-28T09:00:00+08:00",
        evidence_snippet="AI Servers demand",
    )
    report_id = store.save_synthesis_report(
        SynthesisReportRecord(
            report_type="scheduled",
            status="completed",
            period_start=datetime.fromisoformat("2026-07-28T00:00:00+08:00"),
            period_end=datetime.fromisoformat("2026-07-28T23:59:59+08:00"),
            generated_at=datetime.fromisoformat("2026-07-28T11:00:00+08:00"),
            website_markdown="# Synthesis",
            email_markdown="# Synthesis",
            email_subject="Synthesis",
            input_analysis_ids=[analysis_id],
            input_analysis_count=1,
        ),
        topics=[
            MentionRecord(
                canonical_name="AI Servers",
                display_name="AI Servers",
                aliases=[],
                source_count=1,
                episode_count=1,
                importance_rank=1,
                summary="Demand remains strong",
                source_references=[source_reference],
            )
        ],
        companies=[
            MentionRecord(
                canonical_name="Example Co",
                display_name="Example Co",
                aliases=[],
                source_count=1,
                episode_count=1,
                importance_rank=1,
                summary="Order visibility improved",
                source_references=[source_reference],
            )
        ],
    )

    client = TestClient(create_app(store=store))
    routes = [
        "/",
        "/analyses",
        "/transcription-history",
        f"/episodes/{analysis_id}",
        "/daily-digests",
        f"/daily-digests/{digest_id}",
        "/reports",
        f"/reports/{report_id}",
        "/topics",
        "/topics/AI%20Servers",
        "/companies",
        "/companies/Example%20Co",
        "/sources",
        "/sources/Backend%20Test",
    ]

    for route in routes:
        response = client.get(route)
        assert response.status_code == 200, route
    assert not unused_local_path.exists()


def test_turso_daily_digest_retry_replaces_links_without_duplicates(tmp_path):
    store, remote_path, _unused_local_path = turso_store(tmp_path)
    older_id = store.save_episode_analysis(sample_record(text="older"))
    newer_id = store.save_episode_analysis(
        EpisodeAnalysisRecord(
            episode=sample_episode(),
            analysis_text="newer",
            analysis_created_at=datetime.fromisoformat("2026-07-28T10:00:00+08:00"),
            summary_source="transcript",
            digest_date="2026-07-28",
        )
    )
    selected_ids = store.list_latest_episode_analysis_ids_for_digest_date("2026-07-28")
    assert selected_ids == [newer_id]
    assert older_id != newer_id

    record = DailyDigestRecord(
        digest_date="2026-07-28",
        generated_at=datetime.fromisoformat("2026-07-28T11:00:00+08:00"),
        digest_markdown="# Retry Digest",
        checked_sources=["Backend Test"],
        no_new_sources=[],
        errors=[],
        episode_analysis_ids=selected_ids,
    )
    first_digest_id = store.save_daily_digest(record)
    second_digest_id = store.save_daily_digest(record)

    assert first_digest_id == second_digest_id
    with sqlite3.connect(remote_path) as connection:
        assert connection.execute("SELECT COUNT(*) FROM daily_digests").fetchone()[0] == 1
        assert connection.execute("SELECT COUNT(*) FROM daily_digest_items").fetchone()[0] == 1


def test_synthesis_report_and_mentions_rollback_together(tmp_path):
    store, remote_path, _unused_local_path = turso_store(tmp_path)
    invalid_reference = MentionSourceRecord(
        episode_analysis_id=999,
        podcast_source="Missing",
        episode_title="Missing",
        episode_link="",
        analysis_created_at="2026-07-28T09:00:00+08:00",
        evidence_snippet="missing",
    )
    report = SynthesisReportRecord(
        report_type="scheduled",
        status="completed",
        period_start=datetime.fromisoformat("2026-07-28T00:00:00+08:00"),
        period_end=datetime.fromisoformat("2026-07-28T23:59:59+08:00"),
        generated_at=datetime.fromisoformat("2026-07-28T11:00:00+08:00"),
        website_markdown="# Synthesis",
        email_markdown="# Synthesis",
        email_subject="Synthesis",
        input_analysis_ids=[],
        input_analysis_count=0,
    )
    topic = MentionRecord(
        canonical_name="Invalid",
        display_name="Invalid",
        aliases=[],
        source_count=1,
        episode_count=1,
        importance_rank=1,
        summary="Invalid reference",
        source_references=[invalid_reference],
    )

    with pytest.raises(Exception):
        store.save_synthesis_report(report, topics=[topic], companies=[])

    with sqlite3.connect(remote_path) as connection:
        assert connection.execute("SELECT COUNT(*) FROM synthesis_reports").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM topic_mentions").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM source_references").fetchone()[0] == 0
