import json
import sqlite3
from datetime import datetime

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from analysis_store import (
    EpisodeAnalysisRecord,
    EpisodeAnalysisStore,
    MentionRecord,
    MentionSourceRecord,
    SynthesisReportRecord,
)
from podcast_models import Episode


def sample_episode() -> Episode:
    return Episode(
        source_name="Good Feed",
        title="Episode 1",
        guid="guid-1",
        link="https://example.test/ep",
        pub_dt=datetime.fromisoformat("2026-06-17T08:00:00+08:00"),
        description="episode description",
        audio_url="https://example.test/audio.mp3",
        duration_seconds=60,
    )


def test_episode_analysis_store_initializes_and_upserts(tmp_path):
    store = EpisodeAnalysisStore(tmp_path / "podcast_tracker.db")
    analysis_created_at = datetime.fromisoformat("2026-06-17T09:00:00+08:00")
    record = EpisodeAnalysisRecord(
        episode=sample_episode(),
        analysis_text="first analysis",
        analysis_created_at=analysis_created_at,
        summary_source="transcript",
        digest_date="2026-06-17",
    )

    store.save_episode_analysis(record)
    store.save_episode_analysis(
        EpisodeAnalysisRecord(
            episode=sample_episode(),
            analysis_text="updated analysis",
            analysis_created_at=analysis_created_at,
            summary_source="transcript",
            digest_date="2026-06-17",
        )
    )

    with sqlite3.connect(tmp_path / "podcast_tracker.db") as connection:
        episode_count = connection.execute("SELECT COUNT(*) FROM episodes").fetchone()[0]
        analysis_rows = connection.execute(
            "SELECT analysis_text, analysis_created_at FROM episode_analyses"
        ).fetchall()

    assert episode_count == 1
    assert analysis_rows == [("updated analysis", "2026-06-17T09:00:00+08:00")]


def test_episode_analysis_store_lists_period_records_with_generation_cutoff(tmp_path):
    store = EpisodeAnalysisStore(tmp_path / "podcast_tracker.db")
    episode = sample_episode()
    store.save_episode_analysis(
        EpisodeAnalysisRecord(
            episode=episode,
            analysis_text="included",
            analysis_created_at=datetime.fromisoformat("2026-06-18T07:50:00+08:00"),
            summary_source="transcript",
            digest_date="2026-06-18",
        )
    )
    store.save_episode_analysis(
        EpisodeAnalysisRecord(
            episode=Episode(
                source_name="Good Feed",
                title="Late Episode",
                guid="guid-late",
                link="https://example.test/late",
                pub_dt=datetime.fromisoformat("2026-06-18T08:00:00+08:00"),
                description="episode description",
                audio_url=None,
                duration_seconds=None,
            ),
            analysis_text="too late",
            analysis_created_at=datetime.fromisoformat("2026-06-18T08:05:00+08:00"),
            summary_source="transcript",
            digest_date="2026-06-18",
        )
    )

    rows = store.list_episode_analyses(
        period_start=datetime.fromisoformat("2026-06-18T00:00:00+08:00"),
        period_end=datetime.fromisoformat("2026-06-21T23:59:59+08:00"),
        generated_at=datetime.fromisoformat("2026-06-18T08:00:00+08:00"),
    )

    assert [row.analysis_text for row in rows] == ["included"]


