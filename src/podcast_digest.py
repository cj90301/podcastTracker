from __future__ import annotations

import argparse
import base64
import contextlib
import json
import os
import re
import shutil
import smtplib
import subprocess
import sys
import tempfile
import textwrap
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import parsedate_to_datetime
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "config" / "sources.json"
DATA_DIR = ROOT / "data"
STATE_PATH = DATA_DIR / "state.json"
OUTPUT_DIR = DATA_DIR / "digests"
AUDIO_DIR = DATA_DIR / "audio"
COMPRESSED_AUDIO_DIR = DATA_DIR / "audio_compressed"
TRANSCRIPT_DIR = DATA_DIR / "transcripts"
COST_DIR = DATA_DIR / "costs"
LOG_DIR = DATA_DIR / "logs"
DEFAULT_SEGMENT_SECONDS = 600
DEFAULT_AUDIO_BITRATE = "48k"
DEFAULT_AUDIO_SAMPLE_RATE = "16000"
DEFAULT_TRANSCRIBE_USD_PER_MINUTE = "0.006"
DEFAULT_SUMMARY_INPUT_USD_PER_1M = "0.15"
DEFAULT_SUMMARY_OUTPUT_USD_PER_1M = "0.60"

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

NS = {
    "itunes": "http://www.itunes.com/dtds/podcast-1.0.dtd",
    "content": "http://purl.org/rss/1.0/modules/content/",
}


class HTMLTextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        if data.strip():
            self.parts.append(data.strip())

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"p", "br", "li", "div"}:
            self.parts.append("\n")

    def text(self) -> str:
        return normalize_text(" ".join(self.parts))


@dataclass
class Episode:
    source_name: str
    title: str
    guid: str
    link: str
    pub_dt: datetime
    description: str
    audio_url: str | None
    duration_seconds: int | None

    @property
    def key(self) -> str:
        return f"{self.source_name}:{self.guid}"


class CostTracker:
    def __init__(self) -> None:
        self.transcriptions: list[dict] = []
        self.chat_calls: list[dict] = []

    def add_transcription(
        self,
        *,
        model: str,
        audio_seconds: float | None,
        input_path: Path,
        submitted_paths: list[Path],
    ) -> None:
        usd_per_minute = env_float("TRANSCRIBE_USD_PER_MINUTE", DEFAULT_TRANSCRIBE_USD_PER_MINUTE)
        minutes = (audio_seconds or 0) / 60
        self.transcriptions.append(
            {
                "model": model,
                "audio_seconds": round(audio_seconds, 3) if audio_seconds is not None else None,
                "audio_minutes": round(minutes, 3) if audio_seconds is not None else None,
                "usd_per_minute": usd_per_minute,
                "estimated_usd": round(minutes * usd_per_minute, 6) if audio_seconds is not None else None,
                "input_path": str(input_path),
                "input_bytes": input_path.stat().st_size if input_path.exists() else None,
                "submitted_files": [
                    {
                        "path": str(path),
                        "bytes": path.stat().st_size if path.exists() else None,
                    }
                    for path in submitted_paths
                ],
            }
        )

    def add_chat(self, *, model: str, usage) -> None:
        input_tokens = getattr(usage, "prompt_tokens", None) if usage else None
        output_tokens = getattr(usage, "completion_tokens", None) if usage else None
        total_tokens = getattr(usage, "total_tokens", None) if usage else None
        input_usd_per_1m = env_float("SUMMARY_INPUT_USD_PER_1M", DEFAULT_SUMMARY_INPUT_USD_PER_1M)
        output_usd_per_1m = env_float("SUMMARY_OUTPUT_USD_PER_1M", DEFAULT_SUMMARY_OUTPUT_USD_PER_1M)
        estimated_usd = None
        if input_tokens is not None and output_tokens is not None:
            estimated_usd = (input_tokens / 1_000_000 * input_usd_per_1m) + (
                output_tokens / 1_000_000 * output_usd_per_1m
            )

        self.chat_calls.append(
            {
                "model": model,
                "prompt_tokens": input_tokens,
                "completion_tokens": output_tokens,
                "total_tokens": total_tokens,
                "input_usd_per_1m_tokens": input_usd_per_1m,
                "output_usd_per_1m_tokens": output_usd_per_1m,
                "estimated_usd": round(estimated_usd, 6) if estimated_usd is not None else None,
            }
        )

    def summary(self) -> dict:
        transcription_total = sum(
            item["estimated_usd"] or 0 for item in self.transcriptions
        )
        chat_total = sum(item["estimated_usd"] or 0 for item in self.chat_calls)
        return {
            "transcription_estimated_usd": round(transcription_total, 6),
            "chat_estimated_usd": round(chat_total, 6),
            "total_estimated_usd": round(transcription_total + chat_total, 6),
            "transcriptions": self.transcriptions,
            "chat_calls": self.chat_calls,
            "pricing": {
                "transcribe_usd_per_minute_env": "TRANSCRIBE_USD_PER_MINUTE",
                "summary_input_usd_per_1m_env": "SUMMARY_INPUT_USD_PER_1M",
                "summary_output_usd_per_1m_env": "SUMMARY_OUTPUT_USD_PER_1M",
                "note": "Estimated only. Check the OpenAI usage dashboard for final billed usage.",
            },
        }


@dataclass
class ProcessingError:
    source: str
    episode: str
    stage: str
    reason: str

    def format(self) -> str:
        episode = self.episode or "(no episode)"
        return f"{self.source} - {episode} [{self.stage}]: {self.reason}"


class RunLogger:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._file = self.path.open("a", encoding="utf-8")

    def close(self) -> None:
        self._file.close()

    def log(self, stage: str, message: str, **context: object) -> None:
        payload = " ".join(f"{key}={value}" for key, value in context.items() if value is not None)
        line = f"{datetime.now().isoformat(timespec='seconds')} [{stage}] {message}"
        if payload:
            line = f"{line} | {payload}"
        self._file.write(line + "\n")
        self._file.flush()


