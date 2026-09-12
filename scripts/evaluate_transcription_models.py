"""Benchmark local transcription models against a curated audio manifest."""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import threading
import time
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from podcast_digest import find_ffmpeg  # noqa: E402
from transcription_backends import normalize_transcript, register_cuda_dlls  # noqa: E402

HAN_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")


def model_slug(model: str) -> str:
    return re.sub(r"[^a-z0-9._-]+", "-", model.lower()).strip("-")


def changed_han_per_thousand(raw: str, normalized: str) -> float:
    raw_han = "".join(HAN_RE.findall(raw))
    normalized_han = "".join(HAN_RE.findall(normalized))
    if not raw_han:
        return 0.0
    matched = sum(block.size for block in SequenceMatcher(None, raw_han, normalized_han).get_matching_blocks())
    changed = max(len(raw_han), len(normalized_han)) - matched
    return round(changed * 1000 / len(raw_han), 3)


def normalize_for_matching(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text).casefold()
    return re.sub(r"\s+", "", normalized)


def score_checklist(text: str, entries: list[dict | str]) -> dict:
    comparable_text = normalize_for_matching(text)
    details = []
    for entry in entries:
        if isinstance(entry, str):
            label = entry
            accepted = [entry]
        else:
            label = entry["label"]
            accepted = entry.get("accepted", [label])
        matched = next(
            (candidate for candidate in accepted if normalize_for_matching(candidate) in comparable_text),
            None,
        )
        details.append({"label": label, "matched": matched is not None, "matched_text": matched})
    correct = sum(item["matched"] for item in details)
    total = len(details)
    return {
        "correct": correct,
        "total": total,
        "accuracy": round(correct / total, 4) if total else None,
        "details": details,
    }


def directory_size(path: Path) -> int:
    return sum(item.stat().st_size for item in path.rglob("*") if item.is_file())


def query_gpu_memory_mib() -> int | None:
    try:
        output = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
            text=True,
            stderr=subprocess.DEVNULL,
        )
        values = [int(line.strip()) for line in output.splitlines() if line.strip().isdigit()]
        return max(values) if values else None
    except (FileNotFoundError, subprocess.CalledProcessError, ValueError):
        return None


@dataclass
class GpuMemorySampler:
    interval_seconds: float = 0.25

    def __post_init__(self) -> None:
        self.baseline_mib: int | None = None
        self.peak_mib: int | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def __enter__(self):
        self.baseline_mib = query_gpu_memory_mib()
        self.peak_mib = self.baseline_mib

        def sample() -> None:
            while not self._stop.wait(self.interval_seconds):
                current = query_gpu_memory_mib()
                if current is not None:
                    self.peak_mib = current if self.peak_mib is None else max(self.peak_mib, current)

        self._thread = threading.Thread(target=sample, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *_args) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)


def resolve_path(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else ROOT / path


def prepare_clip(ffmpeg: str, sample: dict, clips_dir: Path) -> Path:
    source = resolve_path(sample["audio_path"])
    if not source.is_file():
        raise FileNotFoundError(f"Audio sample not found: {source}")
    clip = clips_dir / f"{sample['id']}.mp3"
    clip_spec = {
        "audio_path": str(source.resolve()),
        "start_seconds": sample["start_seconds"],
        "duration_seconds": sample.get("duration_seconds", 300),
    }
    spec_path = clip.with_suffix(".json")
    if clip.is_file() and spec_path.is_file():
        saved_spec = json.loads(spec_path.read_text(encoding="utf-8"))
        if saved_spec == clip_spec:
            return clip
    clip.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-ss",
            str(sample["start_seconds"]),
            "-t",
            str(sample.get("duration_seconds", 300)),
            "-i",
            str(source),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-b:a",
            "48k",
            "-y",
            str(clip),
        ],
        check=True,
    )
    spec_path.write_text(json.dumps(clip_spec, ensure_ascii=False, indent=2), encoding="utf-8")
    return clip


