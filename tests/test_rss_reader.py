from datetime import datetime
from pathlib import Path
import sys
from unittest.mock import patch
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import rss_reader
from rss_reader import find_sources, latest_episode, parse_rss


RSS_BYTES = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"
  xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd"
  xmlns:content="http://purl.org/rss/1.0/modules/content/">
  <channel>
    <item>
      <title>Older episode</title>
      <guid>older-guid</guid>
      <link>https://example.test/older</link>
      <pubDate>Tue, 16 Jun 2026 23:30:00 GMT</pubDate>
      <description><![CDATA[<p>Fallback description</p>]]></description>
      <enclosure url="https://cdn.example.test/older.mp3" type="audio/mpeg" />
      <itunes:duration>01:02:03</itunes:duration>
    </item>
    <item>
      <title>Newer episode</title>
      <guid>newer-guid</guid>
      <link>https://example.test/newer</link>
      <pubDate>Wed, 17 Jun 2026 01:00:00 GMT</pubDate>
      <content:encoded><![CDATA[<p>Content description</p>]]></content:encoded>
    </item>
    <item>
      <title>No date is ignored</title>
      <guid>ignored-guid</guid>
    </item>
  </channel>
</rss>
""".encode("utf-8")


def test_parse_rss_returns_episodes_with_local_time_and_audio_metadata():
    source = {"name": "Market Podcast", "url": "https://example.test/feed.xml"}

    with patch("rss_reader.fetch_url", return_value=RSS_BYTES):
        episodes = parse_rss(source, ZoneInfo("Asia/Taipei"))

    assert [episode.guid for episode in episodes] == ["older-guid", "newer-guid"]
    assert episodes[0].source_name == "Market Podcast"
    assert episodes[0].pub_dt == datetime(2026, 6, 17, 7, 30, tzinfo=ZoneInfo("Asia/Taipei"))
    assert episodes[0].description == "Fallback description"
    assert episodes[0].audio_url == "https://cdn.example.test/older.mp3"
    assert episodes[0].duration_seconds == 3723
    assert episodes[1].description == "Content description"
    assert episodes[1].audio_url is None


def test_fetch_url_uses_verified_system_ssl_context(monkeypatch):
    captured = {}
    expected_context = object()

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, traceback):
            return False

        def read(self):
            return b"rss"

    def fake_urlopen(request, timeout, context):
        captured["url"] = request.full_url
        captured["timeout"] = timeout
        captured["context"] = context
        return FakeResponse()

    monkeypatch.setattr(rss_reader, "system_ssl_context", lambda: expected_context)
    monkeypatch.setattr(rss_reader.urllib.request, "urlopen", fake_urlopen)

    assert rss_reader.fetch_url("https://example.test/feed.xml") == b"rss"
    assert captured == {
        "url": "https://example.test/feed.xml",
        "timeout": 45,
        "context": expected_context,
    }


def test_find_sources_filters_to_podcast_rss_sources_and_exact_name():
    config = {
        "sources": [
            {"name": "Podcast A", "type": "podcast_rss"},
            {"name": "Article Feed", "type": "web"},
            {"name": "Podcast B", "type": "podcast_rss"},
        ]
    }

    assert [source["name"] for source in find_sources(config, None)] == ["Podcast A", "Podcast B"]
    assert find_sources(config, "Podcast B") == [{"name": "Podcast B", "type": "podcast_rss"}]


def test_find_sources_reports_available_names_when_requested_source_is_missing():
    config = {"sources": [{"name": "Podcast A", "type": "podcast_rss"}]}

    try:
        find_sources(config, "Missing")
    except RuntimeError as exc:
        assert "Source not found: Missing" in str(exc)
        assert "Podcast A" in str(exc)
    else:
        raise AssertionError("Expected RuntimeError")


def test_latest_episode_returns_most_recent_episode_by_publication_time():
    source = {"name": "Market Podcast", "url": "https://example.test/feed.xml"}

    with patch("rss_reader.fetch_url", return_value=RSS_BYTES):
        episode = latest_episode(source, ZoneInfo("Asia/Taipei"))

    assert episode.guid == "newer-guid"