def normalize_text(value: str) -> str:
    value = unescape(value or "")
    value = re.sub(r"<[^>]+>", " ", value)
    value = re.sub(r"[ \t\r\f\v]+", " ", value)
    value = re.sub(r"\n\s+", "\n", value)
    value = re.sub(r"\n{3,}", "\n\n", value)
    return value.strip()


def env_float(name: str, default: str) -> float:
    value = os.getenv(name, default)
    try:
        return float(value)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be a number, got: {value}") from exc


def html_to_text(value: str) -> str:
    parser = HTMLTextExtractor()
    parser.feed(value or "")
    text = parser.text()
    return text if text else normalize_text(value)


def get_text(parent: ET.Element, tag: str, default: str = "") -> str:
    node = parent.find(tag)
    return normalize_text(node.text if node is not None and node.text else default)


def get_namespaced_text(parent: ET.Element, path: str, default: str = "") -> str:
    node = parent.find(path, NS)
    return normalize_text(node.text if node is not None and node.text else default)


def parse_duration(value: str) -> int | None:
    if not value:
        return None
    value = value.strip()
    if value.isdigit():
        return int(value)
    parts = value.split(":")
    if not all(part.isdigit() for part in parts):
        return None
    total = 0
    for part in parts:
        total = total * 60 + int(part)
    return total


def fetch_url(url: str) -> bytes:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "podcast-digest/0.1 (+local personal automation)",
            "Accept": "application/rss+xml, application/xml, text/xml, */*",
        },
    )
    with urllib.request.urlopen(request, timeout=45) as response:
        return response.read()


def parse_rss(source: dict, tz: ZoneInfo) -> list[Episode]:
    xml_bytes = fetch_url(source["url"])
    root = ET.fromstring(xml_bytes)
    channel = root.find("channel")
    if channel is None:
        raise ValueError(f"RSS channel not found: {source['name']}")

    episodes: list[Episode] = []
    for item in channel.findall("item"):
        title = get_text(item, "title", "(untitled)")
        guid = get_text(item, "guid", get_text(item, "link", title))
        link = get_text(item, "link")
        pub_text = get_text(item, "pubDate")
        if not pub_text:
            continue

        pub_dt = parsedate_to_datetime(pub_text)
        if pub_dt.tzinfo is None:
            pub_dt = pub_dt.replace(tzinfo=timezone.utc)
        pub_dt = pub_dt.astimezone(tz)

        encoded = get_namespaced_text(item, "content:encoded")
        description = encoded or get_text(item, "description")
        description = html_to_text(description)

        enclosure = item.find("enclosure")
        audio_url = enclosure.attrib.get("url") if enclosure is not None else None
        duration = parse_duration(get_namespaced_text(item, "itunes:duration"))

        episodes.append(
            Episode(
                source_name=source["name"],
                title=title,
                guid=guid,
                link=link,
                pub_dt=pub_dt,
                description=description,
                audio_url=audio_url,
                duration_seconds=duration,
            )
        )
    return episodes


def load_json(path: Path, default):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def validate_config(config: dict) -> None:
    errors: list[str] = []

    if not isinstance(config, dict):
        raise RuntimeError("Config must be a JSON object.")

    timezone_name = config.get("timezone", "Asia/Taipei")
    if not isinstance(timezone_name, str) or not timezone_name.strip():
        errors.append("timezone must be a non-empty string.")
    else:
        try:
            ZoneInfo(timezone_name)
        except Exception:
            errors.append(f"timezone is invalid: {timezone_name}")

    email = config.get("email")
    if email is None:
        errors.append("email is required.")
    elif not isinstance(email, dict):
        errors.append("email must be an object.")
    else:
        recipient = email.get("recipient")
        if not isinstance(recipient, str) or not recipient.strip():
            errors.append("email.recipient must be a non-empty string.")

    sources = config.get("sources")
    if not isinstance(sources, list) or not sources:
        errors.append("sources must be a non-empty array.")
    else:
        for index, source in enumerate(sources, start=1):
            prefix = f"sources[{index}]"
            if not isinstance(source, dict):
                errors.append(f"{prefix} must be an object.")
                continue
            if not isinstance(source.get("name"), str) or not source.get("name", "").strip():
                errors.append(f"{prefix}.name must be a non-empty string.")
            if source.get("type") != "podcast_rss":
                errors.append(f"{prefix}.type must be podcast_rss.")
            url = source.get("url")
            if not isinstance(url, str) or not url.strip():
                errors.append(f"{prefix}.url must be a non-empty string.")
            elif not re.match(r"^https?://", url):
                errors.append(f"{prefix}.url must start with http:// or https://.")

    if errors:
        raise RuntimeError("Invalid config:\n- " + "\n- ".join(errors))


def find_sources(config: dict, source_name: str | None) -> list[dict]:
    sources = [source for source in config.get("sources", []) if source.get("type") == "podcast_rss"]
    if not source_name:
        return sources

    matched = [source for source in sources if source.get("name") == source_name]
    if not matched:
        available = ", ".join(source.get("name", "(unnamed)") for source in sources)
        raise RuntimeError(f"Source not found: {source_name}. Available sources: {available}")
    return matched


def latest_episode(source: dict, tz: ZoneInfo) -> Episode:
    episodes = parse_rss(source, tz)
    if not episodes:
        raise RuntimeError(f"No episodes found for source: {source['name']}")
    return max(episodes, key=lambda episode: episode.pub_dt)


def selected_dates(target: date, lookback_days: int) -> set[date]:
    return {target - timedelta(days=offset) for offset in range(lookback_days + 1)}


def download_audio(url: str, target: Path) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(url, headers={"User-Agent": "podcast-digest/0.1"})
    with urllib.request.urlopen(request, timeout=120) as response:
        with target.open("wb") as file:
            shutil.copyfileobj(response, file)
    return target


