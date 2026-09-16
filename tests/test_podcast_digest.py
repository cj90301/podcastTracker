import argparse
import json
import sqlite3
import sys
import types
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import podcast_digest as pd


@pytest.fixture(autouse=True)
def use_committed_prompt_example(monkeypatch):
    monkeypatch.delenv("ANALYSIS_PROMPT_PROPERTIES", raising=False)
    monkeypatch.delenv("OPENAI_FORCE_TLS12", raising=False)
    monkeypatch.setenv("ANALYSIS_PROMPTS_YAML", str(pd.PROMPT_YAML_EXAMPLE_PATH))
    monkeypatch.setenv("ADMINISTRATOR_EMAIL", "administrator@example.test")


def sample_episode(source: str, title: str, guid: str, day: str, link: str = "https://example.test/ep"):
    return pd.Episode(
        source_name=source,
        title=title,
        guid=guid,
        link=link,
        pub_dt=datetime.fromisoformat(f"{day}T08:00:00+08:00"),
        description="episode description",
        audio_url="https://example.test/audio.mp3",
        duration_seconds=60,
    )


def sample_args(**overrides):
    values = {
        "date": "2026-06-17",
        "lookback_days": 0,
        "source_name": None,
        "dry_run": False,
        "send_email": False,
        "force": False,
    }
    values.update(overrides)
    return argparse.Namespace(**values)


def sample_config():
    return {
        "timezone": "Asia/Taipei",
        "email": {
            "recipient": "reader@example.test",
            "bcc": ["audit@example.test", "archive@example.test"],
            "subject_prefix": "[Podcast]",
        },
        "sources": [
            {"name": "Good Feed", "type": "podcast_rss", "url": "https://example.test/good.xml"},
            {"name": "Bad Feed", "type": "podcast_rss", "url": "https://example.test/bad.xml"},
        ],
    }