def cached_model_path(model: str, model_dir: Path) -> Path | None:
    if Path(model).is_dir():
        return Path(model)
    try:
        from faster_whisper.utils import download_model

        return Path(download_model(model, cache_dir=str(model_dir), local_files_only=True))
    except Exception:
        return None


def run_model(manifest: dict, model: str, output_dir: Path) -> dict:
    register_cuda_dlls()
    import ctranslate2
    from faster_whisper import BatchedInferencePipeline, WhisperModel

    settings = manifest.get("settings", {})
    device = settings.get("device", "cuda")
    compute_type = settings.get("compute_type", "int8_float16")
    batch_size = int(settings.get("batch_size", 8))
    beam_size = int(settings.get("beam_size", 5))
    vad_filter = bool(settings.get("vad_filter", True))
    model_dir = resolve_path(settings.get("model_dir", "tools/models"))
    model_dir.mkdir(parents=True, exist_ok=True)

    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("ffmpeg not found")
    clips_dir = output_dir / "clips"
    transcript_dir = output_dir / "transcripts" / model_slug(model)
    transcript_dir.mkdir(parents=True, exist_ok=True)

    load_started = time.monotonic()
    whisper_model = WhisperModel(
        model,
        device=device,
        compute_type=compute_type,
        download_root=str(model_dir),
    )
    engine = BatchedInferencePipeline(model=whisper_model) if batch_size else whisper_model
    load_seconds = round(time.monotonic() - load_started, 3)

    sample_results = []
    for sample in manifest["samples"]:
        clip = prepare_clip(ffmpeg, sample, clips_dir)
        kwargs = {
            "language": "zh",
            "beam_size": beam_size,
            "vad_filter": vad_filter,
            "initial_prompt": None,
        }
        if batch_size:
            kwargs["batch_size"] = batch_size
        started = time.monotonic()
        with GpuMemorySampler() as gpu:
            segments, _ = engine.transcribe(str(clip), **kwargs)
            raw = "".join(segment.text for segment in segments).strip()
        elapsed = round(time.monotonic() - started, 3)
        normalized = normalize_transcript(raw, "s2tw")
        (transcript_dir / f"{sample['id']}.raw.txt").write_text(raw, encoding="utf-8")
        (transcript_dir / f"{sample['id']}.s2tw.txt").write_text(normalized, encoding="utf-8")
        duration = float(sample.get("duration_seconds", 300))
        sample_results.append(
            {
                "id": sample["id"],
                "source": sample["source"],
                "title": sample["title"],
                "start_seconds": sample["start_seconds"],
                "duration_seconds": duration,
                "wall_seconds": elapsed,
                "realtime_factor": round(duration / elapsed, 3) if elapsed else None,
                "gpu_memory_baseline_mib": gpu.baseline_mib,
                "gpu_memory_peak_mib": gpu.peak_mib,
                "opencc_changed_han_per_1000": changed_han_per_thousand(raw, normalized),
                "company_score": score_checklist(normalized, sample.get("company_checklist", [])),
                "number_score": score_checklist(normalized, sample.get("number_checklist", [])),
            }
        )

    cache_path = cached_model_path(model, model_dir)
    result = {
        "issue": manifest.get("issue", 78),
        "model": model,
        "device": device,
        "compute_type": compute_type,
        "batch_size": batch_size,
        "beam_size": beam_size,
        "vad_filter": vad_filter,
        "cuda_device_count": ctranslate2.get_cuda_device_count(),
        "model_load_seconds": load_seconds,
        "model_cache_path": str(cache_path) if cache_path else None,
        "model_cache_bytes": directory_size(cache_path) if cache_path and cache_path.is_dir() else None,
        "samples": sample_results,
    }
    result_path = output_dir / "results" / f"{model_slug(model)}.json"
    result_path.parent.mkdir(parents=True, exist_ok=True)
    result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def ratio_text(score: dict) -> str:
    return "n/a" if score["accuracy"] is None else f"{score['correct']}/{score['total']}"


