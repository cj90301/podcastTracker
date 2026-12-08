import json
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import transcription_backends as tb
import podcast_digest as pd


@pytest.fixture
def local(monkeypatch):
    for key in list(tb.os.environ):
        if key.startswith("TRANSCRIBE_LOCAL_") or key in {"TRANSCRIPT_OPENCC", "TRANSCRIBE_BACKEND"}:
            monkeypatch.delenv(key)
    monkeypatch.setenv("TRANSCRIBE_BACKEND", "local")
    monkeypatch.setenv("TRANSCRIPT_OPENCC", "off")
    monkeypatch.setattr(tb, "register_cuda_dlls", lambda: [])
    monkeypatch.setattr(tb.LocalWhisperTranscriber, "cached", lambda self: True)
    monkeypatch.setitem(sys.modules, "ctranslate2", types.SimpleNamespace(get_cuda_device_count=lambda: 1))
    calls = []
    loads = []

    class Model:
        def __init__(self, model, **kwargs):
            loads.append((model, kwargs))

        def transcribe(self, path, **kwargs):
            calls.append((path, kwargs))
            return iter([types.SimpleNamespace(text="经济"), types.SimpleNamespace(text="发展")]), None

    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(
        WhisperModel=Model, BatchedInferencePipeline=lambda model: model))
    tb._local_transcriber.cache_clear()
    yield loads, calls
    tb._local_transcriber.cache_clear()


def test_model_reused_across_clients_and_segments(local, tmp_path):
    loads, calls = local
    first = tb.build_transcriber(object())
    second = tb.build_transcriber(object())
    assert first is second
    assert first.transcribe_segment(tmp_path / "one", 0) == "经济发展"
    first.transcribe_segment(tmp_path / "two", 0)
    assert len(loads) == 1
    assert loads[0][1]["compute_type"] == "int8_float16"
    assert calls[0][1] == dict(language="zh", beam_size=5, vad_filter=True, initial_prompt=None, batch_size=8)


def test_cpu_unbatched(local, monkeypatch, tmp_path):
    monkeypatch.setenv("TRANSCRIBE_LOCAL_DEVICE", "cpu")
    monkeypatch.setenv("TRANSCRIBE_LOCAL_BATCH_SIZE", "0")
    engine = tb.build_transcriber(None)
    engine.transcribe_segment(tmp_path / "one", 0)
    assert engine.describe()["compute_type"] == "int8"
    assert "batch_size" not in local[1][0][1]


def test_retry_cost_and_ready_once(local, monkeypatch, tmp_path):
    engine = tb.build_transcriber(None)
    attempts = []
    def transcribe(path, timeout):
        attempts.append(path.name)
        if path.name == "two" and attempts.count("two") == 1:
            raise RuntimeError("temporary")
        return path.name
    monkeypatch.setattr(engine, "transcribe_segment", transcribe)
    monkeypatch.setattr(pd, "get_audio_duration_seconds", lambda path: 60)
    monkeypatch.setenv("TRANSCRIBE_RETRY_BACKOFF_SECONDS", "0")
    monkeypatch.setenv("OPENAI_TRANSCRIBE_TIMEOUT_SECONDS", "invalid-but-unused")
    paths = [tmp_path / "one", tmp_path / "two"]
    for path in paths:
        path.write_bytes(b"test")
    monkeypatch.setattr(pd, "split_audio_if_needed", lambda *args, **kwargs: paths)
    logs = []
    logger = types.SimpleNamespace(log=lambda *args, **kwargs: logs.append((args, kwargs)))
    tracker = pd.CostTracker()
    for _ in range(2):
        assert pd.transcribe_audio_file(object(), paths[0], 24, tracker, logger) == "one\n\ntwo"
    assert attempts == ["one", "two", "two", "one", "two"]
    assert sum(args[1] == "transcription backend ready" for args, _ in logs) == 1
    assert all(context["backend"] == "local" for _, context in logs)
    cost = tracker.transcriptions[0]
    assert cost["estimated_usd"] == cost["usd_per_minute"] == 0.0
    assert all(item["backend"] == "local" for item in cost["submitted_files"])


def test_failure_never_calls_openai(local, monkeypatch, tmp_path):
    engine = tb.build_transcriber(None)
    monkeypatch.setattr(engine, "transcribe_segment", lambda *args: (_ for _ in ()).throw(RuntimeError("local failed")))
    monkeypatch.setenv("TRANSCRIBE_MAX_RETRIES", "1")
    monkeypatch.setenv("TRANSCRIBE_RETRY_BACKOFF_SECONDS", "0")
    monkeypatch.setattr(pd, "get_audio_duration_seconds", lambda path: None)
    path = tmp_path / "audio"
    path.write_bytes(b"audio")
    tracker = pd.CostTracker()
    with pytest.raises(RuntimeError, match="local failed"):
        pd.transcribe_audio_parts(engine, [path], model="test", input_path=path, audio_seconds=None, cost_tracker=tracker)
    assert tracker.transcriptions[0]["estimated_usd"] == 0.0
    assert tracker.transcriptions[0]["submitted_files"][0]["attempts"] == 2