@pytest.fixture
def isolated_paths(tmp_path, monkeypatch):
    monkeypatch.setattr(pd, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(pd, "ANALYSIS_DB_PATH", tmp_path / "data" / "podcast_tracker.db")
    monkeypatch.setattr(pd, "STATE_PATH", tmp_path / "data" / "state.json")
    monkeypatch.setattr(pd, "OUTPUT_DIR", tmp_path / "data" / "digests")
    monkeypatch.setattr(pd, "SYNTHESIS_OUTPUT_DIR", tmp_path / "data" / "synthesis_reports")
    monkeypatch.setattr(pd, "AUDIO_DIR", tmp_path / "data" / "audio")
    monkeypatch.setattr(pd, "COMPRESSED_AUDIO_DIR", tmp_path / "data" / "audio_compressed")
    monkeypatch.setattr(pd, "TRANSCRIPT_DIR", tmp_path / "data" / "transcripts")
    monkeypatch.setattr(pd, "COST_DIR", tmp_path / "data" / "costs")
    monkeypatch.setattr(pd, "LOG_DIR", tmp_path / "data" / "logs")
    return tmp_path


@pytest.fixture
def fake_openai(monkeypatch):
    module = types.SimpleNamespace(OpenAI=lambda: object())
    monkeypatch.setitem(sys.modules, "openai", module)


@pytest.fixture(autouse=True)
def use_example_prompts(monkeypatch):
    monkeypatch.delenv("ANALYSIS_PROMPT_PROPERTIES", raising=False)
    monkeypatch.setenv("ANALYSIS_PROMPTS_YAML", str(pd.PROMPT_YAML_EXAMPLE_PATH))


def fake_transcription_client():
    return types.SimpleNamespace(
        audio=types.SimpleNamespace(
            transcriptions=types.SimpleNamespace(create=lambda **kwargs: "transcript")
        )
    )


def test_create_openai_client_defaults_to_sdk_client(monkeypatch):
    calls = {}

    def openai_client(**kwargs):
        calls["kwargs"] = kwargs
        return "client"

    monkeypatch.delenv("OPENAI_FORCE_TLS12", raising=False)
    monkeypatch.setitem(sys.modules, "openai", types.SimpleNamespace(OpenAI=openai_client))

    client = pd.create_openai_client()

    assert client == "client"
    assert calls["kwargs"] == {}


def test_create_openai_client_can_force_tls12(monkeypatch):
    calls = {}

    class FakeHttpxClient:
        def __init__(self, **kwargs):
            calls["httpx_kwargs"] = kwargs

    def openai_client(**kwargs):
        calls["openai_kwargs"] = kwargs
        return "client"

    monkeypatch.setenv("OPENAI_FORCE_TLS12", "true")
    monkeypatch.setitem(sys.modules, "openai", types.SimpleNamespace(OpenAI=openai_client))
    monkeypatch.setitem(sys.modules, "httpx", types.SimpleNamespace(Client=FakeHttpxClient))

    client = pd.create_openai_client()

    assert client == "client"
    assert calls["openai_kwargs"]["max_retries"] == 1
    assert isinstance(calls["openai_kwargs"]["http_client"], FakeHttpxClient)
    verify_context = calls["httpx_kwargs"]["verify"]
    assert verify_context.minimum_version.name == "TLSv1_2"
    assert verify_context.maximum_version.name == "TLSv1_2"
    assert calls["httpx_kwargs"]["timeout"] == 120.0


def test_resolve_target_date_accepts_today_and_yesterday():
    tz = ZoneInfo("Asia/Taipei")
    now = datetime.fromisoformat("2026-07-09T00:00:00+08:00")

    assert pd.resolve_target_date(None, tz, now=now).isoformat() == "2026-07-09"
    assert pd.resolve_target_date("today", tz, now=now).isoformat() == "2026-07-09"
    assert pd.resolve_target_date("yesterday", tz, now=now).isoformat() == "2026-07-08"
    assert pd.resolve_target_date("2026-07-01", tz, now=now).isoformat() == "2026-07-01"


def test_validate_config_rejects_actionable_source_errors():
    with pytest.raises(RuntimeError) as error:
        pd.validate_config(
            {
                "timezone": "Asia/Taipei",
                "email": {"recipient": "reader@example.test"},
                "sources": [{"name": "", "type": "podcast_rss", "url": "not-a-url"}],
            }
        )

    message = str(error.value)
    assert "Invalid config" in message
    assert "sources[1].name" in message
    assert "sources[1].url must start with http:// or https://" in message


def test_validate_config_rejects_invalid_bcc():
    config = sample_config()
    config["email"]["bcc"] = ["valid@example.test", ""]

    with pytest.raises(RuntimeError, match="email.bcc must be"):
        pd.validate_config(config)


def test_parse_bcc_recipients_accepts_comma_separated_string():
    assert pd.parse_bcc_recipients("one@example.test, two@example.test") == [
        "one@example.test",
        "two@example.test",
    ]


def test_daily_digest_email_route_uses_administrator_for_empty_zero_success_and_transcription():
    empty = pd.select_daily_digest_email_route(
        matching_episode_count=0,
        successful_analysis_count=0,
        processing_errors=[],
    )
    zero_success = pd.select_daily_digest_email_route(
        matching_episode_count=1,
        successful_analysis_count=0,
        processing_errors=[
            pd.ProcessingError("Feed", "Episode", "summary", "failed")
        ],
    )
    mixed_transcription = pd.select_daily_digest_email_route(
        matching_episode_count=2,
        successful_analysis_count=1,
        processing_errors=[
            pd.ProcessingError("Feed", "Episode", "transcription", "failed")
        ],
    )
    partial_rss = pd.select_daily_digest_email_route(
        matching_episode_count=1,
        successful_analysis_count=1,
        processing_errors=[pd.ProcessingError("Feed", "", "rss", "failed")],
    )

    assert (empty.audience, empty.reason) == ("administrator", "no_episodes")
    assert (zero_success.audience, zero_success.reason) == (
        "administrator",
        "no_successful_analysis",
    )
    assert (mixed_transcription.audience, mixed_transcription.reason) == (
        "administrator",
        "transcription_failure",
    )
    assert (partial_rss.audience, partial_rss.reason) == ("subscriber", "normal")


def test_load_prompt_templates_reads_yaml_example(monkeypatch):
    monkeypatch.delenv("ANALYSIS_PROMPT_PROPERTIES", raising=False)
    monkeypatch.setenv("ANALYSIS_PROMPTS_YAML", str(pd.PROMPT_YAML_EXAMPLE_PATH))

    prompts = pd.load_prompt_templates()

    assert "episode_analysis_prompt" in prompts
    assert "scheduled_synthesis_system_prompt" in prompts
    assert "scheduled_synthesis_report_prompt" in prompts
    assert "\\n" not in prompts["scheduled_synthesis_report_prompt"]
    assert "Episode Analyses" in prompts["scheduled_synthesis_report_prompt"]


def test_load_prompt_templates_keeps_legacy_properties_override(tmp_path, monkeypatch):
    properties_path = tmp_path / "analysis-prompts.properties"
    properties_path.write_text(
        "episode_analysis_prompt=Podcast analysis prompt\n"
        "daily_digest_prompt=Daily digest prompt\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("ANALYSIS_PROMPTS_YAML", raising=False)
    monkeypatch.setenv("ANALYSIS_PROMPT_PROPERTIES", str(properties_path))

    prompts = pd.load_prompt_templates()

    assert "episode_analysis_prompt" in prompts
    assert "Podcast" in prompts["episode_analysis_prompt"]


def test_download_audio_uses_verified_system_ssl_context(tmp_path, monkeypatch):
    captured = {}

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, traceback):
            return False

        def read(self, size=-1):
            if captured.get("read"):
                return b""
            captured["read"] = True
            return b"audio"

    expected_context = object()
    monkeypatch.setattr(pd, "system_ssl_context", lambda: expected_context)

    def fake_urlopen(request, timeout, context):
        captured["timeout"] = timeout
        captured["context"] = context
        return FakeResponse()

    monkeypatch.setattr(pd.urllib.request, "urlopen", fake_urlopen)
    target = tmp_path / "episode.mp3"

    pd.download_audio("https://example.test/episode.mp3", target)

    assert target.read_bytes() == b"audio"
    assert captured["timeout"] == 120
    assert captured["context"] is expected_context


def test_build_daily_digest_always_appends_episode_links(monkeypatch):
    linked = sample_episode("Good Feed", "Linked Episode", "guid-1", "2026-06-17", link="https://example.test/linked")
    unlinked = sample_episode("Good Feed", "No Link Episode", "guid-2", "2026-06-17", link="")

    digest = pd.build_local_daily_digest(
        linked.pub_dt.date(),
        [(linked, "summary 1"), (unlinked, "summary 2")],
    )

    assert "## 原始集數連結" in digest
    assert "Good Feed - Linked Episode: https://example.test/linked" in digest
    assert "Good Feed - No Link Episode: 原始連結未提供" in digest


def test_build_daily_digest_preserves_each_episode_summary_without_combining(monkeypatch):
    first = sample_episode("Good Feed", "Episode 1", "guid-1", "2026-06-17")
    second = sample_episode("Good Feed", "Episode 2", "guid-2", "2026-06-17")

    def fail_if_called(*args, **kwargs):
        raise AssertionError("daily digest must not combine episode summaries with another model call")

    monkeypatch.setattr(pd, "call_openai_chat", fail_if_called)

    digest = pd.build_local_daily_digest(
        first.pub_dt.date(),
        [(first, "summary for episode 1"), (second, "summary for episode 2")],
    )

    assert "### Good Feed - Episode 1" in digest
    assert "summary for episode 1" in digest
    assert "### Good Feed - Episode 2" in digest
    assert "summary for episode 2" in digest
    assert digest.index("summary for episode 1") < digest.index("summary for episode 2")


def test_build_daily_digest_uses_daily_digest_prompt_for_model_synthesis(monkeypatch):
    first = sample_episode("Feed A", "Episode 1", "guid-1", "2026-06-17")
    second = sample_episode("Feed B", "Episode 2", "guid-2", "2026-06-17")
    captured = {}

    def fake_call_openai_chat(client, model, messages, temperature=0.2, cost_tracker=None, purpose="chat"):
        captured["client"] = client
        captured["model"] = model
        captured["messages"] = messages
        captured["temperature"] = temperature
        return "# Model Daily Digest"

    monkeypatch.setenv("OPENAI_DAILY_DIGEST_MODEL", "gpt-digest")
    monkeypatch.setattr(pd, "call_openai_chat", fake_call_openai_chat)

    digest = pd.build_daily_digest(
        "client",
        first.pub_dt.date(),
        [(first, "analysis one"), (second, "analysis two")],
        checked_sources=["Feed A", "Feed B"],
        no_new_sources=["Feed C"],
    )

    assert digest == "# Model Daily Digest"
    assert captured["client"] == "client"
    assert captured["model"] == "gpt-digest"
    assert captured["temperature"] == 0.2
    assert captured["messages"][0]["role"] == "system"
    prompt = captured["messages"][1]["content"]
    assert "2026-06-17" in prompt
    assert "Feed A" in prompt
    assert "Episode 1" in prompt
    assert "analysis one" in prompt
    assert "Feed B" in prompt
    assert "Episode 2" in prompt
    assert "analysis two" in prompt


def test_build_daily_digest_falls_back_to_local_digest_when_model_synthesis_fails(monkeypatch):
    episode = sample_episode("Feed A", "Episode 1", "guid-1", "2026-06-17")
    logged = {}

    class FakeRunLogger:
        def log(self, stage, message, **fields):
            logged["stage"] = stage
            logged["message"] = message
            logged["fields"] = fields

    def fail_chat(*args, **kwargs):
        raise RuntimeError("model exploded")

    monkeypatch.setattr(pd, "call_openai_chat", fail_chat)

    digest = pd.build_daily_digest(
        object(),
        episode.pub_dt.date(),
        [(episode, "episode analysis text")],
        checked_sources=["Feed A"],
        run_logger=FakeRunLogger(),
    )

    assert "Daily Digest fallback used" in digest
    assert "Model-generated Daily Digest synthesis failed" in digest
    assert "model exploded" in digest
    assert "episode analysis text" in digest
    assert logged["stage"] == "digest"
    assert "using local fallback" in logged["message"]
    assert logged["fields"]["error"] == "model exploded"


class FakeCostTracker:
    def __init__(self, total: float = 0.0) -> None:
        self.total = total

    def summary(self) -> dict:
        return {"total_estimated_usd": self.total}


def test_cost_tracker_groups_chat_cost_by_purpose(monkeypatch):
    monkeypatch.setenv("SUMMARY_INPUT_USD_PER_1M", "1")
    monkeypatch.setenv("SUMMARY_OUTPUT_USD_PER_1M", "2")
    tracker = pd.CostTracker()
    usage = types.SimpleNamespace(prompt_tokens=100, completion_tokens=50, total_tokens=150)

    tracker.add_chat(model="gpt-test", usage=usage, purpose="episode_analysis")
    tracker.add_chat(model="gpt-test", usage=usage, purpose="daily_digest")

    summary = tracker.summary()

    assert summary["chat_calls"][0]["purpose"] == "episode_analysis"
    assert summary["chat_calls"][1]["purpose"] == "daily_digest"
    assert summary["chat_estimated_usd_by_purpose"] == {
        "daily_digest": 0.0002,
        "episode_analysis": 0.0002,
    }
    assert summary["chat_estimated_usd"] == 0.0004
    assert summary["total_estimated_usd"] == 0.0004


def test_split_audio_uses_twenty_minute_segments_even_when_file_is_under_size_limit(
    tmp_path, monkeypatch
):
    audio_path = tmp_path / "episode.mp3"
    audio_path.write_bytes(b"small audio")
    commands = []

    def run_ffmpeg(command, **kwargs):
        commands.append(command)
        output_dir = Path(command[-1]).parent
        for index in range(3):
            (output_dir / f"part_{index:03d}.mp3").write_bytes(b"segment")
        return types.SimpleNamespace(returncode=0, stderr="")

    monkeypatch.setenv("TRANSCRIBE_SEGMENT_SECONDS", "1200")
    monkeypatch.setattr(pd, "get_audio_duration_seconds", lambda path: 42.7 * 60)
    monkeypatch.setattr(pd, "find_ffmpeg", lambda: "ffmpeg")
    monkeypatch.setattr(pd.subprocess, "run", run_ffmpeg)

    parts = pd.split_audio_if_needed(audio_path, max_mb=24, segment_dir=tmp_path / "segments")

    assert [part.name for part in parts] == ["part_000.mp3", "part_001.mp3", "part_002.mp3"]
    segment_time_index = commands[0].index("-segment_time") + 1
    assert commands[0][segment_time_index] == "1200"


def test_split_audio_reduces_segment_duration_when_a_segment_exceeds_size_limit(
    tmp_path, monkeypatch
):
    audio_path = tmp_path / "episode.mp3"
    audio_path.write_bytes(b"x" * (2 * 1024 * 1024))
    segment_times = []

    def run_ffmpeg(command, **kwargs):
        segment_time = int(command[command.index("-segment_time") + 1])
        segment_times.append(segment_time)
        output_dir = Path(command[-1]).parent
        for old_part in output_dir.glob("part_*.mp3"):
            old_part.unlink()
        part_size = 2 * 1024 * 1024 if segment_time == 1200 else 512 * 1024
        for index in range(2):
            (output_dir / f"part_{index:03d}.mp3").write_bytes(b"x" * part_size)
        return types.SimpleNamespace(returncode=0, stderr="")

    monkeypatch.setenv("TRANSCRIBE_SEGMENT_SECONDS", "1200")
    monkeypatch.setattr(pd, "get_audio_duration_seconds", lambda path: 2400)
    monkeypatch.setattr(pd, "find_ffmpeg", lambda: "ffmpeg")
    monkeypatch.setattr(pd.subprocess, "run", run_ffmpeg)

    parts = pd.split_audio_if_needed(audio_path, max_mb=1, segment_dir=tmp_path / "segments")

    assert segment_times[0] == 1200
    assert segment_times[1] < 1200
    assert all(part.stat().st_size <= 1024 * 1024 for part in parts)


def test_transcription_retries_only_the_failed_segment_and_records_outcomes(tmp_path, monkeypatch):
    audio_path = tmp_path / "episode.mp3"
    first = tmp_path / "part_000.mp3"
    second = tmp_path / "part_001.mp3"
    for path in (audio_path, first, second):
        path.write_bytes(b"audio")
    calls = []
    logs = []

    class Transcriptions:
        def create(self, **kwargs):
            name = Path(kwargs["file"].name).name
            calls.append((name, kwargs.get("timeout")))
            if name == second.name and sum(call[0] == second.name for call in calls) < 3:
                raise RuntimeError("temporary timeout")
            return f"transcript for {name}"

    class Logger:
        def log(self, stage, message, **context):
            logs.append((stage, message, context))

    client = types.SimpleNamespace(audio=types.SimpleNamespace(transcriptions=Transcriptions()))
    tracker = pd.CostTracker()
    monkeypatch.setenv("TRANSCRIBE_BACKEND", "openai")
    monkeypatch.setenv("TRANSCRIBE_MAX_RETRIES", "3")
    monkeypatch.setenv("OPENAI_TRANSCRIBE_TIMEOUT_SECONDS", "180")
    monkeypatch.setattr(pd, "split_audio_if_needed", lambda *args, **kwargs: [first, second])
    monkeypatch.setattr(pd, "get_audio_duration_seconds", lambda path: 100)
    monkeypatch.setattr(pd.time, "sleep", lambda seconds: None)

    transcript = pd.transcribe_audio_file(
        client,
        audio_path,
        max_mb=24,
        cost_tracker=tracker,
        run_logger=Logger(),
    )

    assert [name for name, _ in calls] == [first.name, second.name, second.name, second.name]
    assert all(timeout == 180 for _, timeout in calls)
    assert transcript == f"transcript for {first.name}\n\ntranscript for {second.name}"
    submitted = tracker.summary()["transcriptions"][0]["submitted_files"]
    assert [(item["status"], item["attempts"]) for item in submitted] == [
        ("completed", 1),
        ("completed", 3),
    ]
    assert submitted[1]["error"] is None
    assert submitted[1]["retry_errors"] == ["temporary timeout", "temporary timeout"]
    assert any(message == "transcription segment retrying" for _, message, _ in logs)
    assert any(
        message == "transcription segment completed" and context["segment"] == 2
        for _, message, context in logs
    )


def test_transcription_records_exhausted_segment_failure(tmp_path, monkeypatch):
    audio_path = tmp_path / "episode.mp3"
    part = tmp_path / "part_000.mp3"
    audio_path.write_bytes(b"audio")
    part.write_bytes(b"segment")
    logs = []

    class Transcriptions:
        def create(self, **kwargs):
            raise RuntimeError("permanent timeout")

    class Logger:
        def log(self, stage, message, **context):
            logs.append((stage, message, context))

    client = types.SimpleNamespace(audio=types.SimpleNamespace(transcriptions=Transcriptions()))
    tracker = pd.CostTracker()
    monkeypatch.setenv("TRANSCRIBE_BACKEND", "openai")
    monkeypatch.setenv("TRANSCRIBE_MAX_RETRIES", "2")
    monkeypatch.setattr(pd, "split_audio_if_needed", lambda *args, **kwargs: [part])
    monkeypatch.setattr(pd, "get_audio_duration_seconds", lambda path: 60)
    monkeypatch.setattr(pd.time, "sleep", lambda seconds: None)

    with pytest.raises(RuntimeError, match="permanent timeout"):
        pd.transcribe_audio_file(
            client,
            audio_path,
            max_mb=24,
            cost_tracker=tracker,
            run_logger=Logger(),
        )

    submitted = tracker.summary()["transcriptions"][0]["submitted_files"]
    assert submitted[0]["status"] == "failed"
    assert submitted[0]["attempts"] == 3
    assert submitted[0]["error"] == "permanent timeout"
    assert submitted[0]["retry_errors"] == [
        "permanent timeout",
        "permanent timeout",
        "permanent timeout",
    ]
    assert any(message == "transcription segment failed" for _, message, _ in logs)

def radar_summary(topic: str, stance: str, company: str, macro: str = "降息") -> str:
    return (
        f"* **【{topic}】**\n"
        f"  * **語氣：** {stance}\n"
        "  * **產業：** 半導體\n"
        f"  * **宏觀：** {macro}\n"
        f"  * **邏輯 / 現況：** {topic} demand\n"
        "  * **涉及標的：**\n"
        f"    * [{company}]：source thesis\n"
    )


def test_build_daily_digest_opens_with_kol_consensus_radar(monkeypatch):
    first = sample_episode("Feed A", "AI Bull", "guid-1", "2026-06-17")
    second = sample_episode("Feed B", "AI Bear", "guid-2", "2026-06-17")
    third = sample_episode("Feed C", "Power", "guid-3", "2026-06-17")

    digest = pd.build_local_daily_digest(
        first.pub_dt.date(),
        [
            (first, radar_summary("AI 伺服器", "偏多", "台積電")),
            (second, radar_summary("AI 伺服器", "偏空", "鴻海", macro="美元")),
            (third, radar_summary("重電", "中性", "華城")),
        ],
        cost_tracker=FakeCostTracker(0.123456),
        checked_sources=["Feed A", "Feed B", "Feed C"],
    )

    assert "## KOL 共識雷達" in digest
    assert "今日共識題材：AI 伺服器（2 集 / 2 source；偏多 1 / 偏空 1）" in digest
    assert "主要分歧：AI 伺服器（2 集 / 2 source；偏多 1 / 偏空 1）" in digest
    assert "單集但值得追蹤：重電（1 集 / 1 source；中性 1）" in digest
    assert "宏觀關鍵字：" in digest
    assert "降息" in digest
    assert "美元" in digest
    assert "狀態：成功分析 3 集，失敗需確認 0 項，預估成本 $0.123456" in digest
    assert "## 已檢查 Podcast Sources" in digest


def test_build_daily_digest_includes_empty_partial_failure_and_warnings(monkeypatch):
    monkeypatch.setenv("EPISODE_WARNING_COUNT", "0")
    monkeypatch.setenv("COST_WARNING_USD", "0.01")
    episode = sample_episode("Feed A", "AI Bull", "guid-1", "2026-06-17")

    digest = pd.build_local_daily_digest(
        episode.pub_dt.date(),
        [(episode, radar_summary("AI 伺服器", "偏多", "台積電"))],
        cost_tracker=FakeCostTracker(0.02),
        checked_sources=["Feed A", "Feed B"],
        no_new_sources=["Feed B"],
        processing_errors=[pd.ProcessingError("Feed C", "", "rss", "RSS exploded")],
    )

    assert "## 警示" in digest
    assert "今日處理集數 1 超過警示門檻 0" in digest
    assert "今日預估成本 $0.020000 超過警示門檻 $0.010000" in digest
    assert "## 無新集數\n\n- Feed B" in digest
    assert "## 失敗需人工確認\n\n- Feed C - (no episode) [rss]: RSS exploded" in digest


def test_build_daily_digest_empty_day_lists_checked_sources():
    digest = pd.build_local_daily_digest(
        datetime.fromisoformat("2026-06-17T08:00:00+08:00").date(),
        [],
        checked_sources=["Feed A", "Feed B"],
        no_new_sources=["Feed A", "Feed B"],
    )

    assert "成功分析 0 集" in digest
    assert "今天沒有成功產生新的 Episode Analysis。" in digest
    assert "## 無新集數\n\n- Feed A\n- Feed B" in digest
    assert "## 已檢查 Podcast Sources\n\n- Feed A\n- Feed B" in digest


def test_summarize_episode_prompt_uses_investment_note_framework(monkeypatch):
    captured = {}

    def fake_call_openai_chat(client, model, messages, temperature=0.2, cost_tracker=None, purpose="chat"):
        captured["prompt"] = messages[1]["content"]
        return "analysis"

    monkeypatch.setattr(pd, "call_openai_chat", fake_call_openai_chat)

    result = pd.summarize_episode(
        object(),
        sample_episode("Good Feed", "Episode 1", "guid-1", "2026-06-17"),
        "transcript",
    )

    prompt = captured["prompt"]
    assert result == "analysis"
    assert "# Role" in prompt
    assert "資深台股/美股投資人" in prompt
    assert "題材與公司綁定" in prompt
    assert "**🏷️ 標籤：**" in prompt
    assert "### 1. 核心產業與題材觀察" in prompt
    assert "### 3. 後續需追蹤的 Checkpoints 🎯" in prompt
    assert "Podcast：Good Feed" in prompt
    assert "標題：Episode 1" in prompt
    assert "下方提供的內容：\ntranscript" in prompt


def test_daily_flow_summarizes_each_episode_independently(isolated_paths, fake_openai, monkeypatch):
    first = sample_episode("Good Feed", "Episode 1", "guid-1", "2026-06-17")
    second = sample_episode("Good Feed", "Episode 2", "guid-2", "2026-06-17")
    config = sample_config()
    config["sources"] = [config["sources"][0]]
    summarized: list[str] = []
    daily_prompt = {}

    monkeypatch.setattr(pd, "parse_rss", lambda source, tz: [first, second])
    monkeypatch.setattr(pd, "transcribe_episode", lambda client, ep, max_mb, cost_tracker=None, run_logger=None: ep.guid)

    def summarize_episode(client, episode, transcript, cost_tracker=None):
        summarized.append(episode.guid)
        return f"summary for {episode.title} from {transcript}"

    monkeypatch.setattr(pd, "summarize_episode", summarize_episode)

    def daily_digest_chat(*args, **kwargs):
        daily_prompt["content"] = kwargs["messages"][1]["content"] if "messages" in kwargs else args[2][1]["content"]
        return "# Digest\n\nmodel daily digest"

    monkeypatch.setattr(pd, "call_openai_chat", daily_digest_chat)

    result = pd.run_daily_digest(sample_args(), config, ZoneInfo("Asia/Taipei"))

    digest = (pd.OUTPUT_DIR / "2026-06-17.txt").read_text(encoding="utf-8")
    assert result == 0
    assert summarized == ["guid-1", "guid-2"]
    assert "model daily digest" in digest
    assert "summary for Episode 1 from guid-1" in daily_prompt["content"]
    assert "summary for Episode 2 from guid-2" in daily_prompt["content"]


def test_daily_flow_records_model_generated_digest_costs_without_dry_run_state(
    isolated_paths, fake_openai, monkeypatch
):
    first = sample_episode("Good Feed", "Episode 1", "guid-1", "2026-06-17")
    second = sample_episode("Good Feed", "Episode 2", "guid-2", "2026-06-17")
    config = sample_config()
    config["sources"] = [config["sources"][0]]
    call_purposes = []

    monkeypatch.setattr(pd, "parse_rss", lambda source, tz: [first, second])
    monkeypatch.setattr(pd, "transcribe_episode", lambda client, ep, max_mb, cost_tracker=None, run_logger=None: ep.title)

    def fake_chat(client, model, messages, temperature=0.2, cost_tracker=None, purpose="chat"):
        call_purposes.append(purpose)
        if cost_tracker:
            cost_tracker.add_chat(
                model=model,
                usage=types.SimpleNamespace(prompt_tokens=100, completion_tokens=50, total_tokens=150),
                purpose=purpose,
            )
        if purpose == "daily_digest":
            return "# Model Daily Digest\n\nfinal digest"
        return f"analysis from {messages[1]['content'][:20]}"

    monkeypatch.setattr(pd, "call_openai_chat", fake_chat)

    result = pd.run_daily_digest(sample_args(), config, ZoneInfo("Asia/Taipei"))

    digest = (pd.OUTPUT_DIR / "2026-06-17.txt").read_text(encoding="utf-8")
    cost = json.loads((pd.COST_DIR / "2026-06-17.json").read_text(encoding="utf-8"))
    assert result == 0
    assert call_purposes == ["episode_analysis", "episode_analysis", "daily_digest"]
    assert "final digest" in digest
    assert cost["costs"]["chat_estimated_usd_by_purpose"] == {
        "daily_digest": 0.000045,
        "episode_analysis": 0.00009,
    }
    assert [call["purpose"] for call in cost["costs"]["chat_calls"]] == call_purposes
    assert not pd.STATE_PATH.exists()
    assert pd.ANALYSIS_DB_PATH.exists()


def test_dry_run_checks_rss_only_without_openai_outputs_or_state(
    isolated_paths, fake_openai, monkeypatch, capsys
):
    monkeypatch.setattr(
        pd,
        "parse_rss",
        lambda source, tz: [sample_episode(source["name"], "Episode 1", f"{source['name']}-guid-1", "2026-06-17")],
    )
    monkeypatch.setattr(pd, "create_openai_client", lambda: pytest.fail("dry-run should not create OpenAI client"))
    monkeypatch.setattr(pd, "transcribe_episode", lambda *args, **kwargs: pytest.fail("dry-run should not transcribe"))
    monkeypatch.setattr(pd, "summarize_episode", lambda *args, **kwargs: pytest.fail("dry-run should not summarize"))
    monkeypatch.setattr(pd, "build_daily_digest", lambda *args, **kwargs: pytest.fail("dry-run should not build digest"))

    result = pd.run_daily_digest(sample_args(dry_run=True), sample_config(), ZoneInfo("Asia/Taipei"))

    out = capsys.readouterr().out
    assert result == 0
    assert "--- DRY RUN RSS CHECK ---" in out
    assert "Checked sources: 2" in out
    assert "Matching episodes: 2" in out
    assert "Good Feed: Episode 1" in out
    assert "Bad Feed: Episode 1" in out
    assert not pd.STATE_PATH.exists()
    assert not pd.ANALYSIS_DB_PATH.exists()
    assert not (pd.OUTPUT_DIR / "2026-06-17.txt").exists()
    assert not (pd.COST_DIR / "2026-06-17.json").exists()


def test_dry_run_send_email_only_runs_rss_check_without_smtp_or_state(
    isolated_paths, fake_openai, monkeypatch, capsys
):
    episode = sample_episode("Good Feed", "Episode 1", "guid-1", "2026-06-17")
    sent = {"called": False}

    monkeypatch.setattr(pd, "parse_rss", lambda source, tz: [episode])
    monkeypatch.setattr(pd, "create_openai_client", lambda: pytest.fail("dry-run should not create OpenAI client"))
    monkeypatch.setattr(pd, "transcribe_episode", lambda *args, **kwargs: pytest.fail("dry-run should not transcribe"))
    monkeypatch.setattr(pd, "summarize_episode", lambda *args, **kwargs: pytest.fail("dry-run should not summarize"))
    monkeypatch.setattr(pd, "call_openai_chat", lambda *args, **kwargs: pytest.fail("dry-run should not call OpenAI"))
    monkeypatch.setattr(pd, "send_email", lambda config, subject, body: sent.update(called=True))

    result = pd.run_daily_digest(sample_args(dry_run=True, send_email=True), sample_config(), ZoneInfo("Asia/Taipei"))

    out = capsys.readouterr().out
    assert result == 0
    assert "--- DRY RUN RSS CHECK ---" in out
    assert "--send-email ignored during dry-run RSS check." in out
    assert "--- DRY RUN EMAIL PREVIEW ---" not in out
    assert sent["called"] is False
    assert not pd.STATE_PATH.exists()
    assert not pd.ANALYSIS_DB_PATH.exists()


def test_send_email_empty_day_lists_checked_sources_without_openai(isolated_paths, monkeypatch):
    config = sample_config()
    sent = {}

    monkeypatch.setitem(sys.modules, "openai", None)
    monkeypatch.setattr(pd, "parse_rss", lambda source, tz: [])

    def send_email(config, subject, body, **kwargs):
        sent["subject"] = subject
        sent["body"] = body
        sent["recipient_override"] = kwargs.get("recipient_override")

    monkeypatch.setattr(pd, "send_email", send_email)

    result = pd.run_daily_digest(sample_args(send_email=True), config, ZoneInfo("Asia/Taipei"))

    assert result == 0
    assert sent["subject"] == "財經Podcast追蹤器 2026-06-17"
    assert sent["recipient_override"] == "administrator@example.test"
    assert "## KOL 共識雷達" in sent["body"]
    assert "成功分析 0 集" in sent["body"]
    assert "## 無新集數" in sent["body"]
    assert "- Good Feed" in sent["body"]
    assert "- Bad Feed" in sent["body"]
    assert not pd.STATE_PATH.exists()
    with sqlite3.connect(pd.ANALYSIS_DB_PATH) as connection:
        digest_row = connection.execute(
            """
            SELECT digest_date, checked_sources_json, no_new_sources_json,
                   email_subject, email_status
            FROM daily_digests
            """
        ).fetchone()
        item_count = connection.execute("SELECT COUNT(*) FROM daily_digest_items").fetchone()[0]
    assert digest_row[0] == "2026-06-17"
    assert json.loads(digest_row[1]) == ["Good Feed", "Bad Feed"]
    assert json.loads(digest_row[2]) == ["Good Feed", "Bad Feed"]
    assert digest_row[3] == "財經Podcast追蹤器 2026-06-17"
    assert digest_row[4] == "administrator_delivered"
    assert item_count == 0
    store = pd.create_analysis_store()
    assert store.get_daily_digest_delivery(
        digest_date="2026-06-17",
        audience=pd.DAILY_DIGEST_AUDIENCE_ADMINISTRATOR,
    ).status == "delivered"
    assert store.get_daily_digest_delivery(
        digest_date="2026-06-17",
        audience=pd.DAILY_DIGEST_AUDIENCE_SUBSCRIBER,
    ).status == "not_applicable"


def test_administrator_setting_is_required_only_when_administrator_route_is_used(
    isolated_paths, monkeypatch
):
    monkeypatch.delenv("ADMINISTRATOR_EMAIL")
    monkeypatch.setattr(pd, "parse_rss", lambda source, tz: [])
    sent = {"called": False}
    monkeypatch.setattr(
        pd,
        "send_email",
        lambda *args, **kwargs: sent.update(called=True),
    )

    with pytest.raises(RuntimeError, match="ADMINISTRATOR_EMAIL"):
        pd.run_daily_digest(
            sample_args(send_email=True),
            sample_config(),
            ZoneInfo("Asia/Taipei"),
        )

    assert sent["called"] is False
    delivery = pd.create_analysis_store().get_daily_digest_delivery(
        digest_date="2026-06-17",
        audience="administrator",
    )
    assert delivery.status == "failed"
    assert delivery.error == "Administrator email configuration is missing or invalid."


def test_administrator_email_uses_only_override_in_headers_and_smtp_envelope(
    isolated_paths, monkeypatch
):
    captured = {}

    class FakeSMTP:
        def __init__(self, host, port):
            pass

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def login(self, user, password):
            pass

        def send_message(self, message, **kwargs):
            captured["message"] = message
            captured["kwargs"] = kwargs

    monkeypatch.setenv("SMTP_USER", "sender@example.test")
    monkeypatch.setenv("SMTP_PASSWORD", "secret")
    monkeypatch.setattr(pd.smtplib, "SMTP_SSL", FakeSMTP)

    pd.send_email(
        sample_config(),
        "Administrator alert",
        "body",
        recipient_override="administrator@example.test",
    )

    message = captured["message"]
    assert message["To"] == "administrator@example.test"
    assert message["Cc"] is None
    assert message["Bcc"] is None
    assert captured["kwargs"]["to_addrs"] == ["administrator@example.test"]
    assert captured["kwargs"]["from_addr"] == "sender@example.test"


def test_manual_resend_uses_stored_digest_once_without_regeneration(
    isolated_paths, monkeypatch
):
    store = pd.create_analysis_store()
    analysis_id = store.save_episode_analysis(
        pd.EpisodeAnalysisRecord(
            episode=sample_episode("Good Feed", "Episode", "resend-guid", "2026-06-17"),
            analysis_text="stored analysis",
            analysis_created_at=datetime.fromisoformat("2026-06-17T09:00:00+08:00"),
            summary_source="transcript",
            digest_date="2026-06-17",
        )
    )
    store.save_daily_digest(
        pd.DailyDigestRecord(
            digest_date="2026-06-17",
            generated_at=datetime.fromisoformat("2026-06-17T10:00:00+08:00"),
            digest_markdown="# Stored Digest",
            checked_sources=["Good Feed"],
            no_new_sources=[],
            errors=[],
            episode_analysis_ids=[analysis_id],
            email_subject="財經Podcast追蹤器 2026-06-17",
            email_status="administrator_delivered",
        )
    )
    store.update_daily_digest_delivery(
        digest_date="2026-06-17",
        audience="subscriber",
        status="pending_manual_release",
        reason="transcription_failure",
    )
    sent = []
    monkeypatch.setattr(pd, "create_analysis_store", lambda: store)
    monkeypatch.setattr(pd, "parse_rss", lambda *args, **kwargs: pytest.fail("must not fetch RSS"))
    monkeypatch.setattr(
        pd,
        "create_openai_client",
        lambda: pytest.fail("must not create OpenAI client"),
    )
    monkeypatch.setattr(pd, "send_email", lambda config, subject, body: sent.append((subject, body)))
    args = argparse.Namespace(
        resend_digest="2026-06-17",
        dry_run=False,
        send_email=True,
    )

    assert pd.run_resend_daily_digest_command(
        args,
        sample_config(),
        ZoneInfo("Asia/Taipei"),
    ) == 0
    assert sent == [("[補寄] 財經Podcast追蹤器 2026-06-17", "# Stored Digest")]
    delivery = store.get_daily_digest_delivery(
        digest_date="2026-06-17",
        audience="subscriber",
    )
    assert delivery.status == "delivered"

    with pytest.raises(RuntimeError, match="already complete"):
        pd.run_resend_daily_digest_command(
            args,
            sample_config(),
            ZoneInfo("Asia/Taipei"),
        )
    assert len(sent) == 1


def test_manual_resend_refuses_digest_with_unresolved_transcription_failure(
    isolated_paths, monkeypatch
):
    store = pd.create_analysis_store()
    analysis_id = store.save_episode_analysis(
        pd.EpisodeAnalysisRecord(
            episode=sample_episode("Good Feed", "Episode", "failed-resend-guid", "2026-06-17"),
            analysis_text="stored analysis",
            analysis_created_at=datetime.fromisoformat("2026-06-17T09:00:00+08:00"),
            summary_source="transcript",
            digest_date="2026-06-17",
        )
    )
    store.save_daily_digest(
        pd.DailyDigestRecord(
            digest_date="2026-06-17",
            generated_at=datetime.fromisoformat("2026-06-17T10:00:00+08:00"),
            digest_markdown="# Stored Digest",
            checked_sources=["Good Feed"],
            no_new_sources=[],
            errors=[{"stage": "transcription", "reason": "failed"}],
            episode_analysis_ids=[analysis_id],
            email_subject="財經Podcast追蹤器 2026-06-17",
            email_status="administrator_delivered",
        )
    )
    monkeypatch.setattr(pd, "create_analysis_store", lambda: store)
    monkeypatch.setattr(pd, "send_email", lambda *args, **kwargs: pytest.fail("must not send"))

    with pytest.raises(RuntimeError, match="unresolved transcription failure"):
        pd.run_resend_daily_digest_command(
            argparse.Namespace(
                resend_digest="2026-06-17",
                dry_run=False,
                send_email=True,
            ),
            sample_config(),
            ZoneInfo("Asia/Taipei"),
        )


def test_send_email_encodes_non_ascii_subject(isolated_paths, monkeypatch):
    captured = {}

    class FakeSMTP:
        def __init__(self, host, port):
            captured["host"] = host
            captured["port"] = port

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def login(self, user, password):
            captured["login"] = (user, password)

        def ehlo(self):
            captured["ehlo"] = True

        def has_extn(self, name):
            return False

        def send_message(self, message):
            captured["message"] = message

    monkeypatch.setenv("SMTP_HOST", "smtp.example.test")
    monkeypatch.setenv("SMTP_PORT", "465")
    monkeypatch.setenv("SMTP_USER", "sender@example.test")
    monkeypatch.setenv("SMTP_PASSWORD", "secret")
    monkeypatch.setattr(pd.smtplib, "SMTP_SSL", FakeSMTP)

    pd.send_email(sample_config(), "[Podcast] KOL 共識雷達測試 2026-06-26", "body")

    message = captured["message"]
    raw = message.as_string()
    assert message.is_multipart()
    assert message["Bcc"] == "audit@example.test, archive@example.test"
    assert "Subject: [Podcast] KOL =?utf-8?" in raw
    assert "[Podcast] KOL 共識雷達測試" not in raw
    assert "????" not in raw
    assert "charset=\"utf-8\"" in raw


def test_send_email_encodes_subject_even_when_smtputf8_available(isolated_paths, monkeypatch):
    captured = {}

    class FakeSMTP:
        def __init__(self, host, port):
            captured["host"] = host
            captured["port"] = port

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def login(self, user, password):
            captured["login"] = (user, password)

        def ehlo(self):
            captured["ehlo"] = True

        def has_extn(self, name):
            return name.lower() == "smtputf8"

        def send_message(self, message, mail_options=None):
            captured["message"] = message
            captured["mail_options"] = mail_options

    monkeypatch.setenv("SMTP_HOST", "smtp.example.test")
    monkeypatch.setenv("SMTP_PORT", "465")
    monkeypatch.setenv("SMTP_USER", "sender@example.test")
    monkeypatch.setenv("SMTP_PASSWORD", "secret")
    monkeypatch.setattr(pd.smtplib, "SMTP_SSL", FakeSMTP)

    pd.send_email(sample_config(), "[Podcast] KOL 共識雷達測試 2026-06-26", "body")

    message = captured["message"]
    raw = message.as_string()
    assert "Subject: [Podcast] KOL =?utf-8?" in raw
    assert "[Podcast] KOL 共識雷達測試" not in raw
    assert "????" not in raw
    assert captured["mail_options"] is None
    assert message.get_content_type() == "multipart/alternative"


def test_send_email_includes_html_alternative(isolated_paths, monkeypatch):
    captured = {}

    class FakeSMTP:
        def __init__(self, host, port):
            pass

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def login(self, user, password):
            pass

        def ehlo(self):
            pass

        def has_extn(self, name):
            return False

        def send_message(self, message):
            captured["message"] = message

    monkeypatch.setenv("SMTP_HOST", "smtp.example.test")
    monkeypatch.setenv("SMTP_PORT", "465")
    monkeypatch.setenv("SMTP_USER", "sender@example.test")
    monkeypatch.setenv("SMTP_PASSWORD", "secret")
    monkeypatch.setattr(pd.smtplib, "SMTP_SSL", FakeSMTP)

    body = "# KOL 共識雷達\n\n## 今日摘要\n- AI 伺服器"
    pd.send_email(sample_config(), "[Podcast] KOL Consensus Radar 2026-06-25", body)

    message = captured["message"]
    assert message.is_multipart()
    parts = message.get_payload()
    assert parts[0].get_content_type() == "text/plain"
    assert parts[1].get_content_type() == "text/html"
    html = parts[1].get_content()
    assert "<h2>KOL 共識雷達</h2>" in html
    assert "<li>AI 伺服器</li>" in html
    assert "background: #f6f7fb" in html
    assert "max-width: 1024px" in html
    assert "KOL 共識雷達與節目分析整理" not in html


def test_email_html_highlights_company_topic_section():
    body = (
        "# Podcast 財經摘要 - 2026-07-07\n\n"
        "## 三、公司\n\n"
        "題材:AI伺服器平台時程與供應鏈重估\n"
        "相關公司:\n"
        "輝達:管理層否認新平台延後。中性（[1]兆華與股惑仔）\n"
        "AMD:替代方案與分散供應鏈需求可能提升。偏多\n\n"
        "題材:風險修正\n"
        "相關公司:\n"
        "高估值族群:漲多後修正壓力升高。看空\n"
        "## 四、逐集摘要\n"
        "- done\n"
    )

    html = pd.build_email_html("subject", body)

    assert 'class="company-topic-card"' in html
    assert '<span class="field-label">題材</span>' in html
    assert '<span class="topic-name">AI伺服器平台時程與供應鏈重估</span>' in html
    assert '<p class="related-company-label">相關公司</p>' in html
    assert '<span class="company-name">輝達</span>' in html
    assert '<span class="company-analysis">管理層否認新平台延後（[1]兆華與股惑仔）</span>' in html
    assert '<span class="stance-badge stance-neutral">● 中性</span>' in html
    assert '<span class="company-name">AMD</span>' in html
    assert '<span class="stance-badge stance-bullish">▲ 中性偏多</span>' in html
    assert '<span class="stance-badge stance-bearish">▼▼▼ 看空</span>' in html


def test_daily_flow_persists_episode_analysis_to_sqlite(isolated_paths, fake_openai, monkeypatch):
    episode = sample_episode("Good Feed", "Episode 1", "guid-1", "2026-06-17")
    config = sample_config()
    config["sources"] = [config["sources"][0]]

    monkeypatch.setattr(pd, "parse_rss", lambda source, tz: [episode])
    monkeypatch.setattr(pd, "transcribe_episode", lambda client, ep, max_mb, cost_tracker=None, run_logger=None: "transcript")
    monkeypatch.setattr(
        pd,
        "summarize_episode",
        lambda client, ep, transcript, cost_tracker=None: (
            "* **【AI 伺服器】**\n"
            "  * **語氣：** 偏多\n"
            "  * **產業：** 半導體\n"
            "  * **宏觀：** 降息\n"
            "  * **邏輯 / 現況：** AI server demand\n"
            "  * **涉及標的：**\n"
            "    * [台積電]：CoWoS demand\n"
        ),
    )
    monkeypatch.setattr(pd, "build_daily_digest", lambda client, target, episode_summaries, cost_tracker=None, **kwargs: "# Digest")

    result = pd.run_daily_digest(sample_args(), config, ZoneInfo("Asia/Taipei"))

    assert result == 0
    with sqlite3.connect(pd.ANALYSIS_DB_PATH) as connection:
        episode_row = connection.execute(
            "SELECT episode_key, podcast_source, title FROM episodes"
        ).fetchone()
        analysis_row = connection.execute(
            """
            SELECT episode_key, analysis_text, summary_source, digest_date, digest_path, cost_path, metadata_json
            FROM episode_analyses
            """
        ).fetchone()
        digest_row = connection.execute(
            """
            SELECT digest_date, digest_markdown, checked_sources_json, no_new_sources_json,
                   errors_json, output_path, cost_path, cost_metadata_json,
                   email_subject, email_status
            FROM daily_digests
            """
        ).fetchone()
        digest_item_rows = connection.execute(
            """
            SELECT ddi.episode_analysis_id
            FROM daily_digest_items ddi
            JOIN episode_analyses ea ON ea.id = ddi.episode_analysis_id
            ORDER BY ddi.position
            """
        ).fetchall()

    assert episode_row == ("Good Feed:guid-1", "Good Feed", "Episode 1")
    assert analysis_row[0] == "Good Feed:guid-1"
    assert "AI server demand" in analysis_row[1]
    assert analysis_row[2:4] == ("transcript", "2026-06-17")
    assert analysis_row[4].endswith("2026-06-17.txt")
    assert analysis_row[5].endswith("2026-06-17.json")
    signals = json.loads(analysis_row[6])["kol_radar_signals"]
    assert signals["topics"][0]["name"] == "AI 伺服器"
    assert signals["topics"][0]["stance"] == "bullish"
    assert signals["companies"][0]["name"] == "台積電"
    assert signals["industries"] == ["半導體"]
    assert "降息" in signals["macro_keywords"]

    assert digest_row[0] == "2026-06-17"
    assert digest_row[1] == "# Digest"
    assert json.loads(digest_row[2]) == ["Good Feed"]
    assert json.loads(digest_row[3]) == []
    assert json.loads(digest_row[4]) == []
    assert digest_row[5].endswith("2026-06-17.txt")
    assert digest_row[6].endswith("2026-06-17.json")
    assert json.loads(digest_row[7])["episodes_summarized"] == 1
    assert digest_row[8] == "財經Podcast追蹤器 2026-06-17"
    assert digest_row[9] == "not_requested"
    assert len(digest_item_rows) == 1


def test_daily_flow_uses_analysis_store_instead_of_processed_state_for_deduplication(
    isolated_paths, fake_openai, monkeypatch
):
    episode = sample_episode("Good Feed", "Episode 1", "guid-1", "2026-06-17")
    config = sample_config()
    config["sources"] = [config["sources"][0]]
    pd.save_json(
        pd.STATE_PATH,
        {
            "processed": {
                episode.key: {
                    "source": episode.source_name,
                    "title": episode.title,
                    "guid": episode.guid,
                    "processed_at": "2026-06-17T09:00:00+08:00",
                }
            }
        },
    )
    transcribed = []

    monkeypatch.setattr(pd, "parse_rss", lambda source, tz: [episode])
    monkeypatch.setattr(
        pd,
        "transcribe_episode",
        lambda client, ep, max_mb, cost_tracker=None, run_logger=None: (
            transcribed.append(ep.key) or "transcript"
        ),
    )
    monkeypatch.setattr(
        pd,
        "summarize_episode",
        lambda client, ep, transcript, cost_tracker=None: "fresh analysis",
    )
    monkeypatch.setattr(
        pd,
        "build_daily_digest",
        lambda client, target, episode_summaries, cost_tracker=None, **kwargs: "# Digest",
    )

    result = pd.run_daily_digest(sample_args(), config, ZoneInfo("Asia/Taipei"))

    assert result == 0
    assert transcribed == [episode.key]
    store = pd.EpisodeAnalysisStore(pd.ANALYSIS_DB_PATH)
    assert store.get_latest_successful_episode_analysis(episode.key).analysis_text == "fresh analysis"


def test_daily_flow_reuses_stored_analysis_in_digest_without_reprocessing(
    isolated_paths, fake_openai, monkeypatch
):
    existing = sample_episode("Good Feed", "Existing Episode", "guid-existing", "2026-06-17")
    new = sample_episode("Good Feed", "New Episode", "guid-new", "2026-06-17")
    config = sample_config()
    config["sources"] = [config["sources"][0]]
    store = pd.EpisodeAnalysisStore(pd.ANALYSIS_DB_PATH)
    existing_id = store.save_episode_analysis(
        pd.EpisodeAnalysisRecord(
            episode=existing,
            analysis_text="stored analysis",
            analysis_created_at=datetime.fromisoformat("2026-06-17T09:00:00+08:00"),
            summary_source="transcript",
            digest_date="2026-06-17",
        )
    )
    transcribed = []
    captured_summaries = []

    monkeypatch.setattr(pd, "parse_rss", lambda source, tz: [existing, new])
    monkeypatch.setattr(
        pd,
        "transcribe_episode",
        lambda client, ep, max_mb, cost_tracker=None, run_logger=None: (
            transcribed.append(ep.key) or "new transcript"
        ),
    )
    monkeypatch.setattr(
        pd,
        "summarize_episode",
        lambda client, ep, transcript, cost_tracker=None: "new analysis",
    )

    def build_digest(client, target, episode_summaries, cost_tracker=None, **kwargs):
        captured_summaries.extend(
            (episode.key, summary) for episode, summary in episode_summaries
        )
        return "# Digest"

    monkeypatch.setattr(pd, "build_daily_digest", build_digest)

    result = pd.run_daily_digest(sample_args(), config, ZoneInfo("Asia/Taipei"))

    assert result == 0
    assert transcribed == [new.key]
    assert captured_summaries == [
        (existing.key, "stored analysis"),
        (new.key, "new analysis"),
    ]
    digest = store.get_daily_digest("2026-06-17")
    assert digest.episode_analysis_ids[0] == existing_id
    assert len(digest.episode_analysis_ids) == 2


def test_run_without_send_email_does_not_write_state(isolated_paths, fake_openai, monkeypatch):
    episode = sample_episode("Good Feed", "Episode 1", "guid-1", "2026-06-17")
    config = sample_config()
    config["sources"] = [config["sources"][0]]

    monkeypatch.setattr(pd, "parse_rss", lambda source, tz: [episode])
    monkeypatch.setattr(pd, "transcribe_episode", lambda client, ep, max_mb, cost_tracker=None, run_logger=None: "transcript")
    monkeypatch.setattr(pd, "summarize_episode", lambda client, ep, transcript, cost_tracker=None: "summary")
    monkeypatch.setattr(pd, "build_daily_digest", lambda client, target, episode_summaries, cost_tracker=None, **kwargs: "# Digest")

    result = pd.run_daily_digest(sample_args(), config, ZoneInfo("Asia/Taipei"))

    assert result == 0
    assert not pd.STATE_PATH.exists()


def test_send_email_success_writes_delivery_state(isolated_paths, fake_openai, monkeypatch):
    episode = sample_episode("Good Feed", "Episode 1", "guid-1", "2026-06-17")
    config = sample_config()
    config["sources"] = [config["sources"][0]]
    sent = {}

    monkeypatch.setattr(pd, "parse_rss", lambda source, tz: [episode])
    monkeypatch.setattr(pd, "transcribe_episode", lambda client, ep, max_mb, cost_tracker=None, run_logger=None: "transcript")
    monkeypatch.setattr(pd, "summarize_episode", lambda client, ep, transcript, cost_tracker=None: "summary")
    monkeypatch.setattr(pd, "build_daily_digest", lambda client, target, episode_summaries, cost_tracker=None, **kwargs: "# Digest")

    def send_email(config, subject, body):
        sent["subject"] = subject
        sent["body"] = body

    monkeypatch.setattr(pd, "send_email", send_email)

    result = pd.run_daily_digest(sample_args(send_email=True), config, ZoneInfo("Asia/Taipei"))

    assert result == 0
    assert sent["subject"] == "財經Podcast追蹤器 2026-06-17"
    state = json.loads(pd.STATE_PATH.read_text(encoding="utf-8"))
    entry = state["processed"]["Good Feed:guid-1"]
    assert entry["summary_source"] == "transcript"
    assert entry["digest_date"] == "2026-06-17"
    assert entry["delivery_status"] == "delivered"
    assert "emailed_at" in entry


def test_send_email_failure_prevents_state_update(isolated_paths, fake_openai, monkeypatch):
    episode = sample_episode("Good Feed", "Episode 1", "guid-1", "2026-06-17")
    config = sample_config()
    config["sources"] = [config["sources"][0]]

    monkeypatch.setattr(pd, "parse_rss", lambda source, tz: [episode])
    monkeypatch.setattr(pd, "transcribe_episode", lambda client, ep, max_mb, cost_tracker=None, run_logger=None: "transcript")
    monkeypatch.setattr(pd, "summarize_episode", lambda client, ep, transcript, cost_tracker=None: "summary")
    monkeypatch.setattr(pd, "build_daily_digest", lambda client, target, episode_summaries, cost_tracker=None, **kwargs: "# Digest")
    monkeypatch.setattr(pd, "send_email", lambda config, subject, body: (_ for _ in ()).throw(RuntimeError("SMTP exploded")))

    with pytest.raises(RuntimeError, match="SMTP exploded"):
        pd.run_daily_digest(sample_args(send_email=True), config, ZoneInfo("Asia/Taipei"))

    assert not pd.STATE_PATH.exists()
    assert (pd.OUTPUT_DIR / "2026-06-17.txt").exists()
    assert (pd.COST_DIR / "2026-06-17.json").exists()


def test_send_telegram_file_posts_file_attachment(tmp_path, monkeypatch):
    attachment = tmp_path / "analysis.txt"
    attachment.write_text("analysis body", encoding="utf-8")
    captured = {}

    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "telegram-token")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "123456")

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, traceback):
            return False

        def read(self):
            return b'{"ok":true}'

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["headers"] = dict(request.header_items())
        captured["body"] = request.data
        captured["timeout"] = timeout
        return FakeResponse()

    monkeypatch.setattr(pd.urllib.request, "urlopen", fake_urlopen)

    pd.send_telegram_file(attachment, caption="analysis ready")

    body = captured["body"]
    assert captured["url"] == "https://api.telegram.org/bottelegram-token/sendDocument"
    assert captured["timeout"] == 120
    assert captured["headers"]["Content-type"].startswith("multipart/form-data; boundary=")
    assert b'name="chat_id"' in body
    assert b"123456" in body
    assert b'name="caption"' in body
    assert b"analysis ready" in body
    assert b'name="document"; filename="analysis.txt"' in body
    assert b"analysis body" in body