def get_audio_duration_seconds(audio_path: Path) -> float | None:
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        return None

    ffprobe = Path(ffmpeg).with_name("ffprobe.exe")
    probe_cmd = str(ffprobe) if ffprobe.exists() else "ffprobe"
    try:
        result = subprocess.run(
            [
                probe_cmd,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(audio_path),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except FileNotFoundError:
        return None
    if result.returncode != 0:
        return None
    try:
        return float(result.stdout.strip())
    except ValueError:
        return None


def find_ffmpeg() -> str | None:
    configured = os.getenv("FFMPEG_PATH")
    if configured:
        configured_path = Path(configured)
        if configured_path.exists():
            return str(configured_path)
        resolved = shutil.which(configured)
        if resolved:
            return resolved

    local_ffmpeg = ROOT / "tools" / "ffmpeg" / "bin" / "ffmpeg.exe"
    if local_ffmpeg.exists():
        return str(local_ffmpeg)

    path_ffmpeg = shutil.which("ffmpeg")
    if path_ffmpeg:
        return path_ffmpeg

    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def get_ffmpeg_version(ffmpeg: str) -> str:
    result = subprocess.run([ffmpeg, "-version"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "ffmpeg -version failed.")
    return result.stdout.splitlines()[0] if result.stdout else ffmpeg


def split_audio_if_needed(audio_path: Path, max_mb: int, segment_dir: Path | None = None) -> list[Path]:
    max_bytes = max_mb * 1024 * 1024
    if audio_path.stat().st_size <= max_bytes:
        return [audio_path]

    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError(
            f"{audio_path.name} is larger than {max_mb} MB. Install ffmpeg, set FFMPEG_PATH, "
            "or set TRANSCRIBE_AUDIO=false."
        )

    segment_dir = segment_dir or (audio_path.parent / "segments")
    segment_dir.mkdir(parents=True, exist_ok=True)
    pattern = str(segment_dir / "part_%03d.mp3")
    cmd = [
        ffmpeg,
        "-y",
        "-i",
        str(audio_path),
        "-f",
        "segment",
        "-segment_time",
        str(DEFAULT_SEGMENT_SECONDS),
        "-c",
        "copy",
        pattern,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    parts = sorted(segment_dir.glob("part_*.mp3"))

    if result.returncode != 0 or not parts or any(part.stat().st_size > max_bytes for part in parts):
        for part in parts:
            part.unlink(missing_ok=True)
        cmd = [
            ffmpeg,
            "-y",
            "-i",
            str(audio_path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            os.getenv("AUDIO_SAMPLE_RATE", DEFAULT_AUDIO_SAMPLE_RATE),
            "-b:a",
            os.getenv("AUDIO_BITRATE", DEFAULT_AUDIO_BITRATE),
            "-f",
            "segment",
            "-segment_time",
            str(DEFAULT_SEGMENT_SECONDS),
            pattern,
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)
        parts = sorted(segment_dir.glob("part_*.mp3"))

    if result.returncode != 0 or not parts:
        raise RuntimeError(f"ffmpeg failed to split audio: {result.stderr.strip()}")
    if any(part.stat().st_size > max_bytes for part in parts):
        raise RuntimeError(f"Some audio segments are still larger than {max_mb} MB.")
    return parts


def compress_audio(input_path: Path, output_path: Path) -> Path:
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("ffmpeg not found. Install it, set FFMPEG_PATH, or install imageio-ffmpeg.")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    bitrate = os.getenv("AUDIO_BITRATE", DEFAULT_AUDIO_BITRATE)
    sample_rate = os.getenv("AUDIO_SAMPLE_RATE", DEFAULT_AUDIO_SAMPLE_RATE)
    cmd = [
        ffmpeg,
        "-y",
        "-i",
        str(input_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        sample_rate,
        "-b:a",
        bitrate,
        str(output_path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg failed to compress audio: {result.stderr.strip()}")
    return output_path


def print_ffmpeg_status() -> int:
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        print("ffmpeg not found. Install it, place it at tools/ffmpeg/bin/ffmpeg.exe, or set FFMPEG_PATH.")
        return 1

    print(f"ffmpeg: {ffmpeg}")
    print(get_ffmpeg_version(ffmpeg))
    return 0


def split_audio_command(audio_path: Path, max_mb: int) -> int:
    if not audio_path.exists():
        raise RuntimeError(f"Audio file not found: {audio_path}")

    output_dir = DATA_DIR / "audio_segments" / audio_path.stem
    if output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    parts = split_audio_if_needed(audio_path, max_mb=max_mb, segment_dir=output_dir)
    print(f"Created {len(parts)} segment(s) in {output_dir}")
    for part in parts:
        print(f"- {part.name}: {part.stat().st_size / 1024 / 1024:.2f} MB")
    return 0


def compress_audio_command(audio_path: Path) -> int:
    if not audio_path.exists():
        raise RuntimeError(f"Audio file not found: {audio_path}")

    output_path = DATA_DIR / "audio_compressed" / f"{audio_path.stem}-mono-{os.getenv('AUDIO_BITRATE', DEFAULT_AUDIO_BITRATE)}.mp3"
    compressed = compress_audio(audio_path, output_path)
    original_mb = audio_path.stat().st_size / 1024 / 1024
    compressed_mb = compressed.stat().st_size / 1024 / 1024
    ratio = compressed_mb / original_mb if original_mb else 0
    print(f"Compressed audio written to {compressed}")
    print(f"Original: {original_mb:.2f} MB")
    print(f"Compressed: {compressed_mb:.2f} MB ({ratio:.1%})")
    return 0


def analyze_audio_command(args: argparse.Namespace) -> int:
    audio_path = args.analyze_audio
    if not audio_path.exists():
        raise RuntimeError(f"Audio file not found: {audio_path}")

    try:
        from openai import OpenAI
    except ModuleNotFoundError as exc:
        raise RuntimeError("openai is not installed. Run: python -m pip install -r requirements.txt") from exc

    client = OpenAI()
    max_mb = int(os.getenv("AUDIO_MAX_MB", "24"))
    cost_tracker = CostTracker()
    transcript = transcribe_audio_file(client, audio_path, max_mb=max_mb, cost_tracker=cost_tracker)

    episode = Episode(
        source_name=args.audio_source,
        title=args.audio_title or audio_path.stem,
        guid=audio_path.stem,
        link=args.audio_link or "",
        pub_dt=datetime.now(ZoneInfo("Asia/Taipei")),
        description="",
        audio_url=None,
        duration_seconds=None,
    )
    analysis = summarize_episode(client, episode, transcript, cost_tracker=cost_tracker)

    transcript_path = DATA_DIR / "transcripts" / f"{audio_path.stem}.txt"
    transcript_path.parent.mkdir(parents=True, exist_ok=True)
    transcript_path.write_text(transcript, encoding="utf-8")

    output_path = OUTPUT_DIR / f"{audio_path.stem}-analysis.txt"
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    output_path.write_text(analysis, encoding="utf-8")
    cost_path = COST_DIR / f"{audio_path.stem}-cost.json"
    write_cost_report(
        cost_path,
        episode=episode,
        cost_tracker=cost_tracker,
        artifacts={
            "audio_path": str(audio_path),
            "audio_bytes": audio_path.stat().st_size if audio_path.exists() else None,
            "transcript_path": str(transcript_path),
            "transcript_bytes": transcript_path.stat().st_size if transcript_path.exists() else None,
            "analysis_path": str(output_path),
            "analysis_bytes": output_path.stat().st_size if output_path.exists() else None,
        },
    )

    print(f"Transcript written to {transcript_path}")
    print(f"Analysis written to {output_path}")
    print(f"Cost report written to {cost_path}")
    return 0


def transcribe_audio_file(
    client,
    audio_path: Path,
    max_mb: int,
    cost_tracker: CostTracker | None = None,
) -> str:
    model = os.getenv("OPENAI_TRANSCRIBE_MODEL", "whisper-1")
    parts = split_audio_if_needed(audio_path, max_mb=max_mb)
    audio_seconds = get_audio_duration_seconds(audio_path)

    transcripts: list[str] = []
    for index, part in enumerate(parts, start=1):
        print(f"  transcribing segment {index}/{len(parts)}: {part.name}")
        with part.open("rb") as audio_file:
            result = client.audio.transcriptions.create(
                model=model,
                file=audio_file,
                language="zh",
                response_format="text",
            )
        transcripts.append(str(result).strip())
    if cost_tracker:
        cost_tracker.add_transcription(
            model=model,
            audio_seconds=audio_seconds,
            input_path=audio_path,
            submitted_paths=parts,
        )
    return "\n\n".join(part for part in transcripts if part)


def transcribe_episode(
    client,
    episode: Episode,
    max_mb: int,
    cost_tracker: CostTracker | None = None,
    run_logger: RunLogger | None = None,
) -> str:
    if not episode.audio_url:
        return ""

    model = os.getenv("OPENAI_TRANSCRIBE_MODEL", "whisper-1")
    with tempfile.TemporaryDirectory(prefix="podcast_digest_") as temp:
        audio_path = Path(temp) / f"{safe_filename(episode.guid)}.mp3"
        if run_logger:
            run_logger.log("download", "downloading audio", source=episode.source_name, episode=episode.title, path=audio_path)
        download_audio(episode.audio_url, audio_path)
        if run_logger:
            run_logger.log("download", "audio downloaded", source=episode.source_name, episode=episode.title, path=audio_path)

        compressed_path = Path(temp) / f"{safe_filename(episode.guid)}_compressed.mp3"
        if run_logger:
            run_logger.log(
                "compression",
                "compressing audio",
                source=episode.source_name,
                episode=episode.title,
                path=compressed_path,
            )
        compress_audio(audio_path, compressed_path)
        if run_logger:
            run_logger.log(
                "compression",
                "audio compressed",
                source=episode.source_name,
                episode=episode.title,
                path=compressed_path,
            )

        parts = split_audio_if_needed(compressed_path, max_mb=max_mb)
        audio_seconds = episode.duration_seconds or get_audio_duration_seconds(compressed_path)

        transcripts: list[str] = []
        for index, part in enumerate(parts, start=1):
            print(f"  transcribing segment {index}/{len(parts)}: {part.name}")
            with part.open("rb") as audio_file:
                result = client.audio.transcriptions.create(
                    model=model,
                    file=audio_file,
                    language="zh",
                    response_format="text",
                )
            transcripts.append(str(result).strip())
        if cost_tracker:
            cost_tracker.add_transcription(
                model=model,
                audio_seconds=float(audio_seconds) if audio_seconds is not None else None,
                input_path=compressed_path,
                submitted_paths=parts,
            )
    return "\n\n".join(part for part in transcripts if part)


def safe_filename(value: str) -> str:
    value = re.sub(r"[^A-Za-z0-9_.-]+", "_", value)
    value = re.sub(r"_+", "_", value).strip("_.-")
    return value[:80] or "episode"


def episode_slug(episode: Episode) -> str:
    return safe_filename(f"{episode.source_name}-{episode.title}").lower()


def write_cost_report(
    path: Path,
    *,
    episode: Episode,
    cost_tracker: CostTracker,
    artifacts: dict,
) -> None:
    report = {
        "episode": {
            "source": episode.source_name,
            "title": episode.title,
            "guid": episode.guid,
            "link": episode.link,
            "pub_dt": episode.pub_dt.isoformat(),
            "duration_seconds": episode.duration_seconds,
        },
        "artifacts": artifacts,
        "costs": cost_tracker.summary(),
    }
    save_json(path, report)


def process_single_episode_command(args: argparse.Namespace, config: dict, tz: ZoneInfo) -> int:
    if not args.source_name:
        raise RuntimeError("--latest-only requires --source-name.")

    try:
        from openai import OpenAI
    except ModuleNotFoundError as exc:
        raise RuntimeError("openai is not installed. Run: python -m pip install -r requirements.txt") from exc

    sources = find_sources(config, args.source_name)
    run_logger = create_run_logger(datetime.now(tz).date())
    with contextlib.closing(run_logger):
        run_logger.log("start", "single episode run started", source=args.source_name)
        try:
            run_logger.log("rss", "fetching latest episode", source=sources[0]["name"], url=sources[0].get("url"))
            episode = latest_episode(sources[0], tz)
            run_logger.log("rss", "latest episode selected", source=episode.source_name, episode=episode.title)
            if not episode.audio_url:
                raise RuntimeError(f"Latest episode has no audio URL: {episode.title}")

            client = OpenAI()
            max_mb = int(os.getenv("AUDIO_MAX_MB", "24"))
            bitrate = os.getenv("AUDIO_BITRATE", DEFAULT_AUDIO_BITRATE)
            slug = episode_slug(episode)

            AUDIO_DIR.mkdir(parents=True, exist_ok=True)
            COMPRESSED_AUDIO_DIR.mkdir(parents=True, exist_ok=True)
            TRANSCRIPT_DIR.mkdir(parents=True, exist_ok=True)
            OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
            COST_DIR.mkdir(parents=True, exist_ok=True)

            audio_path = AUDIO_DIR / f"{slug}.mp3"
            compressed_path = COMPRESSED_AUDIO_DIR / f"{slug}-mono-{bitrate}.mp3"
            transcript_path = TRANSCRIPT_DIR / f"{slug}-transcript.txt"
            analysis_path = OUTPUT_DIR / f"{slug}-analysis.txt"
            cost_path = COST_DIR / f"{slug}-cost.json"

            print(f"Latest episode: {episode.source_name} - {episode.title}")
            if args.force or not audio_path.exists():
                print(f"Downloading audio to {audio_path}")
                run_logger.log("download", "downloading audio", source=episode.source_name, episode=episode.title, path=audio_path)
                download_audio(episode.audio_url, audio_path)
            else:
                print(f"Using existing audio: {audio_path}")
                run_logger.log("download", "using existing audio", source=episode.source_name, episode=episode.title, path=audio_path)

            if args.force or not compressed_path.exists():
                print(f"Compressing audio to {compressed_path}")
                run_logger.log("compression", "compressing audio", source=episode.source_name, episode=episode.title, path=compressed_path)
                compress_audio(audio_path, compressed_path)
            else:
                print(f"Using existing compressed audio: {compressed_path}")
                run_logger.log(
                    "compression",
                    "using existing compressed audio",
                    source=episode.source_name,
                    episode=episode.title,
                    path=compressed_path,
                )

            cost_tracker = CostTracker()
            run_logger.log("transcription", "transcribing audio", source=episode.source_name, episode=episode.title)
            transcript = transcribe_audio_file(client, compressed_path, max_mb=max_mb, cost_tracker=cost_tracker)
            transcript_path.write_text(transcript, encoding="utf-8")

            run_logger.log("summary", "summarizing episode", source=episode.source_name, episode=episode.title)
            analysis = summarize_episode(client, episode, transcript, cost_tracker=cost_tracker)
            analysis_path.write_text(analysis, encoding="utf-8")

            artifacts = {
                "audio_path": str(audio_path),
                "audio_bytes": audio_path.stat().st_size if audio_path.exists() else None,
                "compressed_audio_path": str(compressed_path),
                "compressed_audio_bytes": compressed_path.stat().st_size if compressed_path.exists() else None,
                "transcript_path": str(transcript_path),
                "transcript_bytes": transcript_path.stat().st_size if transcript_path.exists() else None,
                "analysis_path": str(analysis_path),
                "analysis_bytes": analysis_path.stat().st_size if analysis_path.exists() else None,
            }
            write_cost_report(cost_path, episode=episode, cost_tracker=cost_tracker, artifacts=artifacts)
            run_logger.log("cost", "cost report written", source=episode.source_name, episode=episode.title, path=cost_path)

            summary = cost_tracker.summary()
            print(f"Transcript written to {transcript_path}")
            print(f"Analysis written to {analysis_path}")
            print(f"Cost report written to {cost_path}")
            print(f"Run log written to {run_logger.path}")
            print(f"Estimated total cost: ${summary['total_estimated_usd']:.6f}")
            run_logger.log("finish", "single episode run completed", cost=summary["total_estimated_usd"])
            return 0
        except Exception as exc:
            run_logger.log("finish", "single episode run failed", error=sanitize_error(exc))
            raise


def sanitize_error(exc: Exception) -> str:
    message = str(exc)
    if "Incorrect API key provided" in message or "invalid_api_key" in message:
        return "OpenAI API key invalid. Please update OPENAI_API_KEY in .env."
    if "insufficient_quota" in message or "exceeded your current quota" in message:
        return "OpenAI API quota exceeded. Please check project billing/limits for this API key."
    return message


def call_openai_chat_with_powershell(model: str, messages: list[dict], temperature: float) -> str:
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is not set.")

    payload = json.dumps(
        {
            "model": model,
            "messages": messages,
            "temperature": temperature,
        },
        ensure_ascii=False,
    )
    script = r"""
[Console]::InputEncoding = [System.Text.Encoding]::UTF8
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$body = [Console]::In.ReadToEnd()
$headers = @{
  "Authorization" = "Bearer $env:OPENAI_API_KEY"
  "Content-Type" = "application/json; charset=utf-8"
}
$bodyBytes = [System.Text.Encoding]::UTF8.GetBytes($body)
$webResponse = Invoke-WebRequest -Uri "https://api.openai.com/v1/chat/completions" -Method Post -Headers $headers -Body $bodyBytes -UseBasicParsing
$stream = $webResponse.RawContentStream
$stream.Position = 0
$reader = New-Object System.IO.StreamReader($stream, [System.Text.Encoding]::UTF8)
$json = $reader.ReadToEnd()
$response = $json | ConvertFrom-Json
$content = $response.choices[0].message.content
[Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($content))
""".strip()

    result = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
        input=payload,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "PowerShell OpenAI request failed.")
    return base64.b64decode(result.stdout.strip()).decode("utf-8")


def call_openai_chat(
    client,
    model: str,
    messages: list[dict],
    temperature: float = 0.2,
    cost_tracker: CostTracker | None = None,
) -> str:
    backend = os.getenv("OPENAI_CHAT_BACKEND", "auto").lower()
    if backend == "powershell":
        return call_openai_chat_with_powershell(model, messages, temperature)

    try:
        response = client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=temperature,
        )
        if cost_tracker:
            cost_tracker.add_chat(model=model, usage=getattr(response, "usage", None))
        return response.choices[0].message.content or ""
    except Exception as exc:
        if backend == "auto" and "Connection error" in str(exc):
            return call_openai_chat_with_powershell(model, messages, temperature)
        raise


def summarize_episode(client, episode: Episode, transcript: str, cost_tracker: CostTracker | None = None) -> str:
    model = os.getenv("OPENAI_SUMMARY_MODEL", "gpt-4o-mini")
    source_text = transcript.strip() if transcript.strip() else episode.description
    if not source_text:
        source_text = "(沒有可用文字稿或節目描述)"

    prompt = f"""
你是繁體中文 Podcast 財經摘要編輯，不是投資顧問。請根據 Podcast 文字稿或節目描述，整理成可追蹤的市場筆記。

處理原則：
- 使用繁體中文。
- 只根據原文內容，不補外部資料。
- 聚焦財經、投資、題材、產業、總經、政策、公司、資產價格與市場情緒。
- 忽略廣告、贊助商資訊、折扣碼、產品推廣、工商口播，不要放入摘要或投資分析。
- 其他與金融、投資、廣告無關的話題請放到「其他」，不要硬轉成市場觀點。
- 區分「事實」、「主持人/來賓觀點」、「推測或需要查證」。
- 不要提供個人化投資建議；可寫「可能影響」、「需追蹤」與「待驗證」。
- 若原文資訊不足，請明說「資訊不足，無法判斷」，不要腦補。
- 多空評價預設為「中性」；只有原文有明確理由時才可改成看多或看空。
- 「題材」只整理節目討論的市場主題、政策主題、技術主題、產業鏈或供需變化；不要把單一公司放入題材。
- 節目提到的每一家公司都必須在「公司」中獨立一個小節；每家公司先整理討論內容，最後給予保守評價。

請用以下格式：
## 一、本集一句話摘要

## 二、投資相關重點
- 重點：
- 原文依據：
- 事實 / 觀點 / 推測：
- 可能影響：
- 待查證：
- 信心程度：高 / 中 / 低

## 三、總經 / 大盤 / 市場情緒

### 市場訊號
- 總經：
- 大盤：
- 產業趨勢：
- 市場情緒：

### 評價
看多 / 看空 / 中性

### 理由
-

### 信心程度
高 / 中 / 低

## 四、題材

排除單一個股或單一公司；只放跨公司、產業鏈、政策、技術、需求、供給、價格、資金流或市場敘事等題材。

### 清單
- 題材：
  - 討論內容：
  - 原文依據：
  - 涉及產業 / 資產 / 政策：
  - 可能影響：
  - 待查證：
  - 評價：看多 / 看空 / 中性
  - 信心程度：高 / 中 / 低

## 五、公司

### 清單
- 公司：
  - 提到內容：
  - 原文依據：
  - 主持人/來賓觀點：
  - 利多因素：
  - 利空因素：
  - 待查證：
  - 評價：看多 / 看空 / 中性
  - 信心程度：高 / 中 / 低

## 六、需追蹤事項
-

## 七、其他
排除金融、投資、廣告、贊助商、工商、折扣碼、產品推廣與低資訊量閒聊。
只列出節目內花最多時間討論、且仍值得保留的 1 至最多 3 項非金融 / 非投資內容。
- 內容：
- 討論重點：
- 約略篇幅：高 / 中 / 低

## 八、可放入每日 Digest 的短版
300 字以內，保守、清楚、不可像投資建議。

Podcast：{episode.source_name}
標題：{episode.title}
發布時間：{episode.pub_dt.isoformat()}
連結：{episode.link}

文字內容：
{source_text[:90000]}
""".strip()

    return call_openai_chat(
        client,
        model=model,
        messages=[
            {"role": "system", "content": "你是嚴謹、克制、重視可查證性的繁體中文財經分析助理。"},
            {"role": "user", "content": prompt},
        ],
        temperature=0.2,
        cost_tracker=cost_tracker,
    )


def build_daily_digest(
    client,
    target: date,
    episode_summaries: list[tuple[Episode, str]],
    cost_tracker: CostTracker | None = None,
) -> str:
    if not episode_summaries:
        return f"# Podcast 財經摘要 - {target.isoformat()}\n\n今天沒有偵測到新集數。"

    joined = []
    for episode, summary in episode_summaries:
        joined.append(
            f"## {episode.source_name} - {episode.title}\n"
            f"發布：{episode.pub_dt.strftime('%Y-%m-%d %H:%M')}\n"
            f"連結：{episode.link}\n\n{summary}"
        )

    model = os.getenv("OPENAI_SUMMARY_MODEL", "gpt-4o-mini")
    prompt = f"""
請把以下多集 Podcast 摘要整合成一封 5 到 15 分鐘可讀完的每日財經 digest。

格式：
# Podcast 財經摘要 - {target.isoformat()}

## 一、整體方向：總經 / 大盤

### 重點摘要
-

### 市場訊號
- 總經：
- 大盤：
- 產業趨勢：
- 市場情緒：

### 評價
看多 / 看空 / 中性

### 理由
-

## 二、題材
排除單一公司，整理跨公司、產業鏈、政策、技術、供需、價格、資金流或市場敘事。

### 看多
-

### 看空
-

### 中性
-

### 需追蹤
-

## 三、公司
節目提到的公司需各自獨立整理，不要合併成一段。

### 公司名稱
- 討論內容：
- 評價：看多 / 看空 / 中性
- 理由：
- 待查證：

## 四、逐集摘要
### 節目名稱 - 標題
- 整體方向：
- 題材：
- 公司：
- 評價：

## 五、風險與查證
- ...

## 六、其他
排除金融、投資、廣告、贊助商、工商、折扣碼、產品推廣與低資訊量閒聊。
只列出所有素材中花最多時間討論、且仍值得保留的 1 至最多 3 項非金融 / 非投資內容。
- 內容：
- 討論重點：
- 來源集數：

請避免投資建議口吻，改用「可能影響」、「需追蹤」、「待驗證」。
多空評價必須保守；沒有足夠證據時給「中性」。
彙整時請忽略廣告、贊助商、折扣碼、產品推廣與工商口播。
其他與金融、投資、廣告無關的話題只能放在「其他」，不要放進總經、大盤、題材、公司或投資結論。

素材：
{chr(10).join(joined)}
""".strip()

    digest = call_openai_chat(
        client,
        model=model,
        messages=[
            {"role": "system", "content": "你是嚴謹的繁體中文財經編輯，擅長把長音訊整理成高訊號每日摘要。"},
            {"role": "user", "content": prompt},
        ],
        temperature=0.2,
        cost_tracker=cost_tracker,
    )
    links = []
    for episode, _summary in episode_summaries:
        link = episode.link or "原始連結未提供"
        links.append(f"- {episode.source_name} - {episode.title}: {link}")
    return digest.rstrip() + "\n\n## 原始集數連結\n" + "\n".join(links)


def send_email(config: dict, subject: str, body: str) -> None:
    host = os.getenv("SMTP_HOST", "smtp.gmail.com")
    port = int(os.getenv("SMTP_PORT", "465"))
    user = os.getenv("SMTP_USER")
    password = os.getenv("SMTP_PASSWORD")
    sender = os.getenv("MAIL_FROM") or user
    recipient = config["email"]["recipient"]

    missing = [name for name, value in {
        "SMTP_USER": user,
        "SMTP_PASSWORD": password,
        "MAIL_FROM/SMTP_USER": sender,
    }.items() if not value]
    if missing:
        raise RuntimeError(f"Missing email settings: {', '.join(missing)}")

    message = EmailMessage()
    message["From"] = sender
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(body)

    with smtplib.SMTP_SSL(host, port) as smtp:
        smtp.login(user, password)
        smtp.send_message(message)


def create_run_logger(target: date) -> RunLogger:
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    return RunLogger(LOG_DIR / f"{target.isoformat()}-{timestamp}.log")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Create a daily finance podcast digest.")
    parser.add_argument("--config", type=Path, default=CONFIG_PATH)
    parser.add_argument("--date", help="Target local date, YYYY-MM-DD. Defaults to today.")
    parser.add_argument("--lookback-days", type=int, default=0)
    parser.add_argument("--source-name", help="Only process the podcast source with this exact name.")
    parser.add_argument("--latest-only", action="store_true", help="Process the latest episode for --source-name.")
    parser.add_argument("--dry-run", action="store_true", help="Preview output without updating processed state.")
    parser.add_argument("--send-email", action="store_true", help="Send the generated digest by email.")
    parser.add_argument("--force", action="store_true", help="Reprocess episodes even if they are in state.json.")
    parser.add_argument("--check-ffmpeg", action="store_true", help="Print ffmpeg path/version and exit.")
    parser.add_argument("--split-audio", type=Path, help="Split a local audio file into transcription-sized chunks.")
    parser.add_argument("--compress-audio", type=Path, help="Compress a local audio file for transcription.")
    parser.add_argument("--analyze-audio", type=Path, help="Transcribe and analyze a local audio file.")
    parser.add_argument("--audio-title", default="", help="Title used with --analyze-audio.")
    parser.add_argument("--audio-source", default="Local audio", help="Source name used with --analyze-audio.")
    parser.add_argument("--audio-link", default="", help="Source link used with --analyze-audio.")
    return parser.parse_args()


def run_daily_digest(args: argparse.Namespace, config: dict, tz: ZoneInfo) -> int:
    target = datetime.now(tz).date() if not args.date else date.fromisoformat(args.date)
    dates = selected_dates(target, args.lookback_days)
    send_empty = os.getenv("SEND_EMPTY_EMAIL", "false").lower() == "true"
    transcribe_audio = os.getenv("TRANSCRIBE_AUDIO", "true").lower() == "true"
    max_mb = int(os.getenv("AUDIO_MAX_MB", "24"))

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    COST_DIR.mkdir(parents=True, exist_ok=True)

    run_logger = create_run_logger(target)
    with contextlib.closing(run_logger):
        run_logger.log("start", "daily digest run started", target_date=target.isoformat(), dry_run=args.dry_run)
        state = load_json(STATE_PATH, default={"processed": {}})
        processed = state.setdefault("processed", {})

        print(f"Target dates: {', '.join(sorted(d.isoformat() for d in dates))}")
        episodes: list[Episode] = []
        processing_errors: list[ProcessingError] = []
        for source in find_sources(config, args.source_name):
            source_name = source.get("name", "(unnamed)")
            print(f"Fetching {source_name}")
            run_logger.log("rss", "fetching source", source=source_name, url=source.get("url"))
            try:
                source_episodes = parse_rss(source, tz)
            except Exception as exc:
                error = ProcessingError(
                    source=source_name,
                    episode="",
                    stage="rss",
                    reason=sanitize_error(exc),
                )
                processing_errors.append(error)
                run_logger.log("rss", "source failed", source=source_name, error=error.reason)
                print(f"ERROR: {error.format()}", file=sys.stderr)
                continue

            for episode in source_episodes:
                if episode.pub_dt.date() in dates:
                    episodes.append(episode)
            run_logger.log("rss", "source fetched", source=source_name, episodes=len(source_episodes))

        episodes.sort(key=lambda item: item.pub_dt)
        pending = [episode for episode in episodes if args.force or episode.key not in processed]

        print(f"Found {len(episodes)} episode(s), pending {len(pending)}.")
        run_logger.log("selection", "episodes selected", found=len(episodes), pending=len(pending))
        if not pending and not send_empty and not processing_errors:
            print("No pending episodes. Skipping output.")
            run_logger.log("finish", "no pending episodes; output skipped")
            return 0

        try:
            from openai import OpenAI
        except ModuleNotFoundError as exc:
            raise RuntimeError("openai is not installed. Run: python -m pip install -r requirements.txt") from exc

        client = OpenAI()
        cost_tracker = CostTracker()
        episode_summaries: list[tuple[Episode, str]] = []

        for episode in pending:
            print(f"Processing {episode.source_name}: {episode.title}")
            run_logger.log("episode", "processing started", source=episode.source_name, episode=episode.title)
            try:
                transcript = ""
                if transcribe_audio and episode.audio_url:
                    run_logger.log("transcription", "transcribing episode", source=episode.source_name, episode=episode.title)
                    transcript = transcribe_episode(
                        client,
                        episode,
                        max_mb=max_mb,
                        cost_tracker=cost_tracker,
                        run_logger=run_logger,
                    )
                run_logger.log("summary", "summarizing episode", source=episode.source_name, episode=episode.title)
                summary = summarize_episode(client, episode, transcript, cost_tracker=cost_tracker)
                episode_summaries.append((episode, summary))

                if not args.dry_run:
                    processed[episode.key] = {
                        "source": episode.source_name,
                        "title": episode.title,
                        "guid": episode.guid,
                        "pub_dt": episode.pub_dt.isoformat(),
                        "processed_at": datetime.now(tz).isoformat(),
                    }
                run_logger.log("episode", "processing completed", source=episode.source_name, episode=episode.title)
            except Exception as exc:  # Keep the digest running even if one episode fails.
                error = ProcessingError(
                    source=episode.source_name,
                    episode=episode.title,
                    stage="episode",
                    reason=sanitize_error(exc),
                )
                processing_errors.append(error)
                run_logger.log(
                    "episode",
                    "processing failed",
                    source=episode.source_name,
                    episode=episode.title,
                    error=error.reason,
                )
                print(f"ERROR: {error.format()}", file=sys.stderr)

        if episode_summaries:
            run_logger.log("digest", "building daily digest", summaries=len(episode_summaries))
            digest = build_daily_digest(client, target, episode_summaries, cost_tracker=cost_tracker)
        else:
            digest = f"# Podcast 財經摘要 - {target.isoformat()}\n\n偵測到 {len(pending)} 集待處理，但沒有成功產生摘要。"
        if processing_errors:
            digest += "\n\n## 處理錯誤\n" + "\n".join(f"- {error.format()}" for error in processing_errors)

        output_path = OUTPUT_DIR / f"{target.isoformat()}.txt"
        output_path.write_text(digest, encoding="utf-8")
        cost_path = COST_DIR / f"{target.isoformat()}.json"
        save_json(
            cost_path,
            {
                "target_date": target.isoformat(),
                "episodes_found": len(episodes),
                "episodes_pending": len(pending),
                "episodes_summarized": len(episode_summaries),
                "errors": [
                    {
                        "source": error.source,
                        "episode": error.episode,
                        "stage": error.stage,
                        "reason": error.reason,
                    }
                    for error in processing_errors
                ],
                "log_path": str(run_logger.path),
                "costs": cost_tracker.summary(),
            },
        )
        run_logger.log("cost", "cost report written", path=cost_path)

        subject = f"{config['email'].get('subject_prefix', '[Podcast Digest]')} {target.isoformat()}"
        if args.dry_run:
            print("\n--- DRY RUN DIGEST ---\n")
            print(textwrap.shorten(digest.replace("\n", " "), width=2000, placeholder=" ..."))
            print(f"\nDigest written to {output_path}")
            print(f"Cost report written to {cost_path}")
            print(f"Run log written to {run_logger.path}")
            run_logger.log("finish", "dry run completed", digest_path=output_path, cost_path=cost_path)
            return 0

        if args.send_email:
            run_logger.log("email", "sending email", recipient=config["email"]["recipient"])
            send_email(config, subject, digest)
            print(f"Email sent to {config['email']['recipient']}")

        save_json(STATE_PATH, state)
        print(f"Digest written to {output_path}")
        print(f"Cost report written to {cost_path}")
        print(f"Run log written to {run_logger.path}")
        run_logger.log("finish", "daily digest run completed", digest_path=output_path, cost_path=cost_path)
        return 0


def main() -> int:
    try:
        from dotenv import load_dotenv

        load_dotenv(ROOT / ".env")
    except ModuleNotFoundError:
        if (ROOT / ".env").exists():
            raise RuntimeError("python-dotenv is not installed. Run: python -m pip install -r requirements.txt")
    args = parse_args()

    if args.check_ffmpeg:
        return print_ffmpeg_status()

    if args.split_audio:
        max_mb = int(os.getenv("AUDIO_MAX_MB", "24"))
        return split_audio_command(args.split_audio, max_mb=max_mb)

    if args.compress_audio:
        return compress_audio_command(args.compress_audio)

    if args.analyze_audio:
        return analyze_audio_command(args)

    config = load_json(args.config, default={})
    validate_config(config)
    tz = ZoneInfo(config.get("timezone", "Asia/Taipei"))
    if args.latest_only:
        return process_single_episode_command(args, config, tz)
    return run_daily_digest(args, config, tz)


if __name__ == "__main__":
    raise SystemExit(main())
