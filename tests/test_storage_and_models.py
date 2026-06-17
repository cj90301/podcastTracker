from datetime import datetime, timezone
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from podcast_models import Episode
from storage import load_json, save_json


def test_load_json_returns_default_when_file_is_missing():
    with tempfile.TemporaryDirectory() as temp_dir:
        missing_path = Path(temp_dir) / "missing.json"

        assert load_json(missing_path, default={"processed": {}}) == {"processed": {}}


def test_save_json_creates_parent_directories_and_preserves_utf8_text():
    with tempfile.TemporaryDirectory() as temp_dir:
        path = Path(temp_dir) / "nested" / "state.json"

        save_json(path, {"title": "台股整理", "processed": ["guid-1"]})

        assert load_json(path, default={}) == {"title": "台股整理", "processed": ["guid-1"]}


def test_episode_key_combines_source_and_guid():
    episode = Episode(
        source_name="Source",
        title="Title",
        guid="guid-1",
        link="https://example.test/episode",
        pub_dt=datetime(2026, 6, 17, tzinfo=timezone.utc),
        description="",
        audio_url=None,
        duration_seconds=None,
    )

    assert episode.key == "Source:guid-1"