def test_main_sends_single_telegram_file_without_loading_config(tmp_path, monkeypatch, capsys):
    attachment = tmp_path / "analysis.txt"
    attachment.write_text("analysis body", encoding="utf-8")
    sent = {}

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "podcast_digest.py",
            "--send-telegram-file",
            str(attachment),
            "--telegram-caption",
            "analysis ready",
        ],
    )

    def send_telegram_file(file_path, caption=""):
        sent["file_path"] = file_path
        sent["caption"] = caption

    monkeypatch.setattr(pd, "send_telegram_file", send_telegram_file)

    result = pd.main()

    assert result == 0
    assert sent == {"file_path": attachment, "caption": "analysis ready"}
    assert f"Telegram file sent: {attachment}" in capsys.readouterr().out


def test_main_backfills_analysis_artifacts_without_openai(tmp_path, monkeypatch, capsys):
    config_path = tmp_path / "sources.json"
    config_path.write_text(
        json.dumps(
            {
                "timezone": "Asia/Taipei",
                "email": {"recipient": "reader@example.test"},
                "sources": [{"name": "Good Feed", "type": "podcast_rss", "url": "https://example.test/rss.xml"}],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    data_dir = tmp_path / "data"
    (data_dir / "digests").mkdir(parents=True)
    (data_dir / "digests" / "2026-06-17.txt").write_text(
        "### Good Feed - Episode 1\n\nepisode analysis",
        encoding="utf-8",
    )
    pd.save_json(
        data_dir / "state.json",
        {
            "processed": {
                "Good Feed:guid-1": {
                    "source": "Good Feed",
                    "title": "Episode 1",
                    "guid": "guid-1",
                    "processed_at": "2026-06-17T09:00:00+08:00",
                    "digest_date": "2026-06-17",
                    "summary_source": "transcript",
                }
            }
        },
    )
    single_analysis_path = data_dir / "digests" / "good-feed-single-analysis.txt"
    single_analysis_path.write_text("single episode analysis", encoding="utf-8")
    pd.save_json(
        data_dir / "costs" / "good-feed-single-cost.json",
        {
            "episode": {
                "source": "Good Feed",
                "title": "Single Episode",
                "guid": "guid-single",
                "pub_dt": "2026-06-17T10:00:00+08:00",
            },
            "artifacts": {"analysis_path": str(single_analysis_path)},
            "costs": {},
        },
    )
    monkeypatch.setattr(pd, "DATA_DIR", data_dir)
    monkeypatch.setattr(pd, "ANALYSIS_DB_PATH", data_dir / "podcast_tracker.db")
    monkeypatch.setitem(sys.modules, "openai", None)
    monkeypatch.setattr(sys, "argv", ["podcast_digest.py", "--config", str(config_path), "--backfill-analyses"])

    result = pd.main()

    assert result == 0
    assert "Backfilled episode analyses: imported=2, skipped=0" in capsys.readouterr().out
    with sqlite3.connect(data_dir / "podcast_tracker.db") as connection:
        count = connection.execute("SELECT COUNT(*) FROM episode_analyses").fetchone()[0]
    assert count == 2


def test_main_generates_empty_scheduled_synthesis_without_openai(tmp_path, monkeypatch, capsys):
    config_path = tmp_path / "sources.json"
    config_path.write_text(
        json.dumps(
            {
                "timezone": "Asia/Taipei",
                "email": {"recipient": "reader@example.test"},
                "sources": [{"name": "Good Feed", "type": "podcast_rss", "url": "https://example.test/rss.xml"}],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    data_dir = tmp_path / "data"
    monkeypatch.setattr(pd, "DATA_DIR", data_dir)
    monkeypatch.setattr(pd, "ANALYSIS_DB_PATH", data_dir / "podcast_tracker.db")
    monkeypatch.setattr(pd, "SYNTHESIS_OUTPUT_DIR", data_dir / "synthesis_reports")
    monkeypatch.setattr(pd, "LOG_DIR", data_dir / "logs")
    monkeypatch.setitem(sys.modules, "openai", None)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "podcast_digest.py",
            "--config",
            str(config_path),
            "--generate-synthesis",
            "scheduled",
            "--synthesis-generated-at",
            "2026-06-22T08:00:00+08:00",
        ],
    )

    result = pd.main()

    assert result == 0
    assert "Synthesis report written: status=empty" in capsys.readouterr().out
    reports = pd.EpisodeAnalysisStore(data_dir / "podcast_tracker.db").list_synthesis_reports()
    assert reports[0].status == "empty"
    assert reports[0].input_analysis_count == 0
    assert reports[0].output_path.exists()


def test_scheduled_synthesis_dry_run_does_not_create_db_or_send_email(isolated_paths, monkeypatch, capsys):
    sent = {"called": False}
    args = argparse.Namespace(
        config=Path("config/sources.json"),
        dry_run=True,
        send_email=True,
        synthesis_generated_at="2026-06-22T08:00:00+08:00",
        synthesis_period_start=None,
        synthesis_period_end=None,
        synthesis_report_type=None,
    )

    monkeypatch.setattr(pd, "create_openai_client", lambda: (_ for _ in ()).throw(AssertionError("no model call")))
    monkeypatch.setattr(pd, "send_email", lambda config, subject, body: sent.update(called=True))

    result = pd.run_synthesis_command(args, ZoneInfo("Asia/Taipei"))

    out = capsys.readouterr().out
    assert result == 0
    assert "--- DRY RUN SCHEDULED SYNTHESIS ---" in out
    assert "Input Analysis Count: 0" in out
    assert "--- DRY RUN SYNTHESIS EMAIL PREVIEW ---" in out
    assert sent["called"] is False
    assert not pd.ANALYSIS_DB_PATH.exists()
    log_files = list(pd.LOG_DIR.glob("*scheduled-synthesis-monday*.log"))
    assert len(log_files) == 1
    log_text = log_files[0].read_text(encoding="utf-8")
    assert "run_type=scheduled_synthesis" in log_text
    assert "scheduled synthesis dry run completed" in log_text


def test_scheduled_synthesis_send_email_delivers_empty_report(isolated_paths, monkeypatch):
    sent = {}
    config_path = isolated_paths / "sources.json"
    config_path.write_text(json.dumps(sample_config(), ensure_ascii=False), encoding="utf-8")
    args = argparse.Namespace(
        config=config_path,
        dry_run=False,
        send_email=True,
        synthesis_generated_at="2026-06-22T08:00:00+08:00",
        synthesis_period_start=None,
        synthesis_period_end=None,
        synthesis_report_type=None,
    )

    monkeypatch.setitem(sys.modules, "openai", None)
    monkeypatch.setattr(
        pd,
        "send_email",
        lambda config, subject, body: sent.update({"subject": subject, "body": body}),
    )

    result = pd.run_synthesis_command(args, ZoneInfo("Asia/Taipei"))

    assert result == 0
    assert sent["subject"] == "週一 Podcast 綜整 2026-06-18 至 2026-06-21"
    assert "本期沒有可綜整的逐集分析" in sent["body"]
    reports = pd.EpisodeAnalysisStore(pd.ANALYSIS_DB_PATH).list_synthesis_reports()
    assert reports[0].status == "empty"
    log_text = next(pd.LOG_DIR.glob("*scheduled-synthesis-monday*.log")).read_text(encoding="utf-8")
    assert "scheduled synthesis email delivered" in log_text


def test_synthesis_period_from_args_accepts_explicit_period():
    args = argparse.Namespace(
        synthesis_generated_at="2026-06-22T08:00:00+08:00",
        synthesis_period_start="2026-06-10T00:00:00+08:00",
        synthesis_period_end="2026-06-12T23:59:59+08:00",
        synthesis_report_type="ad-hoc",
    )

    period = pd.synthesis_period_from_args(args, ZoneInfo("Asia/Taipei"))

    assert period.report_type == "ad-hoc"
    assert period.period_start.isoformat() == "2026-06-10T00:00:00+08:00"
    assert period.period_end.isoformat() == "2026-06-12T23:59:59+08:00"
    assert period.generated_at.isoformat() == "2026-06-22T08:00:00+08:00"


def test_source_failure_logs_error_and_processes_other_source(isolated_paths, fake_openai, monkeypatch):
    episode = sample_episode("Good Feed", "Episode 1", "guid-1", "2026-06-17")

    def parse_rss(source, tz):
        if source["name"] == "Bad Feed":
            raise RuntimeError("RSS exploded")
        return [episode]

    monkeypatch.setattr(pd, "parse_rss", parse_rss)
    monkeypatch.setattr(pd, "transcribe_episode", lambda client, ep, max_mb, cost_tracker=None, run_logger=None: "transcript")
    monkeypatch.setattr(pd, "summarize_episode", lambda client, ep, transcript, cost_tracker=None: "summary")
    monkeypatch.setattr(pd, "build_daily_digest", lambda client, target, episode_summaries, cost_tracker=None, **kwargs: "# Digest\n\nsummary")
    monkeypatch.setattr(pd, "send_email", lambda config, subject, body, **kwargs: None)

    result = pd.run_daily_digest(sample_args(send_email=True), sample_config(), ZoneInfo("Asia/Taipei"))

    assert result == 0
    state = json.loads(pd.STATE_PATH.read_text(encoding="utf-8"))
    assert "Good Feed:guid-1" in state["processed"]
    digest = (pd.OUTPUT_DIR / "2026-06-17.txt").read_text(encoding="utf-8")
    assert "Bad Feed - (no episode) [rss]: RSS exploded" in digest
    cost = json.loads((pd.COST_DIR / "2026-06-17.json").read_text(encoding="utf-8"))
    assert cost["errors"][0]["source"] == "Bad Feed"
    assert cost["errors"][0]["stage"] == "rss"
    assert "source failed" in Path(cost["log_path"]).read_text(encoding="utf-8")


def test_daily_flow_logs_download_compression_and_transcription(isolated_paths, monkeypatch):
    episode = sample_episode("Good Feed", "Episode 1", "guid-1", "2026-06-17")
    config = sample_config()
    config["sources"] = [config["sources"][0]]
    monkeypatch.setitem(sys.modules, "openai", types.SimpleNamespace(OpenAI=fake_transcription_client))
    monkeypatch.setattr(pd, "parse_rss", lambda source, tz: [episode])
    monkeypatch.setattr(pd, "download_audio", lambda url, target: target.write_bytes(b"audio") or target)
    monkeypatch.setattr(pd, "compress_audio", lambda input_path, output_path: output_path.write_bytes(b"compressed") or output_path)
    monkeypatch.setattr(pd, "split_audio_if_needed", lambda audio_path, max_mb, segment_dir=None: [audio_path])
    monkeypatch.setattr(pd, "get_audio_duration_seconds", lambda audio_path: 60)
    monkeypatch.setattr(pd, "summarize_episode", lambda client, ep, transcript, cost_tracker=None: "summary")
    monkeypatch.setattr(pd, "build_daily_digest", lambda client, target, episode_summaries, cost_tracker=None, **kwargs: "# Digest")

    result = pd.run_daily_digest(sample_args(), config, ZoneInfo("Asia/Taipei"))

    assert result == 0
    cost = json.loads((pd.COST_DIR / "2026-06-17.json").read_text(encoding="utf-8"))
    log_text = Path(cost["log_path"]).read_text(encoding="utf-8")
    assert "[download] downloading audio" in log_text
    assert "[download] audio downloaded" in log_text
    assert "[compression] compressing audio" in log_text
    assert "[compression] audio compressed" in log_text
    assert "[transcription] transcribing episode" in log_text
    assert "run_type=daily_radar" in log_text


def test_episode_without_audio_requires_transcript_and_does_not_summarize(
    isolated_paths, fake_openai, monkeypatch
):
    episode = sample_episode("Good Feed", "Description Episode", "guid-description", "2026-06-17")
    episode.audio_url = None
    config = sample_config()
    config["sources"] = [config["sources"][0]]
    summarized = False

    monkeypatch.setattr(pd, "parse_rss", lambda source, tz: [episode])

    def summarize_episode(client, episode, transcript, cost_tracker=None):
        nonlocal summarized
        summarized = True
        return "must not be generated"

    monkeypatch.setattr(pd, "summarize_episode", summarize_episode)
    monkeypatch.setattr(
        pd,
        "build_daily_digest",
        lambda client, target, episode_summaries, cost_tracker=None, **kwargs: "# Digest",
    )
    monkeypatch.setattr(pd, "send_email", lambda config, subject, body, **kwargs: None)

    result = pd.run_daily_digest(sample_args(send_email=True), config, ZoneInfo("Asia/Taipei"))

    assert result == 0
    assert summarized is False
    state = json.loads(pd.STATE_PATH.read_text(encoding="utf-8"))
    failure = state["failed_episodes"]["Good Feed:guid-description"]
    assert failure["stage"] == "transcription"
    assert failure["attempts"] == 1
    assert failure["status"] == "retry_scheduled"
    assert "Good Feed:guid-description" not in state["processed"]
    digest = (pd.OUTPUT_DIR / "2026-06-17.txt").read_text(encoding="utf-8")
    assert "Description Episode [transcription]: Transcript is required for Episode Analysis" in digest
    with sqlite3.connect(pd.ANALYSIS_DB_PATH) as connection:
        assert connection.execute("SELECT COUNT(*) FROM episode_analyses").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM daily_digest_items").fetchone()[0] == 0


def test_transcription_failure_with_rich_description_does_not_summarize(
    isolated_paths, fake_openai, monkeypatch
):
    episode = sample_episode("Good Feed", "Fallback Episode", "guid-fallback", "2026-06-17")
    config = sample_config()
    config["sources"] = [config["sources"][0]]
    summarized = False

    monkeypatch.setattr(pd, "parse_rss", lambda source, tz: [episode])

    def transcribe_episode(client, ep, max_mb, cost_tracker=None, run_logger=None):
        raise RuntimeError("whisper exploded")

    def summarize_episode(client, episode, transcript, cost_tracker=None):
        nonlocal summarized
        summarized = True
        return "must not be generated"

    monkeypatch.setattr(pd, "transcribe_episode", transcribe_episode)
    monkeypatch.setattr(pd, "summarize_episode", summarize_episode)
    monkeypatch.setattr(
        pd,
        "build_daily_digest",
        lambda client, target, episode_summaries, cost_tracker=None, **kwargs: "# Digest",
    )

    monkeypatch.setattr(pd, "send_email", lambda config, subject, body, **kwargs: None)

    result = pd.run_daily_digest(sample_args(send_email=True), config, ZoneInfo("Asia/Taipei"))

    assert result == 0
    assert summarized is False
    state = json.loads(pd.STATE_PATH.read_text(encoding="utf-8"))
    failure = state["failed_episodes"]["Good Feed:guid-fallback"]
    assert failure["stage"] == "transcription"
    assert failure["attempts"] == 1
    assert failure["last_error"].startswith("Transcription failed (whisper exploded)")
    digest = (pd.OUTPUT_DIR / "2026-06-17.txt").read_text(encoding="utf-8")
    assert (
        "Fallback Episode [transcription]: Transcription failed (whisper exploded); transcript is required"
        in digest
    )
    cost = json.loads((pd.COST_DIR / "2026-06-17.json").read_text(encoding="utf-8"))
    assert cost["episodes_summarized"] == 0
    assert cost["errors"][0]["reason"] == (
        "Transcription failed (whisper exploded); transcript is required for Episode Analysis."
    )
    with sqlite3.connect(pd.ANALYSIS_DB_PATH) as connection:
        assert connection.execute("SELECT COUNT(*) FROM episode_analyses").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM daily_digest_items").fetchone()[0] == 0


def test_episode_without_transcript_or_description_requires_manual_confirmation(
    isolated_paths, fake_openai, monkeypatch
):
    failed = sample_episode("Good Feed", "Empty Episode", "guid-empty", "2026-06-17")
    failed.audio_url = None
    failed.description = ""
    successful = sample_episode("Good Feed", "Successful Episode", "guid-success", "2026-06-17")
    config = sample_config()
    config["sources"] = [config["sources"][0]]

    monkeypatch.setattr(pd, "parse_rss", lambda source, tz: [failed, successful])
    monkeypatch.setattr(pd, "transcribe_episode", lambda client, ep, max_mb, cost_tracker=None, run_logger=None: "transcript")
    monkeypatch.setattr(pd, "summarize_episode", lambda client, ep, transcript, cost_tracker=None: "summary")
    monkeypatch.setattr(pd, "build_daily_digest", lambda client, target, episode_summaries, cost_tracker=None, **kwargs: "# Digest\n\nsummary")
    sent = {}
    monkeypatch.setattr(
        pd,
        "send_email",
        lambda config, subject, body, **kwargs: sent.update(kwargs),
    )

    result = pd.run_daily_digest(sample_args(send_email=True), config, ZoneInfo("Asia/Taipei"))

    assert result == 0
    state = json.loads(pd.STATE_PATH.read_text(encoding="utf-8"))
    assert "Good Feed:guid-success" not in state["processed"]
    assert "Good Feed:guid-empty" not in state["processed"]
    digest = (pd.OUTPUT_DIR / "2026-06-17.txt").read_text(encoding="utf-8")
    assert "Good Feed - Empty Episode [transcription]: Transcript is required for Episode Analysis." in digest
    cost = json.loads((pd.COST_DIR / "2026-06-17.json").read_text(encoding="utf-8"))
    assert cost["episodes_summarized"] == 1
    assert cost["errors"][0]["episode"] == "Empty Episode"
    assert sent["recipient_override"] == "administrator@example.test"
    subscriber_delivery = pd.create_analysis_store().get_daily_digest_delivery(
        digest_date="2026-06-17",
        audience=pd.DAILY_DIGEST_AUDIENCE_SUBSCRIBER,
    )
    assert subscriber_delivery.status == "pending_manual_release"


def test_transcription_failure_without_description_is_manual_failure(isolated_paths, fake_openai, monkeypatch):
    episode = sample_episode("Good Feed", "Broken Audio Episode", "guid-broken-audio", "2026-06-17")
    episode.description = ""
    config = sample_config()
    config["sources"] = [config["sources"][0]]

    monkeypatch.setattr(pd, "parse_rss", lambda source, tz: [episode])

    def transcribe_episode(client, ep, max_mb, cost_tracker=None, run_logger=None):
        raise RuntimeError("audio decode failed")

    monkeypatch.setattr(pd, "transcribe_episode", transcribe_episode)
    monkeypatch.setattr(pd, "summarize_episode", lambda client, ep, transcript, cost_tracker=None: "summary")

    result = pd.run_daily_digest(sample_args(), config, ZoneInfo("Asia/Taipei"))

    assert result == 0
    state = json.loads(pd.STATE_PATH.read_text(encoding="utf-8"))
    failure = state["failed_episodes"]["Good Feed:guid-broken-audio"]
    assert failure["attempts"] == 1
    assert failure["next_retry_at"] is not None
    digest = (pd.OUTPUT_DIR / "2026-06-17.txt").read_text(encoding="utf-8")
    assert "audio decode failed" in digest
    assert "transcript is required" in digest
    cost = json.loads((pd.COST_DIR / "2026-06-17.json").read_text(encoding="utf-8"))
    assert cost["episodes_summarized"] == 0
    assert cost["errors"][0]["reason"] == (
        "Transcription failed (audio decode failed); transcript is required for Episode Analysis."
    )


def test_force_reprocess_upgrades_delivered_fallback_to_transcript_summary(
    isolated_paths, fake_openai, monkeypatch
):
    episode = sample_episode("Good Feed", "Fallback Episode", "guid-fallback", "2026-06-17")
    config = sample_config()
    config["sources"] = [config["sources"][0]]
    pd.save_json(
        pd.STATE_PATH,
        {
            "processed": {
                "Good Feed:guid-fallback": {
                    "source": "Good Feed",
                    "title": "Fallback Episode",
                    "guid": "guid-fallback",
                    "pub_dt": episode.pub_dt.isoformat(),
                    "processed_at": "2026-06-17T09:00:00+08:00",
                    "summary_source": "description_fallback",
                    "transcription_error": "old transcription error",
                    "digest_date": "2026-06-17",
                    "delivery_status": "delivered",
                    "emailed_at": "2026-06-17T09:05:00+08:00",
                }
            }
        },
    )

    monkeypatch.setattr(pd, "parse_rss", lambda source, tz: [episode])
    monkeypatch.setattr(pd, "transcribe_episode", lambda client, ep, max_mb, cost_tracker=None, run_logger=None: "fresh transcript")
    monkeypatch.setattr(pd, "summarize_episode", lambda client, ep, transcript, cost_tracker=None: f"summary from {transcript}")
    monkeypatch.setattr(pd, "build_daily_digest", lambda client, target, episode_summaries, cost_tracker=None, **kwargs: episode_summaries[0][1])
    monkeypatch.setattr(pd, "send_email", lambda config, subject, body: None)

    result = pd.run_daily_digest(sample_args(send_email=True, force=True), config, ZoneInfo("Asia/Taipei"))

    assert result == 0
    state = json.loads(pd.STATE_PATH.read_text(encoding="utf-8"))
    entry = state["processed"]["Good Feed:guid-fallback"]
    assert entry["summary_source"] == "transcript"
    assert "transcription_error" not in entry
    assert entry["delivery_status"] == "delivered"
    assert entry["digest_date"] == "2026-06-17"
    digest = (pd.OUTPUT_DIR / "2026-06-17.txt").read_text(encoding="utf-8")
    assert "summary from fresh transcript" in digest


def test_episode_failure_does_not_block_other_episode(isolated_paths, fake_openai, monkeypatch):
    failed = sample_episode("Good Feed", "Failed Episode", "guid-failed", "2026-06-17")
    successful = sample_episode("Good Feed", "Successful Episode", "guid-success", "2026-06-17")
    config = sample_config()
    config["sources"] = [config["sources"][0]]

    monkeypatch.setattr(pd, "parse_rss", lambda source, tz: [failed, successful])
    monkeypatch.setattr(pd, "transcribe_episode", lambda client, ep, max_mb, cost_tracker=None, run_logger=None: "transcript")

    def summarize_episode(client, episode, transcript, cost_tracker=None):
        if episode.guid == "guid-failed":
            raise RuntimeError("summary exploded")
        return "successful summary"

    monkeypatch.setattr(pd, "summarize_episode", summarize_episode)
    monkeypatch.setattr(pd, "build_daily_digest", lambda client, target, episode_summaries, cost_tracker=None, **kwargs: "# Digest\n\nsuccessful summary")
    monkeypatch.setattr(pd, "send_email", lambda config, subject, body: None)

    result = pd.run_daily_digest(sample_args(send_email=True), config, ZoneInfo("Asia/Taipei"))

    assert result == 0
    state = json.loads(pd.STATE_PATH.read_text(encoding="utf-8"))
    assert "Good Feed:guid-success" in state["processed"]
    assert "Good Feed:guid-failed" not in state["processed"]
    digest = (pd.OUTPUT_DIR / "2026-06-17.txt").read_text(encoding="utf-8")
    assert "Good Feed - Failed Episode [summary]: summary exploded" in digest
    cost = json.loads((pd.COST_DIR / "2026-06-17.json").read_text(encoding="utf-8"))
    assert cost["episodes_summarized"] == 1
    assert cost["errors"][0] == {
        "source": "Good Feed",
        "episode": "Failed Episode",
        "stage": "summary",
        "reason": "summary exploded",
    }


def test_retry_backoff_is_deterministic_and_bounded(monkeypatch):
    monkeypatch.setenv("EPISODE_RETRY_BACKOFF_SECONDS", "60")
    monkeypatch.setenv("EPISODE_RETRY_MAX_BACKOFF_SECONDS", "100")

    assert pd.retry_delay_seconds(1) == 60
    assert pd.retry_delay_seconds(2) == 100
    assert pd.retry_delay_seconds(10) == 100


def test_failed_episode_is_retried_on_a_later_date_and_cleared(
    isolated_paths, fake_openai, monkeypatch
):
    episode = sample_episode("Good Feed", "Retry Episode", "guid-retry", "2026-06-17")
    config = sample_config()
    config["sources"] = [config["sources"][0]]
    failure = {
        **pd.episode_retry_snapshot(episode),
        "stage": "transcription",
        "attempts": 1,
        "last_error": "temporary timeout",
        "last_failed_at": "2026-06-17T09:00:00+08:00",
        "status": "retry_scheduled",
        "next_retry_at": "2026-06-17T10:00:00+08:00",
    }
    pd.save_json(pd.STATE_PATH, {"processed": {}, "failed_episodes": {episode.key: failure}})

    monkeypatch.setattr(pd, "parse_rss", lambda source, tz: [])
    monkeypatch.setattr(
        pd,
        "transcribe_episode",
        lambda client, ep, max_mb, cost_tracker=None, run_logger=None: "recovered transcript",
    )
    monkeypatch.setattr(
        pd,
        "summarize_episode",
        lambda client, ep, transcript, cost_tracker=None: "recovered analysis",
    )
    monkeypatch.setattr(
        pd,
        "build_daily_digest",
        lambda client, target, episode_summaries, cost_tracker=None, **kwargs: "# Recovered Digest",
    )
    monkeypatch.setattr(pd, "send_email", lambda config, subject, body: None)

    result = pd.run_daily_digest(
        sample_args(date="2026-06-18", send_email=True),
        config,
        ZoneInfo("Asia/Taipei"),
    )
    repeated_result = pd.run_daily_digest(
        sample_args(date="2026-06-18", send_email=True),
        config,
        ZoneInfo("Asia/Taipei"),
    )

    assert result == 0
    assert repeated_result == 0
    state = json.loads(pd.STATE_PATH.read_text(encoding="utf-8"))
    assert episode.key not in state["failed_episodes"]
    assert state["processed"][episode.key]["delivery_status"] == "delivered"
    with sqlite3.connect(pd.ANALYSIS_DB_PATH) as connection:
        analyses = connection.execute(
            "SELECT id, analysis_text FROM episode_analyses WHERE episode_key = ?",
            (episode.key,),
        ).fetchall()
        item_count = connection.execute("SELECT COUNT(*) FROM daily_digest_items").fetchone()[0]
    assert len(analyses) == 1
    assert analyses[0][1] == "recovered analysis"
    assert item_count == 1


def test_retry_queue_deduplicates_when_successful_analysis_already_exists(
    isolated_paths, fake_openai, monkeypatch
):
    episode = sample_episode("Good Feed", "Already Recovered", "guid-existing", "2026-06-17")
    config = sample_config()
    config["sources"] = [config["sources"][0]]
    store = pd.EpisodeAnalysisStore(pd.ANALYSIS_DB_PATH)
    store.save_episode_analysis(
        pd.EpisodeAnalysisRecord(
            episode=episode,
            analysis_text="existing transcript analysis",
            analysis_created_at=datetime.fromisoformat("2026-06-17T11:00:00+08:00"),
            summary_source="transcript",
            digest_date="2026-06-17",
        )
    )
    failure = {
        **pd.episode_retry_snapshot(episode),
        "stage": "transcription",
        "attempts": 1,
        "last_error": "stale failure",
        "last_failed_at": "2026-06-17T09:00:00+08:00",
        "status": "retry_scheduled",
        "next_retry_at": "2026-06-17T10:00:00+08:00",
    }
    pd.save_json(pd.STATE_PATH, {"processed": {}, "failed_episodes": {episode.key: failure}})
    monkeypatch.setattr(pd, "parse_rss", lambda source, tz: [episode])
    monkeypatch.setattr(
        pd,
        "transcribe_episode",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("must not retry")),
    )

    result = pd.run_daily_digest(sample_args(date="2026-06-17"), config, ZoneInfo("Asia/Taipei"))

    assert result == 0
    state = json.loads(pd.STATE_PATH.read_text(encoding="utf-8"))
    assert episode.key not in state["failed_episodes"]
    with sqlite3.connect(pd.ANALYSIS_DB_PATH) as connection:
        assert connection.execute("SELECT COUNT(*) FROM episode_analyses").fetchone()[0] == 1


def test_exhausted_retry_stays_visible_and_is_not_selected_again(
    isolated_paths, fake_openai, monkeypatch
):
    episode = sample_episode("Good Feed", "Exhausted Retry", "guid-exhausted", "2026-06-17")
    config = sample_config()
    config["sources"] = [config["sources"][0]]
    failure = {
        **pd.episode_retry_snapshot(episode),
        "stage": "transcription",
        "attempts": 2,
        "last_error": "timeout twice",
        "last_failed_at": "2026-06-17T09:00:00+08:00",
        "status": "retry_scheduled",
        "next_retry_at": "2026-06-17T10:00:00+08:00",
    }
    pd.save_json(pd.STATE_PATH, {"processed": {}, "failed_episodes": {episode.key: failure}})
    monkeypatch.setenv("EPISODE_RETRY_MAX_ATTEMPTS", "3")
    monkeypatch.setattr(pd, "parse_rss", lambda source, tz: [])
    attempts = 0

    def fail_transcription(*args, **kwargs):
        nonlocal attempts
        attempts += 1
        raise RuntimeError("still timing out")

    monkeypatch.setattr(pd, "transcribe_episode", fail_transcription)

    first_result = pd.run_daily_digest(
        sample_args(date="2026-06-18"),
        config,
        ZoneInfo("Asia/Taipei"),
    )
    second_result = pd.run_daily_digest(
        sample_args(date="2026-06-19"),
        config,
        ZoneInfo("Asia/Taipei"),
    )

    assert first_result == 0
    assert second_result == 0
    assert attempts == 1
    state = json.loads(pd.STATE_PATH.read_text(encoding="utf-8"))
    exhausted = state["failed_episodes"][episode.key]
    assert exhausted["attempts"] == 3
    assert exhausted["status"] == "manual_confirmation"
    assert exhausted["next_retry_at"] is None


def test_latest_only_skips_episode_with_successful_stored_analysis(
    isolated_paths, monkeypatch
):
    episode = sample_episode("Good Feed", "Episode 1", "guid-1", "2026-06-17")
    config = sample_config()
    config["sources"] = [config["sources"][0]]
    store = pd.EpisodeAnalysisStore(pd.ANALYSIS_DB_PATH)
    analysis_id = store.save_episode_analysis(
        pd.EpisodeAnalysisRecord(
            episode=episode,
            analysis_text="stored analysis",
            analysis_created_at=datetime.fromisoformat("2026-06-17T09:00:00+08:00"),
            summary_source="transcript",
            digest_date="2026-06-17",
        )
    )
    monkeypatch.setattr(pd, "latest_episode", lambda source, tz: episode)
    monkeypatch.setattr(
        pd,
        "create_openai_client",
        lambda: (_ for _ in ()).throw(AssertionError("must not call OpenAI")),
    )
    monkeypatch.setattr(
        pd,
        "download_audio",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("must not download")),
    )

    result = pd.process_single_episode_command(
        sample_args(source_name="Good Feed"),
        config,
        ZoneInfo("Asia/Taipei"),
    )

    assert result == 0
    assert store.get_latest_successful_episode_analysis(episode.key).id == analysis_id


def test_latest_only_single_episode_writes_expected_artifacts(isolated_paths, fake_openai, monkeypatch):
    episode = sample_episode("Good Feed", "Episode 1", "guid-1", "2026-06-17")
    config = sample_config()
    config["sources"] = [config["sources"][0]]
    source_names_path = isolated_paths / "source_english_names.json"
    source_names_path.write_text(json.dumps({"Good Feed": "good-feed"}, ensure_ascii=False), encoding="utf-8")

    monkeypatch.setattr(pd, "SOURCE_ENGLISH_NAMES_PATH", source_names_path)
    monkeypatch.setattr(pd, "latest_episode", lambda source, tz: episode)
    monkeypatch.setattr(pd, "download_audio", lambda url, target: target.write_bytes(b"audio") or target)
    monkeypatch.setattr(pd, "compress_audio", lambda input_path, output_path: output_path.write_bytes(b"compressed") or output_path)
    monkeypatch.setattr(
        pd,
        "transcribe_audio_file",
        lambda client, audio_path, max_mb, cost_tracker=None, run_logger=None: "transcript",
    )
    monkeypatch.setattr(
        pd,
        "summarize_episode",
        lambda client, ep, transcript, cost_tracker=None: (
            "* **【AI 伺服器】**\n"
            "  * **語氣：** 偏多\n"
            "  * **產業：** 半導體\n"
            "  * **宏觀：** 降息\n"
            "  * **邏輯 / 現況：** AI server demand\n"
            "  * **涉及標的：**\n"
            "    * [台積電]：CoWoS demand\n"
        ),
    )

    result = pd.process_single_episode_command(
        sample_args(source_name="Good Feed", force=True),
        config,
        ZoneInfo("Asia/Taipei"),
    )

    assert result == 0
    slug = pd.episode_slug(episode)
    assert (pd.AUDIO_DIR / f"{slug}.mp3").read_bytes() == b"audio"
    assert (pd.COMPRESSED_AUDIO_DIR / f"{slug}-mono-{pd.DEFAULT_AUDIO_BITRATE}.mp3").read_bytes() == b"compressed"
    assert (pd.TRANSCRIPT_DIR / f"{slug}-transcript.txt").read_text(encoding="utf-8") == "transcript"
    analysis_stem = pd.episode_analysis_filename_stem(episode)
    analysis_path = pd.OUTPUT_DIR / f"{analysis_stem}-analysis.txt"
    assert "AI server demand" in analysis_path.read_text(encoding="utf-8")
    assert (pd.COST_DIR / f"{slug}-cost.json").exists()
    log_files = list(pd.LOG_DIR.glob("*.log"))
    assert len(log_files) == 1
    assert "[cost] cost report written" in log_files[0].read_text(encoding="utf-8")
    assert "[analysis_store] single episode analysis persisted" in log_files[0].read_text(encoding="utf-8")
    with sqlite3.connect(pd.ANALYSIS_DB_PATH) as connection:
        episode_row = connection.execute(
            "SELECT episode_key, podcast_source, title FROM episodes"
        ).fetchone()
        analysis_row = connection.execute(
            """
            SELECT analysis_text, summary_source, digest_date, digest_path,
                   cost_path, transcript_path, metadata_json
            FROM episode_analyses
            """
        ).fetchone()

    assert episode_row == ("Good Feed:guid-1", "Good Feed", "Episode 1")
    assert "AI server demand" in analysis_row[0]
    assert analysis_row[1] == "transcript"
    assert analysis_row[2] == "2026-06-17"
    assert analysis_row[3].endswith(f"{analysis_stem}-analysis.txt")
    assert analysis_row[4].endswith(f"{slug}-cost.json")
    assert analysis_row[5].endswith(f"{slug}-transcript.txt")
    metadata = json.loads(analysis_row[6])
    assert metadata["kol_radar_signals"]["topics"][0]["stance"] == "bullish"
    assert metadata["single_episode_artifacts"]["analysis_path"].endswith(f"{analysis_stem}-analysis.txt")


def test_episode_analysis_filename_stem_uses_sanitized_source_english_name():
    episode = sample_episode("Good Feed", "Episode 1", "guid-1", "2026-06-17")

    assert pd.episode_analysis_filename_stem(episode, {"Good Feed": "Good Feed TW"}) == "good_feed_tw-2026-06-17"
