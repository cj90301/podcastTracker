from datetime import date, datetime, timezone
from pathlib import Path
import json
import os
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from podcast_digest import (
    CostTracker,
    env_float,
    episode_slug,
    safe_filename,
    selected_dates,
    sanitize_error,
    write_cost_report,
)
from podcast_models import Episode


def make_episode() -> Episode:
    return Episode(
        source_name="Gooaye 股癌",
        title="台股與 AI 近況",
        guid="episode/670",
        link="https://example.test/670",
        pub_dt=datetime(2026, 6, 17, 9, 0, tzinfo=timezone.utc),
        description="",
        audio_url=None,
        duration_seconds=1800,
    )


def test_selected_dates_includes_target_and_lookback_window():
    assert selected_dates(date(2026, 6, 17), 2) == {
        date(2026, 6, 17),
        date(2026, 6, 16),
        date(2026, 6, 15),
    }


def test_safe_filename_and_episode_slug_create_stable_filesystem_names():
    episode = make_episode()

    assert safe_filename(" episode/670: 台股? ") == "episode_670"
    assert episode_slug(episode) == "gooaye_ai"


def test_env_float_uses_default_and_reports_invalid_values():
    with patch.dict(os.environ, {}, clear=True):
        assert env_float("MISSING_PRICE", "0.25") == 0.25

    with patch.dict(os.environ, {"BAD_PRICE": "free"}):
        try:
            env_float("BAD_PRICE", "0.25")
        except RuntimeError as exc:
            assert "BAD_PRICE must be a number" in str(exc)
        else:
            raise AssertionError("Expected RuntimeError")


def test_cost_tracker_summarizes_transcription_and_chat_costs():
    with tempfile.TemporaryDirectory() as temp_dir:
        audio_path = Path(temp_dir) / "audio.mp3"
        audio_path.write_bytes(b"audio")
        tracker = CostTracker()

        with patch.dict(
            os.environ,
            {
                "TRANSCRIBE_USD_PER_MINUTE": "0.006",
                "SUMMARY_INPUT_USD_PER_1M": "0.15",
                "SUMMARY_OUTPUT_USD_PER_1M": "0.60",
            },
        ):
            tracker.add_transcription(
                model="whisper-1",
                audio_seconds=120,
                input_path=audio_path,
                submitted_paths=[audio_path],
            )
            tracker.add_chat(
                model="gpt-4o-mini",
                usage=SimpleNamespace(prompt_tokens=1000, completion_tokens=500, total_tokens=1500),
            )

    summary = tracker.summary()
    assert summary["transcription_estimated_usd"] == 0.012
    assert summary["chat_estimated_usd"] == 0.00045
    assert summary["total_estimated_usd"] == 0.01245
    assert summary["transcriptions"][0]["input_bytes"] == 5


def test_write_cost_report_persists_episode_artifacts_and_cost_schema():
    with tempfile.TemporaryDirectory() as temp_dir:
        path = Path(temp_dir) / "costs" / "episode.json"
        tracker = CostTracker()

        write_cost_report(
            path,
            episode=make_episode(),
            cost_tracker=tracker,
            artifacts={"digest_path": "data/digests/episode.txt"},
        )

        report = json.loads(path.read_text(encoding="utf-8"))

    assert report["episode"]["source"] == "Gooaye 股癌"
    assert report["episode"]["duration_seconds"] == 1800
    assert report["artifacts"] == {"digest_path": "data/digests/episode.txt"}
    assert report["costs"]["total_estimated_usd"] == 0


def test_sanitize_error_rewrites_known_openai_failures_for_users():
    assert sanitize_error(Exception("Incorrect API key provided")) == (
        "OpenAI API key invalid. Please update OPENAI_API_KEY in .env."
    )
    assert sanitize_error(Exception("insufficient_quota")) == (
        "OpenAI API quota exceeded. Please check project billing/limits for this API key."
    )