def rescore_results(manifest: dict, output_dir: Path) -> None:
    samples = {sample["id"]: sample for sample in manifest["samples"]}
    for result_path in sorted((output_dir / "results").glob("*.json")):
        result = json.loads(result_path.read_text(encoding="utf-8"))
        transcript_dir = output_dir / "transcripts" / model_slug(result["model"])
        for sample_result in result["samples"]:
            sample = samples[sample_result["id"]]
            transcript = (transcript_dir / f"{sample_result['id']}.s2tw.txt").read_text(encoding="utf-8")
            sample_result["company_score"] = score_checklist(transcript, sample.get("company_checklist", []))
            sample_result["number_score"] = score_checklist(transcript, sample.get("number_checklist", []))
        result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")


def write_summary(manifest: dict, output_dir: Path) -> Path:
    results = []
    for path in sorted((output_dir / "results").glob("*.json")):
        results.append(json.loads(path.read_text(encoding="utf-8")))
    lines = ["# Issue #78 Local Transcription Model Evaluation", "", "## Samples", ""]
    for sample in manifest["samples"]:
        lines.append(
            f"- `{sample['id']}`: {sample['source']} - {sample['title']} "
            f"(start {sample['start_seconds']}s, duration {sample.get('duration_seconds', 300)}s)"
        )
    lines += ["", "## Model Summary", "", "| Model | Companies | Numbers | Load s | Cache GiB | Mean realtime | Peak GPU MiB |", "| --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for result in results:
        samples = result["samples"]
        mean_rt = sum(item["realtime_factor"] for item in samples) / len(samples)
        peaks = [item["gpu_memory_peak_mib"] for item in samples if item["gpu_memory_peak_mib"] is not None]
        cache_gib = result["model_cache_bytes"] / 1024**3 if result["model_cache_bytes"] is not None else 0
        company_correct = sum(item["company_score"]["correct"] for item in samples)
        company_total = sum(item["company_score"]["total"] for item in samples)
        number_correct = sum(item["number_score"]["correct"] for item in samples)
        number_total = sum(item["number_score"]["total"] for item in samples)
        lines.append(
            f"| {result['model']} | {company_correct}/{company_total} | {number_correct}/{number_total} | "
            f"{result['model_load_seconds']:.3f} | {cache_gib:.3f} | "
            f"{mean_rt:.3f}x | {max(peaks) if peaks else 'n/a'} |"
        )
    lines += ["", "## Per-Sample Results", "", "| Model | Sample | Company | Numbers | OpenCC / 1k | Realtime | Peak GPU MiB |", "| --- | --- | ---: | ---: | ---: | ---: | ---: |"]
    for result in results:
        for sample in result["samples"]:
            lines.append(
                f"| {result['model']} | {sample['id']} | {ratio_text(sample['company_score'])} | "
                f"{ratio_text(sample['number_score'])} | {sample['opencc_changed_han_per_1000']:.3f} | "
                f"{sample['realtime_factor']:.3f}x | {sample['gpu_memory_peak_mib'] or 'n/a'} |"
            )
    summary = output_dir / "summary.md"
    summary.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return summary


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--model", help="Model alias or Hugging Face repository id")
    parser.add_argument("--summarize-only", action="store_true")
    parser.add_argument("--rescore-only", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    load_dotenv(ROOT / ".env")
    manifest_path = args.manifest.resolve()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    output_dir = resolve_path(manifest.get("output_dir", str(manifest_path.parent)))
    output_dir.mkdir(parents=True, exist_ok=True)
    if args.rescore_only:
        rescore_results(manifest, output_dir)
    elif not args.summarize_only:
        if not args.model:
            raise SystemExit("--model is required unless --summarize-only or --rescore-only is used")
        result = run_model(manifest, args.model, output_dir)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    print(write_summary(manifest, output_dir))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