def test_episode_analysis_store_round_trips_kol_radar_metadata(tmp_path):
    store = EpisodeAnalysisStore(tmp_path / "podcast_tracker.db")
    metadata = {
        "kol_radar_signals": {
            "schema_version": 1,
            "topics": [{"name": "AI 伺服器", "stance": "bullish", "stance_label": "偏多"}],
            "companies": [{"name": "台積電", "topic": "AI 伺服器", "context": "CoWoS demand"}],
            "industries": ["半導體"],
            "macro_keywords": ["降息"],
        }
    }

    store.save_episode_analysis(
        EpisodeAnalysisRecord(
            episode=sample_episode(),
            analysis_text="AI server analysis",
            analysis_created_at=datetime.fromisoformat("2026-06-18T07:50:00+08:00"),
            summary_source="transcript",
            digest_date="2026-06-18",
            metadata=metadata,
        )
    )

    rows = store.list_episode_analyses(
        period_start=datetime.fromisoformat("2026-06-18T00:00:00+08:00"),
        period_end=datetime.fromisoformat("2026-06-21T23:59:59+08:00"),
        generated_at=datetime.fromisoformat("2026-06-22T08:00:00+08:00"),
    )

    assert rows[0].metadata["kol_radar_signals"]["topics"][0]["stance"] == "bullish"
    with sqlite3.connect(tmp_path / "podcast_tracker.db") as connection:
        metadata_json = connection.execute("SELECT metadata_json FROM episode_analyses").fetchone()[0]
    assert json.loads(metadata_json)["kol_radar_signals"]["companies"][0]["name"] == "台積電"


def test_episode_analysis_store_persists_mentions_with_source_references(tmp_path):
    store = EpisodeAnalysisStore(tmp_path / "podcast_tracker.db")
    store.save_episode_analysis(
        EpisodeAnalysisRecord(
            episode=sample_episode(),
            analysis_text="topic analysis",
            analysis_created_at=datetime.fromisoformat("2026-06-18T09:00:00+08:00"),
            summary_source="transcript",
            digest_date="2026-06-18",
        )
    )
    store.save_episode_analysis(
        EpisodeAnalysisRecord(
            episode=Episode(
                source_name="Feed B",
                title="Episode B",
                guid="guid-b",
                link="https://b.test",
                pub_dt=datetime.fromisoformat("2026-06-18T08:00:00+08:00"),
                description="episode description",
                audio_url=None,
                duration_seconds=None,
            ),
            analysis_text="company analysis",
            analysis_created_at=datetime.fromisoformat("2026-06-18T10:00:00+08:00"),
            summary_source="transcript",
            digest_date="2026-06-18",
        )
    )
    report_id = store.save_synthesis_report(
        SynthesisReportRecord(
            report_type="monday",
            status="completed",
            period_start=datetime.fromisoformat("2026-06-18T00:00:00+08:00"),
            period_end=datetime.fromisoformat("2026-06-21T23:59:59+08:00"),
            generated_at=datetime.fromisoformat("2026-06-22T08:00:00+08:00"),
            website_markdown="# report",
            email_markdown="# report",
            email_subject="subject",
            input_analysis_ids=[1, 2],
            input_analysis_count=2,
        )
    )

    store.save_mentions(
        report_id=report_id,
        topics=[
            MentionRecord(
                canonical_name="AI Server",
                display_name="AI Server",
                aliases=[],
                source_count=2,
                episode_count=2,
                importance_rank=1,
                summary="topic summary",
                source_references=[
                    MentionSourceRecord(
                        episode_analysis_id=1,
                        podcast_source="Feed A",
                        episode_title="Episode A",
                        episode_link="https://a.test",
                        analysis_created_at="2026-06-18T09:00:00+08:00",
                        evidence_snippet="AI server",
                    )
                ],
            )
        ],
        companies=[
            MentionRecord(
                canonical_name="台積電",
                display_name="台積電",
                aliases=["2330", "TSMC"],
                source_count=2,
                episode_count=2,
                importance_rank=2,
                summary="company summary",
                source_references=[
                    MentionSourceRecord(
                        episode_analysis_id=2,
                        podcast_source="Feed B",
                        episode_title="Episode B",
                        episode_link="https://b.test",
                        analysis_created_at="2026-06-18T10:00:00+08:00",
                        evidence_snippet="TSMC",
                    )
                ],
            )
        ],
    )

    mentions = store.list_mentions(report_id=report_id)

    assert mentions["topics"][0].canonical_name == "AI Server"
    assert mentions["topics"][0].source_references[0].episode_title == "Episode A"
    assert mentions["companies"][0].canonical_name == "台積電"
    assert mentions["companies"][0].aliases == ["2330", "TSMC"]
    assert mentions["companies"][0].source_references[0].episode_analysis_id == 2