def test_missing_dependencies_and_cuda_check(local, monkeypatch, capsys):
    monkeypatch.setenv("TRANSCRIBE_LOCAL_DEVICE", "cuda")
    monkeypatch.setitem(sys.modules, "ctranslate2", types.SimpleNamespace(get_cuda_device_count=lambda: 0))
    assert tb.check_transcriber() == 1
    assert "no CUDA device" in capsys.readouterr().err
    monkeypatch.setitem(sys.modules, "faster_whisper", None)
    assert tb.check_transcriber() == 1
    assert "requirements-local-transcribe.txt" in capsys.readouterr().err


def test_windows_dll_registration(monkeypatch, tmp_path):
    for lib in ("cublas", "cudnn"):
        (tmp_path / "nvidia" / lib / "bin").mkdir(parents=True)
    extra = tmp_path / "extra"
    extra.mkdir()
    monkeypatch.setattr(tb.sys, "platform", "win32")
    monkeypatch.setattr(tb.site, "getsitepackages", lambda: [str(tmp_path)])
    monkeypatch.setattr(tb.site, "getusersitepackages", lambda: str(tmp_path))
    monkeypatch.setenv("TRANSCRIBE_CUDA_DLL_DIR", str(extra))
    handles = []
    monkeypatch.setattr(tb, "_dll_handles", {})
    monkeypatch.setattr(tb.os, "add_dll_directory", lambda path: handles.append(path), raising=False)
    monkeypatch.setenv("PATH", "existing")
    found = tb.register_cuda_dlls()
    assert len(found) == 3
    assert tb.os.environ["PATH"].split(tb.os.pathsep)[:3] == found
    tb.register_cuda_dlls()
    assert len(handles) == 3
    assert tb.os.environ["PATH"].split(tb.os.pathsep).count(found[0]) == 1
    monkeypatch.setattr(tb.sys, "platform", "linux")
    assert tb.register_cuda_dlls() == []


def test_opencc_fixed_text():
    pytest.importorskip("opencc")
    assert tb.normalize_transcript("经济发展", "s2tw") == "經濟發展"
    assert tb.normalize_transcript("经济发展", "off") == "经济发展"


def test_local_opencc_before_merging(local, monkeypatch, tmp_path):
    pytest.importorskip("opencc")
    monkeypatch.setenv("TRANSCRIPT_OPENCC", "s2tw")
    assert tb.build_transcriber(None).transcribe_segment(tmp_path / "audio", 0) == "經濟發展"


def test_dll_registration_precedes_ct2_import(local, monkeypatch):
    import builtins
    original = builtins.__import__
    events = []
    monkeypatch.setattr(tb, "register_cuda_dlls", lambda: events.append("dll") or [])
    def observed(name, *args, **kwargs):
        if name == "ctranslate2":
            events.append("ct2")
        return original(name, *args, **kwargs)
    monkeypatch.setattr(builtins, "__import__", observed)
    tb.build_transcriber(None)
    assert events[:2] == ["dll", "ct2"]


def test_check_defaults_to_local_large_v3_and_cli_route(local, monkeypatch, capsys):
    monkeypatch.delenv("TRANSCRIBE_BACKEND")
    monkeypatch.setattr(sys, "argv", ["podcast_digest", "--check-transcriber"])
    assert pd.main() == 0
    output = capsys.readouterr().out
    description = json.loads(output.splitlines()[-1])
    assert description["backend"] == "local"
    assert description["model"] == "large-v3"
    for key in ("cuda_device_count", "model_cached", "model_load_seconds", "model_dir", "cuda_dll_dirs"):
        assert key in output


def test_openai_backend_remains_an_explicit_override(local, monkeypatch):
    monkeypatch.setenv("OPENAI_TRANSCRIBE_MODEL", "whisper-1")
    monkeypatch.setenv("TRANSCRIBE_BACKEND", "openai")
    client = types.SimpleNamespace()
    transcriber = tb.build_transcriber(client)
    assert transcriber.describe() == {
        "backend": "openai",
        "model": "whisper-1",
        "device": "remote",
        "compute_type": None,
        "batch_size": 0,
        "model_load_seconds": 0.0,
    }


def test_transcribe_file_routes_local_and_saves(local, monkeypatch, tmp_path):
    path = tmp_path / "audio.mp3"
    path.write_bytes(b"audio")
    monkeypatch.setattr(pd, "create_openai_client", lambda: object())
    monkeypatch.setattr(pd, "TRANSCRIPT_DIR", tmp_path / "transcripts")
    monkeypatch.setattr(pd, "COST_DIR", tmp_path / "costs")
    monkeypatch.setattr(pd, "split_audio_if_needed", lambda *args, **kwargs: [path])
    monkeypatch.setattr(pd, "get_audio_duration_seconds", lambda path: 60)
    assert pd.transcribe_file_command(path) == 0
    assert (tmp_path / "transcripts" / "audio.txt").read_text(encoding="utf-8") == "经济发展"
    assert (tmp_path / "costs" / "audio-transcription-cost.json").is_file()


@pytest.mark.parametrize("name,value", [("TRANSCRIBE_BACKEND", "bad"),
    ("TRANSCRIBE_LOCAL_DEVICE", "bad"), ("TRANSCRIBE_LOCAL_BATCH_SIZE", "-1"),
    ("TRANSCRIBE_LOCAL_BEAM_SIZE", "0"), ("TRANSCRIPT_OPENCC", "bad")])
def test_invalid_configuration(local, monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(RuntimeError, match=name):
        tb.build_transcriber(None)
