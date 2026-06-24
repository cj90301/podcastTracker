import json
import sqlite3
from pathlib import Path
from zoneinfo import ZoneInfo

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from analysis_backfill import backfill_episode_analyses
from analysis_store import EpisodeAnalysisStore


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def test_backfill_imports_existing_daily_digest_artifact(tmp_path):
    data_dir = tmp_path / "data"
    (data_dir / "digests").mkdir(parents=True)
    (data_dir / "digests" / "2026-06-17.txt").write_text(
        "# Podcast 財經摘要 - 2026-06-17\n\n"
        "## 成功摘要\n\n"
        "### Good Feed - Episode 1\n\n"
        "發布：2026-06-17 08:00\n"
        "原始連結：https://example.test/ep\n\n"
        "episode analysis body\n\n"
        "## 原始集數連結\n"
        "- Good Feed - Episode 1: https://example.test/ep\n",
        encoding="utf-8",
    )
    write_json(
        data_dir / "state.json",
        {
            "processed": {
                "Good Feed:guid-1": {
                    "source": "Good Feed",
                    "title": "Episode 1",
                    "guid": "guid-1",
                    "pub_dt": "2026-06-17T08:00:00+08:00",
                    "processed_at": "2026-06-17T09:00:00+08:00",
                    "digest_date": "2026-06-17",
                    "summary_source": "transcript",
                }
            }
        },
    )
    store = EpisodeAnalysisStore(data_dir / "podcast_tracker.db")

    result = backfill_episode_analyses(data_dir, store, ZoneInfo("Asia/Taipei"))
    result_again = backfill_episode_analyses(data_dir, store, ZoneInfo("Asia/Taipei"))

    with sqlite3.connect(data_dir / "podcast_tracker.db") as connection:
        rows = connection.execute(
            "SELECT analysis_text, analysis_created_at, metadata_json FROM episode_analyses"
        ).fetchall()

    assert result.imported == 1
    assert result.skipped == 0
    assert result_again.imported == 1
    assert rows[0][0] == "發布：2026-06-17 08:00\n原始連結：https://example.test/ep\n\nepisode analysis body"
    assert rows[0][1] == "2026-06-17T09:00:00+08:00"
    assert json.loads(rows[0][2])["metadata_quality"] == "artifact"
    assert len(rows) == 1


def test_backfill_marks_missing_section_metadata_as_inferred(tmp_path):
    data_dir = tmp_path / "data"
    (data_dir / "digests").mkdir(parents=True)
    (data_dir / "digests" / "2026-06-17.txt").write_text("whole digest fallback", encoding="utf-8")
    write_json(
        data_dir / "state.json",
        {
            "processed": {
                "Good Feed:guid-1": {
                    "source": "Good Feed",
                    "title": "Episode 1",
                    "guid": "guid-1",
                    "processed_at": "2026-06-17T09:00:00+08:00",
                    "digest_date": "2026-06-17",
                    "summary_source": "description_fallback",
                }
            }
        },
    )
    store = EpisodeAnalysisStore(data_dir / "podcast_tracker.db")

    result = backfill_episode_analyses(data_dir, store, ZoneInfo("Asia/Taipei"))

    with sqlite3.connect(data_dir / "podcast_tracker.db") as connection:
        metadata_json = connection.execute("SELECT metadata_json FROM episode_analyses").fetchone()[0]

    assert result.imported == 1
    assert json.loads(metadata_json)["metadata_quality"] == "inferred"
