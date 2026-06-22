import sqlite3
from datetime import datetime

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from analysis_store import EpisodeAnalysisRecord, EpisodeAnalysisStore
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
