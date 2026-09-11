"""Optional transcription engines; importing this module never loads a model."""
from __future__ import annotations

import os
import site
import sys
import time
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from threading import Lock

ROOT = Path(__file__).resolve().parents[1]
INSTALL_HINT = "Run: python -m pip install -r requirements-local-transcribe.txt"
_dll_handles: dict[str, object] = {}
_build_lock = Lock()


def register_cuda_dlls() -> list[str]:
    if sys.platform != "win32":
        return []
    roots = [Path(p) for p in site.getsitepackages()] + [Path(site.getusersitepackages())]
    directories = [root / "nvidia" / lib / "bin" for root in roots for lib in ("cublas", "cudnn")]
    if os.getenv("TRANSCRIBE_CUDA_DLL_DIR"):
        directories.append(ROOT / os.environ["TRANSCRIBE_CUDA_DLL_DIR"])
    found = []
    for directory in directories:
        if directory.is_dir():
            path = str(directory.resolve())
            if path not in _dll_handles:
                _dll_handles[path] = os.add_dll_directory(path)
            if path not in found:
                found.append(path)
    if found:
        current_path = os.environ.get("PATH", "").split(os.pathsep)
        os.environ["PATH"] = os.pathsep.join(found + [path for path in current_path if path not in found])
    return found


def opencc_mode(default: str) -> str:
    mode = os.getenv("TRANSCRIPT_OPENCC", "").strip() or default
    if mode not in {"off", "s2tw", "s2twp"}:
        raise RuntimeError("TRANSCRIPT_OPENCC must be off, s2tw or s2twp")
    return mode


@lru_cache
def converter(mode: str):
    try:
        from opencc import OpenCC
    except ImportError as exc:
        raise RuntimeError(f"OpenCC is not installed. {INSTALL_HINT}") from exc
    return OpenCC(mode)


def normalize_transcript(text: str, mode: str) -> str:
    return text if mode == "off" else converter(mode).convert(text)


class OpenAITranscriber:
    def __init__(self, client, model: str):
        self.client = client
        self.model = model
        self.mode = opencc_mode("off")

    def describe(self) -> dict:
        return dict(backend="openai", model=self.model, device="remote", compute_type=None,
                    batch_size=0, model_load_seconds=0.0)

    def transcribe_segment(self, path: Path, timeout: float) -> str:
        with path.open("rb") as audio_file:
            result = self.client.audio.transcriptions.create(
                model=self.model, file=audio_file, language="zh", response_format="text", timeout=timeout,
            )
        return normalize_transcript(str(result).strip(), self.mode)


@dataclass(frozen=True)
class LocalConfig:
    model: str
    device: str
    compute_type: str
    batch_size: int
    beam_size: int
    cpu_threads: int
    model_dir: str
    vad_filter: bool
    initial_prompt: str
    opencc: str

    @classmethod
    def from_env(cls):
        def integer(name, default, minimum):
            try:
                value = int(os.getenv(name, str(default)))
            except ValueError as exc:
                raise RuntimeError(f"{name} must be an integer") from exc
            if value < minimum:
                raise RuntimeError(f"{name} must be >= {minimum}")
            return value
        device = os.getenv("TRANSCRIBE_LOCAL_DEVICE", "auto")
        if device not in {"auto", "cpu", "cuda"}:
            raise RuntimeError("TRANSCRIBE_LOCAL_DEVICE must be auto, cpu or cuda")
        vad = os.getenv("TRANSCRIBE_LOCAL_VAD_FILTER", "true").lower()
        if vad not in {"true", "false"}:
            raise RuntimeError("TRANSCRIBE_LOCAL_VAD_FILTER must be true or false")
        model = os.getenv("TRANSCRIBE_LOCAL_MODEL", "large-v3")
        if (ROOT / model).is_dir():
            model = str((ROOT / model).resolve())
        return cls(model, device, os.getenv("TRANSCRIBE_LOCAL_COMPUTE_TYPE", ""),
                   integer("TRANSCRIBE_LOCAL_BATCH_SIZE", 8, 0),
                   integer("TRANSCRIBE_LOCAL_BEAM_SIZE", 5, 1),
                   integer("TRANSCRIBE_LOCAL_CPU_THREADS", 0, 0),
                   str((ROOT / os.getenv("TRANSCRIBE_LOCAL_MODEL_DIR", "tools/models")).resolve()),
                   vad == "true", os.getenv("TRANSCRIBE_LOCAL_INITIAL_PROMPT", ""), opencc_mode("s2tw"))


