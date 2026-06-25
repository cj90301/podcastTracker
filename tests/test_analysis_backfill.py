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
        "* **【AI 伺服器】**\n"
        "  * **語氣：** 偏多\n"
        "  * **產業：** 半導體\n"
        "  * **宏觀：** 降息\n"
        "  * **邏輯 / 現況：** AI server demand\n"
        "  * **涉及標的：**\n"
        "    * [台積電]：CoWoS demand\n\n"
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
    assert "AI server demand" in rows[0][0]
    assert rows[0][1] == "2026-06-17T09:00:00+08:00"
    metadata = json.loads(rows[0][2])
    assert metadata["metadata_quality"] == "artifact"
    assert metadata["kol_radar_signals"]["topics"][0]["stance"] == "bullish"
    assert metadata["kol_radar_signals"]["companies"][0]["name"] == "台積電"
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


def test_backfill_imports_single_episode_cost_artifact(tmp_path):
    data_dir = tmp_path / "data"
    (data_dir / "digests").mkdir(parents=True)
    (data_dir / "transcripts").mkdir(parents=True)
    analysis_path = data_dir / "digests" / "good-feed-episode-1-analysis.txt"
    transcript_path = data_dir / "transcripts" / "good-feed-episode-1-transcript.txt"
    analysis_path.write_text(
        "* **【AI 伺服器】**\n"
        "  * **語氣：** 偏多\n"
        "  * **產業：** 半導體\n"
        "  * **宏觀：** 降息\n"
        "  * **邏輯 / 現況：** AI server demand\n"
        "  * **涉及標的：**\n"
        "    * [台積電]：CoWoS demand\n",
        encoding="utf-8",
    )
    transcript_path.write_text("transcript", encoding="utf-8")
    write_json(
        data_dir / "costs" / "good-feed-episode-1-cost.json",
        {
            "episode": {
                "source": "Good Feed",
                "title": "Episode 1",
                "guid": "guid-1",
                "link": "https://example.test/ep",
                "pub_dt": "2026-06-17T08:00:00+08:00",
                "duration_seconds": 60,
            },
            "artifacts": {
                "analysis_path": str(analysis_path),
                "transcript_path": str(transcript_path),
            },
            "costs": {"total_estimated_usd": 0.001},
        },
    )
    store = EpisodeAnalysisStore(data_dir / "podcast_tracker.db")

    result = backfill_episode_analyses(data_dir, store, ZoneInfo("Asia/Taipei"))
    result_again = backfill_episode_analyses(data_dir, store, ZoneInfo("Asia/Taipei"))

    with sqlite3.connect(data_dir / "podcast_tracker.db") as connection:
        rows = connection.execute(
            """
            SELECT e.episode_key, ea.analysis_text, ea.summary_source,
                   ea.digest_path, ea.cost_path, ea.transcript_path, ea.metadata_json
            FROM episode_analyses ea
            JOIN episodes e ON e.episode_key = ea.episode_key
            """
        ).fetchall()

    assert result.imported == 1
    assert result.skipped == 0
    assert result_again.imported == 1
    assert len(rows) == 1
    assert rows[0][0] == "Good Feed:guid-1"
    assert "AI server demand" in rows[0][1]
    assert rows[0][2] == "transcript"
    assert rows[0][3] == str(analysis_path)
    assert rows[0][4].endswith("good-feed-episode-1-cost.json")
    assert rows[0][5] == str(transcript_path)
    metadata = json.loads(rows[0][6])
    assert metadata["backfill_source"] == "single_episode_cost"
    assert metadata["kol_radar_signals"]["topics"][0]["stance"] == "bullish"
    assert metadata["single_episode_artifacts"]["analysis_path"] == str(analysis_path)


def test_backfill_skips_single_episode_cost_missing_analysis_text(tmp_path):
    data_dir = tmp_path / "data"
    write_json(
        data_dir / "costs" / "missing-analysis-cost.json",
        {
            "episode": {
                "source": "Good Feed",
                "title": "Missing Analysis",
                "guid": "guid-missing",
                "pub_dt": "2026-06-17T08:00:00+08:00",
            },
            "artifacts": {"analysis_path": str(data_dir / "digests" / "missing.txt")},
            "costs": {},
        },
    )
    store = EpisodeAnalysisStore(data_dir / "podcast_tracker.db")

    result = backfill_episode_analyses(data_dir, store, ZoneInfo("Asia/Taipei"))

    with sqlite3.connect(data_dir / "podcast_tracker.db") as connection:
        count = connection.execute("SELECT COUNT(*) FROM episode_analyses").fetchone()[0]

    assert result.imported == 0
    assert result.skipped == 1
    assert count == 0