class LocalWhisperTranscriber:
    def __init__(self, config: LocalConfig):
        self.config = config
        self.dll_dirs = register_cuda_dlls()
        try:
            import ctranslate2
            from faster_whisper import WhisperModel, BatchedInferencePipeline
        except (ImportError, OSError) as exc:
            raise RuntimeError(f"Local transcription dependencies are unavailable. {INSTALL_HINT}") from exc
        self.cuda_device_count = ctranslate2.get_cuda_device_count()
        self.device = config.device
        if self.device == "auto":
            self.device = "cuda" if self.cuda_device_count > 0 else "cpu"
        if self.device == "cuda" and not self.cuda_device_count:
            raise RuntimeError("CUDA requested but no CUDA device is available; check NVIDIA driver or set TRANSCRIBE_LOCAL_DEVICE=cpu")
        self.compute_type = config.compute_type or ("int8_float16" if self.device == "cuda" else "int8")
        if config.opencc != "off":
            converter(config.opencc)
        self.model_load_seconds = 0.0
        self.model = None
        self._load_lock = Lock()

    def cached(self) -> bool:
        if Path(self.config.model).is_dir():
            return (Path(self.config.model) / "model.bin").is_file()
        from faster_whisper.utils import download_model
        try:
            download_model(self.config.model, cache_dir=self.config.model_dir, local_files_only=True)
            return True
        except Exception:
            return False

    def describe(self) -> dict:
        return dict(backend="local", model=self.config.model, device=self.device,
                    compute_type=self.compute_type, batch_size=self.config.batch_size,
                    model_load_seconds=self.model_load_seconds, cuda_device_count=self.cuda_device_count,
                    model_dir=self.config.model_dir, model_cached=self.cached(), cuda_dll_dirs=self.dll_dirs)

    def load(self):
        with self._load_lock:
            if self.model is None:
                from faster_whisper import WhisperModel, BatchedInferencePipeline
                started = time.monotonic()
                try:
                    model = WhisperModel(self.config.model, device=self.device, compute_type=self.compute_type,
                                         download_root=self.config.model_dir, cpu_threads=self.config.cpu_threads)
                    self.model = BatchedInferencePipeline(model=model) if self.config.batch_size else model
                except Exception as exc:
                    raise RuntimeError("Local model load failed; check model/cache access, NVIDIA driver and CUDA DLLs. " + INSTALL_HINT) from exc
                self.model_load_seconds = round(time.monotonic() - started, 3)
        return self

    def transcribe_segment(self, path: Path, timeout: float) -> str:
        # Network request timeouts cannot interrupt local native inference.
        self.load()
        kwargs = dict(language="zh", beam_size=self.config.beam_size, vad_filter=self.config.vad_filter,
                      initial_prompt=self.config.initial_prompt or None)
        if self.config.batch_size:
            kwargs["batch_size"] = self.config.batch_size
        segments, _ = self.model.transcribe(str(path), **kwargs)
        return normalize_transcript("".join(segment.text for segment in segments).strip(), self.config.opencc)


@lru_cache
def _local_transcriber(config):
    return LocalWhisperTranscriber(config).load()


def build_transcriber(client):
    backend = os.getenv("TRANSCRIBE_BACKEND", "openai")
    if backend == "openai":
        model = os.getenv("OPENAI_TRANSCRIBE_MODEL", "whisper-1")
        cached = getattr(client, "_podcast_transcriber", None)
        if not isinstance(cached, OpenAITranscriber) or cached.model != model or cached.mode != opencc_mode("off"):
            cached = OpenAITranscriber(client, model)
            if client is not None:
                client._podcast_transcriber = cached
        return cached
    if backend == "local":
        with _build_lock:
            return _local_transcriber(LocalConfig.from_env())
    raise RuntimeError("TRANSCRIBE_BACKEND must be openai or local")


def check_transcriber() -> int:
    import json
    try:
        if os.getenv("TRANSCRIBE_BACKEND", "openai") == "local":
            transcriber = LocalWhisperTranscriber(LocalConfig.from_env())
            print(json.dumps(transcriber.describe(), ensure_ascii=False))
            transcriber.load()
        else:
            transcriber = build_transcriber(None)
        print(json.dumps(transcriber.describe(), ensure_ascii=False))
        return 0
    except Exception as exc:
        print(f"Transcriber check failed: {exc}", file=sys.stderr)
        return 1
