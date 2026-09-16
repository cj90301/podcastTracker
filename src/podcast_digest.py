from __future__ import annotations

import argparse
import base64
import contextlib
import json
import mimetypes
import os
import re
import shutil
import sqlite3
import smtplib
import ssl
import subprocess
import sys
import tempfile
import textwrap
import time
import urllib.request
from html import escape
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from email.header import Header
from email.message import EmailMessage
from email.policy import SMTP
from email.utils import parseaddr
from pathlib import Path
from zoneinfo import ZoneInfo

from analysis_backfill import backfill_episode_analyses
from analysis_store import DailyDigestRecord, EpisodeAnalysisRecord, EpisodeAnalysisStore
from episode_signals import STANCE_BEARISH, STANCE_BULLISH, STANCE_NEUTRAL, build_episode_radar_metadata
from podcast_models import Episode
from rss_reader import find_sources, latest_episode, parse_rss
from storage import load_json, save_json
from synthesis_periods import SynthesisReportPeriod, scheduled_synthesis_report_period
from synthesis_reports import build_email_subject as build_synthesis_email_subject
from synthesis_reports import extract_mentions_with_model, generate_scheduled_synthesis_report
from text_utils import normalize_text
from transcription_backends import build_transcriber, check_transcriber

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "config" / "sources.json"
SOURCE_ENGLISH_NAMES_PATH = ROOT / "config" / "source_english_names.json"
PROMPT_YAML_PATH = ROOT / "config" / "analysis_prompts.yaml"
PROMPT_YAML_EXAMPLE_PATH = ROOT / "config" / "analysis_prompts.yaml.example"
DATA_DIR = ROOT / "data"
ANALYSIS_DB_PATH = DATA_DIR / "podcast_tracker.db"
STATE_PATH = DATA_DIR / "state.json"
OUTPUT_DIR = DATA_DIR / "digests"
SYNTHESIS_OUTPUT_DIR = DATA_DIR / "synthesis_reports"
AUDIO_DIR = DATA_DIR / "audio"
COMPRESSED_AUDIO_DIR = DATA_DIR / "audio_compressed"
TRANSCRIPT_DIR = DATA_DIR / "transcripts"
COST_DIR = DATA_DIR / "costs"
LOG_DIR = DATA_DIR / "logs"
DEFAULT_SEGMENT_SECONDS = 1200
DEFAULT_TRANSCRIBE_MAX_RETRIES = 3
DEFAULT_TRANSCRIBE_RETRY_BACKOFF_SECONDS = 2.0
DEFAULT_TRANSCRIBE_TIMEOUT_SECONDS = 180.0
DEFAULT_EPISODE_RETRY_MAX_ATTEMPTS = 3
DEFAULT_EPISODE_RETRY_BACKOFF_SECONDS = 3600
DEFAULT_EPISODE_RETRY_MAX_BACKOFF_SECONDS = 86400
DEFAULT_AUDIO_BITRATE = "48k"
DEFAULT_AUDIO_SAMPLE_RATE = "16000"
DEFAULT_TRANSCRIBE_USD_PER_MINUTE = "0.006"
DEFAULT_SUMMARY_INPUT_USD_PER_1M = "0.15"
DEFAULT_SUMMARY_OUTPUT_USD_PER_1M = "0.60"
DAILY_DIGEST_AUDIENCE_ADMINISTRATOR = "administrator"
DAILY_DIGEST_AUDIENCE_SUBSCRIBER = "subscriber"

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")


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
        segment_results: list[dict] | None = None,
        backend: str = "openai",
        device: str = "remote",
        compute_type: str | None = None,
        usd_per_minute: float | None = None,
    ) -> None:
        if usd_per_minute is None:
            usd_per_minute = env_float("TRANSCRIBE_USD_PER_MINUTE", DEFAULT_TRANSCRIBE_USD_PER_MINUTE)
        minutes = (audio_seconds or 0) / 60
        self.transcriptions.append(
            {
                "model": model,
                "backend": backend,
                "device": device,
                "compute_type": compute_type,
                "audio_seconds": round(audio_seconds, 3) if audio_seconds is not None else None,
                "audio_minutes": round(minutes, 3) if audio_seconds is not None else None,
                "usd_per_minute": usd_per_minute,
                "estimated_usd": round(minutes * usd_per_minute, 6) if audio_seconds is not None or usd_per_minute == 0 else None,
                "input_path": str(input_path),
                "input_bytes": input_path.stat().st_size if input_path.exists() else None,
                "submitted_files": [dict(item, backend=backend) for item in segment_results]
                if segment_results is not None
                else [
                    {
                        "path": str(path),
                        "backend": backend,
                        "bytes": path.stat().st_size if path.exists() else None,
                    }
                    for path in submitted_paths
                ],
            }
        )

    def add_chat(self, *, model: str, usage, purpose: str = "chat") -> None:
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
                "purpose": purpose,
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
        chat_totals_by_purpose: dict[str, float] = {}
        for item in self.chat_calls:
            purpose = item.get("purpose") or "chat"
            chat_totals_by_purpose[purpose] = chat_totals_by_purpose.get(purpose, 0.0) + (item["estimated_usd"] or 0)
        return {
            "transcription_estimated_usd": round(transcription_total, 6),
            "chat_estimated_usd": round(chat_total, 6),
            "total_estimated_usd": round(transcription_total + chat_total, 6),
            "chat_estimated_usd_by_purpose": {
                purpose: round(total, 6) for purpose, total in sorted(chat_totals_by_purpose.items())
            },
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


class EpisodeProcessingFailure(RuntimeError):
    def __init__(self, stage: str, message: str) -> None:
        super().__init__(message)
        self.stage = stage


@dataclass
class EpisodeSummaryResult:
    summary: str
    summary_source: str
    transcription_error: str | None = None
    transcript: str | None = None


@dataclass
class PendingEpisodeAnalysis:
    episode: Episode
    analysis_text: str
    analysis_created_at: datetime
    summary_source: str
    digest_date: str
    transcription_error: str | None = None
    metadata: dict | None = None


def episode_retry_snapshot(episode: Episode) -> dict:
    return {
        "source": episode.source_name,
        "title": episode.title,
        "guid": episode.guid,
        "link": episode.link,
        "pub_dt": episode.pub_dt.isoformat(),
        "description": episode.description,
        "audio_url": episode.audio_url,
        "duration_seconds": episode.duration_seconds,
    }


def episode_from_retry_record(record: dict) -> Episode:
    return Episode(
        source_name=str(record["source"]),
        title=str(record["title"]),
        guid=str(record["guid"]),
        link=str(record.get("link") or ""),
        pub_dt=datetime.fromisoformat(str(record["pub_dt"])),
        description=str(record.get("description") or ""),
        audio_url=record.get("audio_url"),
        duration_seconds=record.get("duration_seconds"),
    )


def retry_delay_seconds(attempts: int) -> int:
    base = env_int(
        "EPISODE_RETRY_BACKOFF_SECONDS",
        DEFAULT_EPISODE_RETRY_BACKOFF_SECONDS,
        minimum=1,
    )
    maximum = env_int(
        "EPISODE_RETRY_MAX_BACKOFF_SECONDS",
        DEFAULT_EPISODE_RETRY_MAX_BACKOFF_SECONDS,
        minimum=1,
    )
    return min(base * (2 ** min(max(attempts - 1, 0), 30)), maximum)


def record_episode_failure(
    failed_episodes: dict,
    *,
    episode: Episode,
    stage: str,
    error: str,
    failed_at: datetime,
    digest_date: str,
) -> dict:
    existing = failed_episodes.get(episode.key) or {}
    attempts = int(existing.get("attempts") or 0) + 1
    max_attempts = env_int(
        "EPISODE_RETRY_MAX_ATTEMPTS",
        DEFAULT_EPISODE_RETRY_MAX_ATTEMPTS,
        minimum=1,
    )
    record = {
        **episode_retry_snapshot(episode),
        "stage": stage,
        "attempts": attempts,
        "last_error": error,
        "last_failed_at": failed_at.isoformat(),
        "digest_date": str(existing.get("digest_date") or digest_date),
        "status": "manual_confirmation" if attempts >= max_attempts else "retry_scheduled",
        "next_retry_at": None,
    }
    if attempts < max_attempts:
        record["next_retry_at"] = (
            failed_at + timedelta(seconds=retry_delay_seconds(attempts))
        ).isoformat()
    failed_episodes[episode.key] = record
    return record


def retry_is_eligible(record: dict, now: datetime) -> bool:
    if record.get("status") != "retry_scheduled" or not record.get("next_retry_at"):
        return False
    next_retry_at = datetime.fromisoformat(str(record["next_retry_at"]))
    if next_retry_at.tzinfo is None:
        next_retry_at = next_retry_at.replace(tzinfo=now.tzinfo)
    return next_retry_at <= now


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


def env_float(name: str, default: str) -> float:
    value = os.getenv(name, default)
    try:
        return float(value)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be a number, got: {value}") from exc


def env_int(name: str, default: int, *, minimum: int = 0) -> int:
    value = os.getenv(name, str(default))
    try:
        parsed = int(value)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be an integer, got: {value}") from exc
    if parsed < minimum:
        raise RuntimeError(f"{name} must be at least {minimum}, got: {parsed}")
    return parsed


def create_openai_client():
    try:
        from openai import OpenAI
    except ModuleNotFoundError as exc:
        raise RuntimeError("openai is not installed. Run: python -m pip install -r requirements.txt") from exc

    if os.getenv("OPENAI_FORCE_TLS12", "false").lower() != "true":
        return OpenAI()

    import ssl

    import httpx

    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.maximum_version = ssl.TLSVersion.TLSv1_2
    timeout_seconds = env_float("OPENAI_TIMEOUT_SECONDS", "120")
    http_client = httpx.Client(verify=context, timeout=timeout_seconds)
    return OpenAI(http_client=http_client, max_retries=1)


def decode_properties_value(value: str) -> str:
    decoded: list[str] = []
    index = 0
    while index < len(value):
        char = value[index]
        if char != "\\" or index == len(value) - 1:
            decoded.append(char)
            index += 1
            continue

        escape = value[index + 1]
        if escape == "n":
            decoded.append("\n")
            index += 2
        elif escape == "r":
            decoded.append("\r")
            index += 2
        elif escape == "t":
            decoded.append("\t")
            index += 2
        elif escape == "\\":
            decoded.append("\\")
            index += 2
        elif escape == "u" and index + 5 < len(value):
            codepoint = value[index + 2 : index + 6]
            try:
                decoded.append(chr(int(codepoint, 16)))
                index += 6
            except ValueError:
                decoded.append(char)
                index += 1
        else:
            decoded.append(escape)
            index += 2
    return "".join(decoded)


def load_properties(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}

    properties: dict[str, str] = {}
    for line_number, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        separator_index = line.find("=")
        if separator_index < 1:
            raise RuntimeError(f"Invalid properties line {line_number} in {path}: expected key=value.")
        key = line[:separator_index].strip()
        value = line[separator_index + 1 :].strip()
        properties[key] = decode_properties_value(value)
    return properties


def load_simple_yaml(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}

    values: dict[str, str] = {}
    lines = path.read_text(encoding="utf-8").splitlines()
    index = 0
    while index < len(lines):
        raw_line = lines[index]
        line = raw_line.strip()
        index += 1
        if not line or line.startswith("#"):
            continue

        match = re.match(r"^([A-Za-z0-9_]+):(?:\s*(.*))?$", raw_line)
        if not match:
            raise RuntimeError(f"Invalid YAML line {index} in {path}: expected key: value.")

        key = match.group(1)
        value = (match.group(2) or "").strip()
        if value in {"|", "|-"}:
            block_lines: list[str] = []
            while index < len(lines):
                block_line = lines[index]
                if re.match(r"^[A-Za-z0-9_]+:", block_line):
                    break
                index += 1
                if block_line.startswith("  "):
                    block_lines.append(block_line[2:])
                elif not block_line.strip():
                    block_lines.append("")
                else:
                    raise RuntimeError(
                        f"Invalid YAML block line {index} in {path}: expected two-space indentation."
                    )
            values[key] = "\n".join(block_lines).rstrip("\n") if value == "|-" else "\n".join(block_lines) + "\n"
            continue

        if (value.startswith('"') and value.endswith('"')) or (value.startswith("'") and value.endswith("'")):
            value = value[1:-1]
        values[key] = value
    return values


def load_prompt_file(path: Path) -> dict[str, str]:
    suffixes = {suffix.lower() for suffix in path.suffixes}
    if suffixes & {".yaml", ".yml"}:
        return load_simple_yaml(path)
    return load_properties(path)


def load_prompt_templates() -> dict[str, str]:
    yaml_override = os.getenv("ANALYSIS_PROMPTS_YAML")
    legacy_properties_override = os.getenv("ANALYSIS_PROMPT_PROPERTIES")

    if yaml_override:
        prompt_path = Path(yaml_override)
    elif legacy_properties_override:
        prompt_path = Path(legacy_properties_override)
    elif PROMPT_YAML_PATH.exists():
        prompt_path = PROMPT_YAML_PATH
    elif PROMPT_YAML_EXAMPLE_PATH.exists():
        prompt_path = PROMPT_YAML_EXAMPLE_PATH
    else:
        raise RuntimeError(f"Prompt template file not found: {PROMPT_YAML_PATH}")

    prompts = load_prompt_file(prompt_path)
    required = ["episode_analysis_prompt"]
    missing = [key for key in required if not prompts.get(key)]
    if missing:
        raise RuntimeError(f"Missing prompt template(s) in {prompt_path}: {', '.join(missing)}")
    return prompts


def render_prompt_template(template_key: str, **values: object) -> str:
    templates = load_prompt_templates()
    try:
        return templates[template_key].format(**values).strip()
    except KeyError as exc:
        raise RuntimeError(f"Prompt template {template_key} references unknown placeholder: {exc}") from exc


def parse_bcc_recipients(value: object) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [address.strip() for address in value.split(",") if address.strip()]
    if isinstance(value, list) and all(isinstance(address, str) and address.strip() for address in value):
        return [address.strip() for address in value]
    raise ValueError("email.bcc must be a comma-separated string or an array of non-empty strings.")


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
        try:
            parse_bcc_recipients(email.get("bcc"))
        except ValueError as exc:
            errors.append(str(exc))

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


def selected_dates(target: date, lookback_days: int) -> set[date]:
    return {target - timedelta(days=offset) for offset in range(lookback_days + 1)}


def resolve_target_date(date_arg: str | None, tz: ZoneInfo, *, now: datetime | None = None) -> date:
    today = (now or datetime.now(tz)).date()
    if not date_arg:
        return today
    normalized = date_arg.strip().lower()
    if normalized == "today":
        return today
    if normalized == "yesterday":
        return today - timedelta(days=1)
    return date.fromisoformat(date_arg)


def system_ssl_context() -> ssl.SSLContext:
    context = ssl.create_default_context()
    if sys.platform == "win32" and hasattr(ssl, "enum_certificates"):
        for store_name in ("ROOT", "CA"):
            for certificate, encoding, _trust in ssl.enum_certificates(store_name):
                if encoding == "x509_asn":
                    context.load_verify_locations(cadata=ssl.DER_cert_to_PEM_cert(certificate))
    return context


def download_audio(url: str, target: Path) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(url, headers={"User-Agent": "podcast-digest/0.1"})
    with urllib.request.urlopen(request, timeout=120, context=system_ssl_context()) as response:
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


def split_audio_if_needed(audio_path: Path, max_mb: int | float, segment_dir: Path | None = None) -> list[Path]:
    max_bytes = max_mb * 1024 * 1024
    segment_seconds = env_int("TRANSCRIBE_SEGMENT_SECONDS", DEFAULT_SEGMENT_SECONDS, minimum=1)
    audio_seconds = get_audio_duration_seconds(audio_path)
    if (
        audio_path.stat().st_size <= max_bytes
        and audio_seconds is not None
        and audio_seconds <= segment_seconds
    ):
        return [audio_path]

    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError(
            f"{audio_path.name} must be split for transcription. Install ffmpeg, set FFMPEG_PATH, "
            "or set TRANSCRIBE_AUDIO=false."
        )

    segment_dir = segment_dir or (audio_path.parent / f"{audio_path.stem}_segments")
    segment_dir.mkdir(parents=True, exist_ok=True)
    pattern = str(segment_dir / "part_%03d.mp3")
    reencode = False
    last_error = ""
    for _ in range(10):
        for part in segment_dir.glob("part_*.mp3"):
            part.unlink(missing_ok=True)
        cmd = [ffmpeg, "-y", "-i", str(audio_path), "-vn"]
        if reencode:
            cmd.extend(
                [
                    "-ac",
                    "1",
                    "-ar",
                    os.getenv("AUDIO_SAMPLE_RATE", DEFAULT_AUDIO_SAMPLE_RATE),
                    "-b:a",
                    os.getenv("AUDIO_BITRATE", DEFAULT_AUDIO_BITRATE),
                ]
            )
        else:
            cmd.extend(["-c", "copy"])
        cmd.extend(["-f", "segment", "-segment_time", str(segment_seconds), pattern])
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        parts = sorted(segment_dir.glob("part_*.mp3"))
        if result.returncode != 0 or not parts:
            last_error = result.stderr.strip()
            if not reencode:
                reencode = True
                continue
            raise RuntimeError(f"ffmpeg failed to split audio: {last_error}")
        largest_part = max(part.stat().st_size for part in parts)
        if largest_part <= max_bytes:
            return parts

        next_seconds = max(1, int(segment_seconds * max_bytes / largest_part * 0.9))
        if next_seconds >= segment_seconds:
            next_seconds = max(1, segment_seconds // 2)
        if next_seconds == segment_seconds:
            break
        segment_seconds = next_seconds
        reencode = True

    for part in segment_dir.glob("part_*.mp3"):
        if part.stat().st_size > max_bytes:
            last_error = f"{part.name} is larger than {max_mb} MB"
            break
    raise RuntimeError(f"Unable to create transcription segments under the size limit: {last_error}")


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


def send_telegram_file_command(file_path: Path, caption: str = "") -> int:
    send_telegram_file(file_path, caption=caption)
    print(f"Telegram file sent: {file_path}")
    return 0


def analyze_audio_command(args: argparse.Namespace) -> int:
    audio_path = args.analyze_audio
    if not audio_path.exists():
        raise RuntimeError(f"Audio file not found: {audio_path}")

    client = create_openai_client()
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


def transcribe_file_command(audio_path: Path) -> int:
    if not audio_path.is_file():
        raise RuntimeError(f"Audio file not found: {audio_path}")
    client = create_openai_client()
    tracker = CostTracker()
    transcript = transcribe_audio_file(client, audio_path, int(os.getenv("AUDIO_MAX_MB", "24")), tracker)
    output = TRANSCRIPT_DIR / f"{audio_path.stem}.txt"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(transcript, encoding="utf-8")
    save_json(COST_DIR / f"{audio_path.stem}-transcription-cost.json", tracker.summary())
    print(f"Transcript written to {output}")
    return 0


def transcribe_audio_file(
    client,
    audio_path: Path,
    max_mb: int,
    cost_tracker: CostTracker | None = None,
    run_logger: RunLogger | None = None,
) -> str:
    transcriber = build_transcriber(client)
    description = transcriber.describe()
    model = description["model"]
    size_limit = float("inf") if description["backend"] == "local" else max_mb
    parts = split_audio_if_needed(audio_path, max_mb=size_limit)
    audio_seconds = get_audio_duration_seconds(audio_path)
    return transcribe_audio_parts(
        transcriber,
        parts,
        model=model,
        input_path=audio_path,
        audio_seconds=audio_seconds,
        cost_tracker=cost_tracker,
        run_logger=run_logger,
    )


def transcribe_audio_parts(
    transcriber,
    parts: list[Path],
    *,
    model: str,
    input_path: Path,
    audio_seconds: float | None,
    cost_tracker: CostTracker | None,
    run_logger: RunLogger | None = None,
) -> str:
    description = transcriber.describe()
    backend = description["backend"]
    if run_logger and not getattr(run_logger, "_transcription_backend_ready", False):
        run_logger.log("transcription", "transcription backend ready", **description)
        run_logger._transcription_backend_ready = True
    max_retries = env_int("TRANSCRIBE_MAX_RETRIES", DEFAULT_TRANSCRIBE_MAX_RETRIES, minimum=0)
    backoff_seconds = env_float(
        "TRANSCRIBE_RETRY_BACKOFF_SECONDS",
        str(DEFAULT_TRANSCRIBE_RETRY_BACKOFF_SECONDS),
    )
    if backoff_seconds < 0:
        raise RuntimeError("TRANSCRIBE_RETRY_BACKOFF_SECONDS must be zero or greater.")
    timeout_seconds = env_float(
        "OPENAI_TRANSCRIBE_TIMEOUT_SECONDS",
        str(DEFAULT_TRANSCRIBE_TIMEOUT_SECONDS),
    ) if backend == "openai" else DEFAULT_TRANSCRIBE_TIMEOUT_SECONDS
    if timeout_seconds <= 0:
        raise RuntimeError("OPENAI_TRANSCRIBE_TIMEOUT_SECONDS must be greater than zero.")

    transcripts: list[str] = []
    segment_results: list[dict] = []
    try:
        for index, part in enumerate(parts, start=1):
            segment_duration = get_audio_duration_seconds(part)
            segment_bytes = part.stat().st_size if part.exists() else None
            segment_started = time.monotonic()
            record = {
                "backend": backend,
                "path": str(part),
                "bytes": segment_bytes,
                "duration_seconds": round(segment_duration, 3) if segment_duration is not None else None,
                "status": "pending",
                "attempts": 0,
                "elapsed_seconds": None,
                "error": None,
                "retry_errors": [],
            }
            segment_results.append(record)
            for attempt in range(1, max_retries + 2):
                record["attempts"] = attempt
                print(f"  transcribing segment {index}/{len(parts)} attempt {attempt}: {part.name}")
                if run_logger:
                    run_logger.log(
                        "transcription",
                        "transcription segment started",
                        backend=backend,
                        segment=index,
                        segments=len(parts),
                        attempt=attempt,
                        duration_seconds=record["duration_seconds"],
                        bytes=segment_bytes,
                        path=part,
                    )
                try:
                    result = transcriber.transcribe_segment(part, timeout_seconds)
                    transcripts.append(str(result).strip())
                    record["status"] = "completed"
                    record["error"] = None
                    record["elapsed_seconds"] = round(time.monotonic() - segment_started, 3)
                    if run_logger:
                        run_logger.log(
                            "transcription",
                            "transcription segment completed",
                            backend=backend,
                            segment=index,
                            segments=len(parts),
                            attempts=attempt,
                            duration_seconds=record["duration_seconds"],
                            bytes=segment_bytes,
                            elapsed_seconds=record["elapsed_seconds"],
                            path=part,
                        )
                    break
                except Exception as exc:
                    error = sanitize_error(exc)
                    record["error"] = error
                    record["retry_errors"].append(error)
                    if attempt > max_retries:
                        record["status"] = "failed"
                        record["elapsed_seconds"] = round(time.monotonic() - segment_started, 3)
                        if run_logger:
                            run_logger.log(
                                "transcription",
                                "transcription segment failed",
                                backend=backend,
                                segment=index,
                                segments=len(parts),
                                attempts=attempt,
                                duration_seconds=record["duration_seconds"],
                                bytes=segment_bytes,
                                elapsed_seconds=record["elapsed_seconds"],
                                path=part,
                                error=error,
                            )
                        raise RuntimeError(error) from exc
                    delay = backoff_seconds * attempt
                    if run_logger:
                        run_logger.log(
                            "transcription",
                            "transcription segment retrying",
                            backend=backend,
                            segment=index,
                            segments=len(parts),
                            attempt=attempt,
                            next_attempt=attempt + 1,
                            delay_seconds=delay,
                            path=part,
                            error=error,
                        )
                    if delay:
                        time.sleep(delay)
    finally:
        if cost_tracker:
            cost_tracker.add_transcription(
                model=model,
                audio_seconds=audio_seconds,
                input_path=input_path,
                submitted_paths=parts,
                segment_results=segment_results,
                backend=backend,
                device=description["device"],
                compute_type=description["compute_type"],
                usd_per_minute=0.0 if backend == "local" else None,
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

    transcriber = build_transcriber(client)
    description = transcriber.describe()
    model = description["model"]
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

        parts = split_audio_if_needed(compressed_path, max_mb=float("inf") if description["backend"] == "local" else max_mb)
        audio_seconds = episode.duration_seconds or get_audio_duration_seconds(compressed_path)

        return transcribe_audio_parts(
            transcriber,
            parts,
            model=model,
            input_path=compressed_path,
            audio_seconds=float(audio_seconds) if audio_seconds is not None else None,
            cost_tracker=cost_tracker,
            run_logger=run_logger,
        )


def safe_filename(value: str) -> str:
    value = re.sub(r"[^A-Za-z0-9_.-]+", "_", value)
    value = re.sub(r"_+", "_", value).strip("_.-")
    value = re.sub(r"_[-.]+_", "_", value)
    return value[:80] or "episode"


def episode_slug(episode: Episode) -> str:
    return safe_filename(f"{episode.source_name}-{episode.title}").lower()


def load_source_english_names(path: Path | None = None) -> dict[str, str]:
    path = path or SOURCE_ENGLISH_NAMES_PATH
    if not path.exists():
        return {}
    payload = load_json(path, {})
    if not isinstance(payload, dict):
        raise RuntimeError(f"Source English names config must be a JSON object: {path}")
    return {str(source): str(english_name) for source, english_name in payload.items()}


def source_english_slug(source_name: str, source_names: dict[str, str] | None = None) -> str:
    if source_names is None:
        source_names = load_source_english_names()
    configured_name = source_names.get(source_name, source_name)
    return safe_filename(configured_name).lower()


def episode_analysis_filename_stem(episode: Episode, source_names: dict[str, str] | None = None) -> str:
    return f"{source_english_slug(episode.source_name, source_names)}-{episode.pub_dt.date().isoformat()}"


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

            store = create_analysis_store()
            if not args.force:
                existing_analysis = store.get_latest_successful_episode_analysis(episode.key)
                if existing_analysis is not None:
                    print(
                        f"Episode analysis already exists in {store.backend} "
                        f"with id {existing_analysis.id}; skipping."
                    )
                    run_logger.log(
                        "finish",
                        "single episode analysis already exists; skipped",
                        source=episode.source_name,
                        episode=episode.title,
                        analysis_id=existing_analysis.id,
                        backend=store.backend,
                    )
                    return 0

            client = create_openai_client()
            max_mb = int(os.getenv("AUDIO_MAX_MB", "24"))
            bitrate = os.getenv("AUDIO_BITRATE", DEFAULT_AUDIO_BITRATE)
            slug = episode_slug(episode)
            source_names = load_source_english_names()
            analysis_stem = episode_analysis_filename_stem(episode, source_names)

            AUDIO_DIR.mkdir(parents=True, exist_ok=True)
            COMPRESSED_AUDIO_DIR.mkdir(parents=True, exist_ok=True)
            TRANSCRIPT_DIR.mkdir(parents=True, exist_ok=True)
            OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
            COST_DIR.mkdir(parents=True, exist_ok=True)

            audio_path = AUDIO_DIR / f"{slug}.mp3"
            compressed_path = COMPRESSED_AUDIO_DIR / f"{slug}-mono-{bitrate}.mp3"
            transcript_path = TRANSCRIPT_DIR / f"{slug}-transcript.txt"
            analysis_path = OUTPUT_DIR / f"{analysis_stem}-analysis.txt"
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
            transcript = transcribe_audio_file(
                client,
                compressed_path,
                max_mb=max_mb,
                cost_tracker=cost_tracker,
                run_logger=run_logger,
            )
            transcript_path.write_text(transcript, encoding="utf-8")

            run_logger.log("summary", "summarizing episode", source=episode.source_name, episode=episode.title)
            analysis = summarize_episode(client, episode, transcript, cost_tracker=cost_tracker)
            analysis_path.write_text(analysis, encoding="utf-8")
            analysis_created_at = datetime.now(tz)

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
            analysis_id = store.save_episode_analysis(
                EpisodeAnalysisRecord(
                    episode=episode,
                    analysis_text=analysis,
                    analysis_created_at=analysis_created_at,
                    summary_source="transcript",
                    digest_date=episode.pub_dt.date().isoformat(),
                    model=os.getenv("OPENAI_SUMMARY_MODEL", "gpt-4o-mini"),
                    digest_path=analysis_path,
                    cost_path=cost_path,
                    transcript_path=transcript_path,
                    metadata={
                        "kol_radar_signals": build_episode_radar_metadata(analysis),
                        "single_episode_artifacts": artifacts,
                    },
                )
            )
            run_logger.log(
                "analysis_store",
                "single episode analysis persisted",
                source=episode.source_name,
                episode=episode.title,
                analysis_id=analysis_id,
            )

            summary = cost_tracker.summary()
            print(f"Transcript written to {transcript_path}")
            print(f"Analysis written to {analysis_path}")
            print(f"Cost report written to {cost_path}")
            print(f"Episode analysis saved to {store.backend} with id {analysis_id}")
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
    purpose: str = "chat",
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
            cost_tracker.add_chat(model=model, usage=getattr(response, "usage", None), purpose=purpose)
        return response.choices[0].message.content or ""
    except Exception as exc:
        if backend == "auto" and "Connection error" in str(exc):
            return call_openai_chat_with_powershell(model, messages, temperature)
        raise


def summarize_episode(client, episode: Episode, transcript: str, cost_tracker: CostTracker | None = None) -> str:
    model = os.getenv("OPENAI_SUMMARY_MODEL", "gpt-4o-mini")
    source_text = transcript.strip()
    if not source_text:
        raise RuntimeError("Transcript is required for Episode Analysis.")

    prompt = render_prompt_template(
        "episode_analysis_prompt",
        episode=episode,
        episode_pub_dt_iso=episode.pub_dt.isoformat(),
        source_text=source_text[:90000],
    )

    return call_openai_chat(
        client,
        model=model,
        messages=[
            {"role": "system", "content": "你是嚴謹、克制、重視可查證性的繁體中文財經分析助理。"},
            {"role": "user", "content": prompt},
        ],
        temperature=0.2,
        cost_tracker=cost_tracker,
        purpose="episode_analysis",
    )


def summarize_episode_for_digest(
    client,
    episode: Episode,
    *,
    transcribe_audio: bool,
    max_mb: int,
    cost_tracker: CostTracker,
    run_logger: RunLogger,
) -> EpisodeSummaryResult:
    transcript = ""
    transcription_error = None
    if transcribe_audio and episode.audio_url:
        run_logger.log("transcription", "transcribing episode", source=episode.source_name, episode=episode.title)
        try:
            transcript = transcribe_episode(
                client,
                episode,
                max_mb=max_mb,
                cost_tracker=cost_tracker,
                run_logger=run_logger,
            )
        except Exception as exc:
            transcription_error = sanitize_error(exc)
            run_logger.log(
                "transcription",
                "transcription failed; transcript required for episode analysis",
                source=episode.source_name,
                episode=episode.title,
                error=transcription_error,
            )

    if not transcript.strip():
        if transcription_error:
            raise EpisodeProcessingFailure(
                "transcription",
                f"Transcription failed ({transcription_error}); transcript is required for Episode Analysis."
            )
        raise EpisodeProcessingFailure("transcription", "Transcript is required for Episode Analysis.")

    run_logger.log(
        "summary",
        "summarizing episode",
        source=episode.source_name,
        episode=episode.title,
        summary_source="transcript",
    )
    try:
        summary = summarize_episode(client, episode, transcript, cost_tracker=cost_tracker)
    except Exception as exc:
        raise EpisodeProcessingFailure("summary", sanitize_error(exc)) from exc
    return EpisodeSummaryResult(
        summary=summary,
        summary_source="transcript",
        transcription_error=None,
        transcript=transcript,
    )


def build_daily_digest_input(
    *,
    target: date,
    episode_summaries: list[tuple[Episode, str]],
    checked_sources: list[str] | None = None,
    no_new_sources: list[str] | None = None,
    processing_errors: list[ProcessingError] | None = None,
) -> str:
    checked_sources = checked_sources or []
    no_new_sources = no_new_sources or []
    processing_errors = processing_errors or []
    sections = [f"Daily Digest target date: {target.isoformat()}"]
    if checked_sources:
        sections.extend(["", "Checked Podcast Sources:", *[f"- {source}" for source in checked_sources]])
    if no_new_sources:
        sections.extend(["", "Podcast Sources with no new episodes:", *[f"- {source}" for source in no_new_sources]])
    if processing_errors:
        sections.extend(["", "Processing errors:", *[f"- {error.format()}" for error in processing_errors]])
    if episode_summaries:
        sections.extend(["", "Episode Analyses:"])
        for index, (episode, summary) in enumerate(episode_summaries, start=1):
            sections.extend(
                [
                    "",
                    f"## Episode Analysis {index}",
                    f"Podcast Source: {episode.source_name}",
                    f"Episode: {episode.title}",
                    f"Published At: {episode.pub_dt.isoformat()}",
                    f"Episode Link: {episode.link or 'unavailable'}",
                    "",
                    summary.strip(),
                ]
            )
    else:
        sections.extend(["", "Episode Analyses:", "- none"])
    return "\n".join(sections).rstrip()


def build_daily_digest(
    client,
    target: date,
    episode_summaries: list[tuple[Episode, str]],
    cost_tracker: CostTracker | None = None,
    checked_sources: list[str] | None = None,
    no_new_sources: list[str] | None = None,
    processing_errors: list[ProcessingError] | None = None,
    run_logger: RunLogger | None = None,
) -> str:
    if not episode_summaries:
        return build_local_daily_digest(
            target,
            episode_summaries,
            cost_tracker=cost_tracker,
            checked_sources=checked_sources,
            no_new_sources=no_new_sources,
            processing_errors=processing_errors,
        )

    try:
        prompt = render_prompt_template(
            "daily_digest_prompt",
            target_iso=target.isoformat(),
            joined=build_daily_digest_input(
                target=target,
                episode_summaries=episode_summaries,
                checked_sources=checked_sources,
                no_new_sources=no_new_sources,
                processing_errors=processing_errors,
            ),
        )
        model = os.getenv("OPENAI_DAILY_DIGEST_MODEL", os.getenv("OPENAI_SUMMARY_MODEL", "gpt-4o-mini"))
        return call_openai_chat(
            client,
            model=model,
            messages=[
                {
                    "role": "system",
                    "content": "You synthesize Daily Digest artifacts from Episode Analysis inputs. Use only the provided content.",
                },
                {"role": "user", "content": prompt},
            ],
            temperature=0.2,
            cost_tracker=cost_tracker,
            purpose="daily_digest",
        ).strip()
    except Exception as exc:
        reason = sanitize_error(exc)
        if run_logger:
            run_logger.log("digest", "daily digest model synthesis failed; using local fallback", error=reason)
        fallback = build_local_daily_digest(
            target,
            episode_summaries,
            cost_tracker=cost_tracker,
            checked_sources=checked_sources,
            no_new_sources=no_new_sources,
            processing_errors=processing_errors,
        )
        return (
            f"# Daily Digest fallback used - {target.isoformat()}\n\n"
            "Model-generated Daily Digest synthesis failed, so this artifact was assembled locally from "
            f"Episode Analyses.\n\nFailure reason: {reason}\n\n"
            f"{fallback}"
        ).strip()


def build_local_daily_digest(
    target: date,
    episode_summaries: list[tuple[Episode, str]],
    cost_tracker: CostTracker | None = None,
    checked_sources: list[str] | None = None,
    no_new_sources: list[str] | None = None,
    processing_errors: list[ProcessingError] | None = None,
) -> str:
    processing_errors = processing_errors or []
    checked_sources = checked_sources or []
    no_new_sources = no_new_sources or []
    sections = [
        f"# Podcast 財經摘要 - {target.isoformat()}",
        "",
        build_kol_radar_section(
            episode_summaries,
            cost_tracker=cost_tracker,
            failure_count=len(processing_errors),
        ),
    ]

    warnings = build_daily_warnings(episode_summaries, cost_tracker)
    if warnings:
        sections.extend(["", "## 警示", "\n".join(warnings)])

    sections.extend(["", "## 成功摘要"])
    if not episode_summaries:
        sections.append("今天沒有成功產生新的 Episode Analysis。")
    else:
        for episode, summary in episode_summaries:
            link = episode.link or "原始連結未提供"
            sections.append(
                f"### {episode.source_name} - {episode.title}\n\n"
                f"發布：{episode.pub_dt.strftime('%Y-%m-%d %H:%M')}\n"
                f"原始連結：{link}\n\n"
                f"{summary.strip()}"
            )

    if no_new_sources:
        sections.extend(["", "## 無新集數", "\n".join(f"- {source}" for source in sorted(set(no_new_sources)))])

    if processing_errors:
        sections.extend(["", "## 失敗需人工確認", "\n".join(f"- {error.format()}" for error in processing_errors)])

    if episode_summaries:
        links = []
        for episode, _summary in episode_summaries:
            link = episode.link or "原始連結未提供"
            links.append(f"- {episode.source_name} - {episode.title}: {link}")
        sections.extend(["", "## 原始集數連結", "\n".join(links)])

    if checked_sources:
        sections.extend(["", "## 已檢查 Podcast Sources", "\n".join(f"- {source}" for source in checked_sources)])

    return "\n\n".join(sections).rstrip()


def build_kol_radar_section(
    episode_summaries: list[tuple[Episode, str]],
    *,
    cost_tracker: CostTracker | None = None,
    failure_count: int = 0,
) -> str:
    signals_by_episode = [
        (episode, build_episode_radar_metadata(summary))
        for episode, summary in episode_summaries
    ]
    topic_stats = aggregate_topic_stats(signals_by_episode)
    macro_keywords = aggregate_macro_keywords(signals_by_episode)
    consensus = [
        format_topic_stat(name, stat)
        for name, stat in sorted_topic_stats(topic_stats)
        if stat["episode_count"] >= 2
    ]
    top_topics = [format_topic_stat(name, stat) for name, stat in sorted_topic_stats(topic_stats)[:5]]
    disagreement = [
        format_topic_stat(name, stat)
        for name, stat in sorted_topic_stats(topic_stats)
        if len(nonzero_stances(stat)) >= 2
    ]
    single_episode = [
        format_topic_stat(name, stat)
        for name, stat in sorted_topic_stats(topic_stats)
        if stat["episode_count"] == 1
    ][:5]
    total_cost = cost_tracker.summary().get("total_estimated_usd", 0.0) if cost_tracker else 0.0

    return "\n".join(
        [
            "## KOL 共識雷達",
            f"- 今日共識題材：{join_or_none(consensus)}",
            f"- 升溫/高頻題材：{join_or_none(top_topics)}",
            f"- 主要分歧：{join_or_none(disagreement)}",
            f"- 單集但值得追蹤：{join_or_none(single_episode)}",
            f"- 宏觀關鍵字：{join_or_none(macro_keywords[:8])}",
            f"- 狀態：成功分析 {len(episode_summaries)} 集，失敗需確認 {failure_count} 項，預估成本 ${total_cost:.6f}",
        ]
    )


def aggregate_topic_stats(signals_by_episode: list[tuple[Episode, dict]]) -> dict[str, dict]:
    stats: dict[str, dict] = {}
    for episode, signals in signals_by_episode:
        for topic in signals.get("topics", []):
            name = str(topic.get("name") or "").strip()
            if not name:
                continue
            stat = stats.setdefault(
                name,
                {
                    "episode_keys": set(),
                    "sources": set(),
                    "stances": {STANCE_BULLISH: 0, STANCE_BEARISH: 0, STANCE_NEUTRAL: 0},
                },
            )
            stat["episode_keys"].add(episode.key)
            stat["sources"].add(episode.source_name)
            stance = topic.get("stance") if topic.get("stance") in stat["stances"] else STANCE_NEUTRAL
            stat["stances"][stance] += 1

    for stat in stats.values():
        stat["episode_count"] = len(stat["episode_keys"])
        stat["source_count"] = len(stat["sources"])
    return stats


def aggregate_macro_keywords(signals_by_episode: list[tuple[Episode, dict]]) -> list[str]:
    counts: dict[str, int] = {}
    for _episode, signals in signals_by_episode:
        for keyword in signals.get("macro_keywords", []):
            counts[keyword] = counts.get(keyword, 0) + 1
    return [item for item, _count in sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))]


def sorted_topic_stats(topic_stats: dict[str, dict]) -> list[tuple[str, dict]]:
    return sorted(
        topic_stats.items(),
        key=lambda item: (-item[1]["source_count"], -item[1]["episode_count"], item[0]),
    )


def format_topic_stat(name: str, stat: dict) -> str:
    stances = stat["stances"]
    stance_parts = []
    if stances[STANCE_BULLISH]:
        stance_parts.append(f"偏多 {stances[STANCE_BULLISH]}")
    if stances[STANCE_BEARISH]:
        stance_parts.append(f"偏空 {stances[STANCE_BEARISH]}")
    if stances[STANCE_NEUTRAL]:
        stance_parts.append(f"中性 {stances[STANCE_NEUTRAL]}")
    stance_text = " / ".join(stance_parts) if stance_parts else "中性 0"
    return f"{name}（{stat['episode_count']} 集 / {stat['source_count']} source；{stance_text}）"


def nonzero_stances(stat: dict) -> list[str]:
    return [stance for stance, count in stat["stances"].items() if count > 0]


def join_or_none(items: list[str]) -> str:
    return "、".join(items) if items else "無"


def build_daily_warnings(episode_summaries: list[tuple[Episode, str]], cost_tracker: CostTracker | None) -> list[str]:
    warnings: list[str] = []
    episode_threshold = os.getenv("EPISODE_WARNING_COUNT")
    if episode_threshold and len(episode_summaries) > int(episode_threshold):
        warnings.append(f"- 今日處理集數 {len(episode_summaries)} 超過警示門檻 {episode_threshold}。")
    cost_threshold = os.getenv("COST_WARNING_USD")
    total_cost = cost_tracker.summary().get("total_estimated_usd", 0.0) if cost_tracker else 0.0
    if cost_threshold and total_cost > float(cost_threshold):
        warnings.append(f"- 今日預估成本 ${total_cost:.6f} 超過警示門檻 ${float(cost_threshold):.6f}。")
    return warnings


def send_email(
    config: dict,
    subject: str,
    body: str,
    *,
    recipient_override: str | None = None,
) -> None:
    host = os.getenv("SMTP_HOST", "smtp.gmail.com")
    port = int(os.getenv("SMTP_PORT", "465"))
    user = os.getenv("SMTP_USER")
    password = os.getenv("SMTP_PASSWORD")
    sender = os.getenv("MAIL_FROM") or user
    recipient = recipient_override or config["email"]["recipient"]
    bcc_recipients = (
        [] if recipient_override else parse_bcc_recipients(config["email"].get("bcc"))
    )

    missing = [name for name, value in {
        "SMTP_USER": user,
        "SMTP_PASSWORD": password,
        "MAIL_FROM/SMTP_USER": sender,
    }.items() if not value]
    if missing:
        raise RuntimeError(f"Missing email settings: {', '.join(missing)}")

    with smtplib.SMTP_SSL(host, port) as smtp:
        smtp.login(user, password)
        message = build_email_message(sender, recipient, subject, body, bcc_recipients=bcc_recipients)
        if recipient_override:
            smtp.send_message(message, from_addr=sender, to_addrs=[recipient])
        else:
            smtp.send_message(message)


@dataclass(frozen=True)
class DailyDigestEmailRoute:
    audience: str
    reason: str


def select_daily_digest_email_route(
    *,
    matching_episode_count: int,
    successful_analysis_count: int,
    processing_errors: list[ProcessingError],
) -> DailyDigestEmailRoute:
    if matching_episode_count == 0 and successful_analysis_count == 0:
        return DailyDigestEmailRoute(
            DAILY_DIGEST_AUDIENCE_ADMINISTRATOR,
            "no_episodes",
        )
    if any(error.stage == "transcription" for error in processing_errors):
        return DailyDigestEmailRoute(
            DAILY_DIGEST_AUDIENCE_ADMINISTRATOR,
            "transcription_failure",
        )
    if successful_analysis_count == 0:
        return DailyDigestEmailRoute(
            DAILY_DIGEST_AUDIENCE_ADMINISTRATOR,
            "no_successful_analysis",
        )
    return DailyDigestEmailRoute(DAILY_DIGEST_AUDIENCE_SUBSCRIBER, "normal")


def administrator_email() -> str:
    value = (os.getenv("ADMINISTRATOR_EMAIL") or "").strip()
    display_name, parsed = parseaddr(value)
    if (
        not value
        or display_name
        or parsed != value
        or value.count("@") != 1
        or any(character in value for character in "\r\n,;")
    ):
        raise RuntimeError(
            "ADMINISTRATOR_EMAIL must contain one valid email address when administrator routing is required."
        )
    local_part, domain = value.rsplit("@", 1)
    if not local_part or "." not in domain or domain.startswith(".") or domain.endswith("."):
        raise RuntimeError(
            "ADMINISTRATOR_EMAIL must contain one valid email address when administrator routing is required."
        )
    return value


def encode_email_header(value: str) -> str:
    return Header(value, "utf-8").encode()


def build_email_message(
    sender: str,
    recipient: str,
    subject: str,
    body: str,
    *,
    bcc_recipients: list[str] | None = None,
) -> EmailMessage:
    message = EmailMessage(policy=SMTP)
    message["From"] = sender
    message["To"] = recipient
    if bcc_recipients:
        message["Bcc"] = ", ".join(bcc_recipients)
    message["Subject"] = encode_email_header(subject)
    message.set_content(body, charset="utf-8")
    message.add_alternative(build_email_html(subject, body), subtype="html", charset="utf-8")
    return message


def build_daily_digest_subject(config: dict, target: date) -> str:
    return f"財經Podcast追蹤器 {target.isoformat()}"


def normalize_ascii_text(value: str) -> str:
    return re.sub(r"[^\x00-\x7F]+", "", value).strip()


def build_email_html(subject: str, body: str) -> str:
    lines = body.splitlines()
    parts = [
        "<!doctype html>",
        "<html lang=\"zh-Hant\">",
        "<head>",
        "<meta charset=\"utf-8\" />",
        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\" />",
        "<title>{}</title>".format(escape(subject)),
        "<style>",
        "body { margin: 0; padding: 0; background: #f6f7fb; color: #172033; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; }",
        ".wrap { max-width: 1024px; margin: 0 auto; padding: 24px 16px 40px; }",
        ".card { background: #fff; border: 1px solid #e7ebf3; border-radius: 12px; overflow: hidden; box-shadow: 0 6px 24px rgba(18, 28, 45, 0.06); }",
        ".hero { background: linear-gradient(135deg, #0f172a, #334155); color: #fff; padding: 24px 28px; }",
        ".hero h1 { margin: 0 0 8px; font-size: 24px; line-height: 1.2; }",
        ".hero p { margin: 0; color: rgba(255, 255, 255, 0.82); font-size: 14px; }",
        ".content { padding: 24px 28px 28px; }",
        "h2, h3, h4 { margin: 24px 0 12px; line-height: 1.3; }",
        "h2 { font-size: 20px; border-bottom: 1px solid #e7ebf3; padding-bottom: 8px; }",
        "h3 { font-size: 16px; color: #334155; }",
        "h4 { font-size: 14px; color: #475569; }",
        "p { margin: 0 0 12px; line-height: 1.7; }",
        "ul { margin: 0 0 16px 20px; padding: 0; }",
        "li { margin: 6px 0; line-height: 1.6; }",
        ".muted { color: #64748b; }",
        ".section-gap { height: 8px; }",
        ".company-topic-card { margin: 14px 0 18px; padding: 16px 18px; border: 1px solid #dbe5f4; border-radius: 10px; background: #f8fafc; }",
        ".topic-heading { margin: 0 0 12px; line-height: 1.5; }",
        ".field-label { display: inline-block; margin-right: 8px; padding: 2px 8px; border-radius: 999px; background: #dbeafe; color: #1d4ed8; font-size: 12px; font-weight: 700; letter-spacing: 0.02em; }",
        ".topic-name { color: #0f172a; font-size: 17px; font-weight: 800; }",
        ".related-company-label { margin: 10px 0 8px; color: #475569; font-size: 13px; font-weight: 700; }",
        ".company-row { margin: 8px 0; padding: 10px 12px; border-left: 4px solid #2563eb; border-radius: 6px; background: #ffffff; }",
        ".company-name { display: inline-block; margin: 0 8px 4px 0; color: #0f172a; font-weight: 800; }",
        ".company-analysis { color: #334155; line-height: 1.65; }",
        ".stance-badge { display: inline-block; margin-left: 8px; padding: 2px 8px; border-radius: 999px; font-size: 12px; font-weight: 800; white-space: nowrap; }",
        ".stance-neutral { background: #f1f5f9; color: #64748b; }",
        ".stance-bullish { background: #fee2e2; color: #dc2626; }",
        ".stance-bearish { background: #dcfce7; color: #16a34a; }",
        "</style>",
        "</head>",
        "<body>",
        "<div class=\"wrap\">",
        "<div class=\"card\">",
        "<div class=\"hero\">",
        f"<h1>{escape(subject)}</h1>",
        "</div>",
        "<div class=\"content\">",
    ]
    parts.extend(render_markdown_like_body(lines))
    parts.extend(["</div>", "</div>", "</div>", "</body>", "</html>"])
    return "\n".join(parts)


def render_markdown_like_body(lines: list[str]) -> list[str]:
    rendered: list[str] = []
    in_list = False
    in_company_section = False
    in_company_topic = False

    def close_list() -> None:
        nonlocal in_list
        if in_list:
            rendered.append("</ul>")
            in_list = False

    def close_company_topic() -> None:
        nonlocal in_company_topic
        if in_company_topic:
            rendered.append("</div>")
            in_company_topic = False

    def split_company_line(value: str) -> tuple[str, str] | None:
        if ":" in value:
            name, analysis = value.split(":", 1)
        elif "：" in value:
            name, analysis = value.split("：", 1)
        else:
            return None
        name = name.strip()
        analysis = analysis.strip()
        if not name or not analysis:
            return None
        return name, analysis

    def extract_stance(value: str) -> tuple[str, str | None, str | None, str | None]:
        stance_styles = [
            ("中性偏多", "中性偏多", "▲", "stance-bullish"),
            ("偏多", "中性偏多", "▲", "stance-bullish"),
            ("看多", "看多", "▲▲▲", "stance-bullish"),
            ("中性偏空", "中性偏空", "▼", "stance-bearish"),
            ("偏空", "中性偏空", "▼", "stance-bearish"),
            ("看空", "看空", "▼▼▼", "stance-bearish"),
            ("中性", "中性", "●", "stance-neutral"),
        ]
        trimmed = value.rstrip()
        punctuation = "。．.；;，,"
        for raw_label, display_label, symbol, css_class in stance_styles:
            candidate = trimmed.rstrip(punctuation)
            if candidate.endswith(raw_label):
                analysis = candidate[: -len(raw_label)].rstrip(punctuation).rstrip()
                return analysis, display_label, symbol, css_class
            match = re.search(rf"(?P<analysis>.*?)\s*{re.escape(raw_label)}(?P<citation>（[^）]+）)$", candidate)
            if match:
                analysis = match.group("analysis").rstrip(punctuation).rstrip()
                citation = match.group("citation")
                return f"{analysis}{citation}", display_label, symbol, css_class
        return value, None, None, None

    for raw_line in lines:
        line = raw_line.rstrip()
        stripped = line.strip()
        if not stripped:
            close_list()
            close_company_topic()
            rendered.append("<div class=\"section-gap\"></div>")
            continue
        if stripped.startswith("# "):
            close_list()
            close_company_topic()
            in_company_section = False
            rendered.append(f"<h2>{escape(stripped[2:].strip())}</h2>")
            continue
        if stripped.startswith("## "):
            close_list()
            close_company_topic()
            heading = stripped[3:].strip()
            in_company_section = heading == "三、公司"
            rendered.append(f"<h2>{escape(heading)}</h2>")
            continue
        if stripped.startswith("### "):
            close_list()
            close_company_topic()
            rendered.append(f"<h3>{escape(stripped[4:].strip())}</h3>")
            continue
        if stripped.startswith("#### "):
            close_list()
            close_company_topic()
            rendered.append(f"<h4>{escape(stripped[5:].strip())}</h4>")
            continue
        if in_company_section and stripped.startswith("題材:"):
            close_list()
            close_company_topic()
            topic_name = stripped.split(":", 1)[1].strip()
            rendered.append("<div class=\"company-topic-card\">")
            rendered.append(
                "<p class=\"topic-heading\">"
                "<span class=\"field-label\">題材</span>"
                f"<span class=\"topic-name\">{escape(topic_name)}</span>"
                "</p>"
            )
            in_company_topic = True
            continue
        if in_company_section and stripped in {"相關公司:", "相關公司："}:
            close_list()
            if not in_company_topic:
                rendered.append("<div class=\"company-topic-card\">")
                in_company_topic = True
            rendered.append("<p class=\"related-company-label\">相關公司</p>")
            continue
        if in_company_section and in_company_topic:
            company_line = split_company_line(stripped)
            if company_line:
                close_list()
                company_name, analysis = company_line
                analysis, stance_label, stance_symbol, stance_class = extract_stance(analysis)
                stance_html = (
                    f"<span class=\"stance-badge {stance_class}\">{escape(stance_symbol)} {escape(stance_label)}</span>"
                    if stance_label and stance_symbol and stance_class
                    else ""
                )
                rendered.append(
                    "<div class=\"company-row\">"
                    f"<span class=\"company-name\">{escape(company_name)}</span>"
                    f"<span class=\"company-analysis\">{escape(analysis)}</span>"
                    f"{stance_html}"
                    "</div>"
                )
                continue
        if stripped.startswith(("- ", "* ")):
            if not in_list:
                rendered.append("<ul>")
                in_list = True
            rendered.append(f"<li>{escape(stripped[2:].strip())}</li>")
            continue
        close_list()
        rendered.append(f"<p>{escape(stripped)}</p>")

    close_list()
    close_company_topic()
    return rendered


def _multipart_form_data(fields: dict[str, str], files: dict[str, Path]) -> tuple[bytes, str]:
    boundary = f"podcast-digest-{datetime.now().strftime('%Y%m%d%H%M%S%f')}"
    body = bytearray()

    for name, value in fields.items():
        body.extend(f"--{boundary}\r\n".encode("utf-8"))
        body.extend(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode("utf-8"))
        body.extend(str(value).encode("utf-8"))
        body.extend(b"\r\n")

    for name, path in files.items():
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        body.extend(f"--{boundary}\r\n".encode("utf-8"))
        body.extend(
            (
                f'Content-Disposition: form-data; name="{name}"; filename="{path.name}"\r\n'
                f"Content-Type: {content_type}\r\n\r\n"
            ).encode("utf-8")
        )
        body.extend(path.read_bytes())
        body.extend(b"\r\n")

    body.extend(f"--{boundary}--\r\n".encode("utf-8"))
    return bytes(body), boundary


def send_telegram_file(file_path: Path, caption: str = "") -> None:
    if not file_path.exists():
        raise RuntimeError(f"Telegram attachment not found: {file_path}")
    if not file_path.is_file():
        raise RuntimeError(f"Telegram attachment must be a file: {file_path}")

    bot_token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    missing = [name for name, value in {
        "TELEGRAM_BOT_TOKEN": bot_token,
        "TELEGRAM_CHAT_ID": chat_id,
    }.items() if not value]
    if missing:
        raise RuntimeError(f"Missing Telegram settings: {', '.join(missing)}")

    fields = {"chat_id": chat_id}
    if caption:
        fields["caption"] = caption
    body, boundary = _multipart_form_data(fields, {"document": file_path})
    request = urllib.request.Request(
        f"https://api.telegram.org/bot{bot_token}/sendDocument",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if not payload.get("ok"):
        description = payload.get("description", "Telegram sendDocument failed.")
        raise RuntimeError(description)


def create_run_logger(target: date, run_kind: str = "run") -> RunLogger:
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    safe_kind = re.sub(r"[^A-Za-z0-9_.-]+", "-", run_kind).strip("-") or "run"
    return RunLogger(LOG_DIR / f"{target.isoformat()}-{safe_kind}-{timestamp}.log")


def create_analysis_store() -> EpisodeAnalysisStore:
    return EpisodeAnalysisStore.from_environment(ANALYSIS_DB_PATH)


def check_database_command() -> int:
    store = create_analysis_store()
    missing_tables = store.check_schema()
    if missing_tables:
        raise RuntimeError(
            "Database connection succeeded, but analysis schema is missing tables: "
            + ", ".join(sorted(missing_tables))
        )
    print(f"Database connection and analysis schema check passed ({store.backend}).")
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Create a daily finance podcast digest.")
    parser.add_argument("--config", type=Path, default=CONFIG_PATH)
    parser.add_argument("--date", help="Target local date, YYYY-MM-DD, today, or yesterday. Defaults to today.")
    parser.add_argument("--lookback-days", type=int, default=0)
    parser.add_argument("--source-name", help="Only process the podcast source with this exact name.")
    parser.add_argument("--latest-only", action="store_true", help="Process the latest episode for --source-name.")
    parser.add_argument("--dry-run", action="store_true", help="Check RSS availability and matching episodes only.")
    parser.add_argument("--send-email", action="store_true", help="Send the generated digest by email.")
    parser.add_argument(
        "--resend-digest",
        metavar="YYYY-MM-DD",
        help="Send one stored Daily Digest to the normal subscriber recipients without regenerating it.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Reprocess episodes even if a successful Analysis exists in the selected store.",
    )
    parser.add_argument("--check-ffmpeg", action="store_true", help="Print ffmpeg path/version and exit.")
    parser.add_argument(
        "--check-database",
        action="store_true",
        help="Read-only check of the selected analysis database and expected schema.",
    )
    parser.add_argument("--check-transcriber", action="store_true", help="Inspect transcription backend and preload local model.")
    parser.add_argument("--transcribe-file", type=Path, help="Transcribe a local audio file without generating analysis.")
    parser.add_argument("--split-audio", type=Path, help="Split a local audio file into transcription-sized chunks.")
    parser.add_argument("--compress-audio", type=Path, help="Compress a local audio file for transcription.")
    parser.add_argument("--analyze-audio", type=Path, help="Transcribe and analyze a local audio file.")
    parser.add_argument("--send-telegram-file", type=Path, help="Send a single local file as a Telegram attachment.")
    parser.add_argument("--telegram-caption", default="", help="Caption used with --send-telegram-file.")
    parser.add_argument("--backfill-analyses", action="store_true", help="Import existing analysis artifacts into SQLite.")
    parser.add_argument(
        "--repair-digest-date",
        help="Repair fallback Episode Analyses and rebuild one historical Daily Digest (YYYY-MM-DD).",
    )
    parser.add_argument(
        "--generate-synthesis",
        choices=["scheduled"],
        help="Generate a synthesis report from stored episode analyses.",
    )
    parser.add_argument("--synthesis-generated-at", help="Synthesis generated_at timestamp, ISO format.")
    parser.add_argument("--synthesis-period-start", help="Explicit synthesis period start timestamp, ISO format.")
    parser.add_argument("--synthesis-period-end", help="Explicit synthesis period end timestamp, ISO format.")
    parser.add_argument("--synthesis-report-type", help="Report type used with an explicit synthesis period.")
    parser.add_argument("--audio-title", default="", help="Title used with --analyze-audio.")
    parser.add_argument("--audio-source", default="Local audio", help="Source name used with --analyze-audio.")
    parser.add_argument("--audio-link", default="", help="Source link used with --analyze-audio.")
    return parser.parse_args()


def parse_local_datetime(value: str, tz: ZoneInfo) -> datetime:
    parsed = datetime.fromisoformat(value)
    return parsed.astimezone(tz) if parsed.tzinfo else parsed.replace(tzinfo=tz)


def synthesis_period_from_args(args: argparse.Namespace, tz: ZoneInfo) -> SynthesisReportPeriod:
    generated_at = (
        parse_local_datetime(args.synthesis_generated_at, tz)
        if args.synthesis_generated_at
        else datetime.now(tz)
    )
    if args.synthesis_period_start or args.synthesis_period_end:
        if not args.synthesis_period_start or not args.synthesis_period_end:
            raise RuntimeError("--synthesis-period-start and --synthesis-period-end must be provided together.")
        return SynthesisReportPeriod(
            report_type=args.synthesis_report_type or "scheduled",
            period_start=parse_local_datetime(args.synthesis_period_start, tz),
            period_end=parse_local_datetime(args.synthesis_period_end, tz),
            generated_at=generated_at,
        )
    return scheduled_synthesis_report_period(generated_at, tz)


def run_synthesis_command(args: argparse.Namespace, tz: ZoneInfo) -> int:
    period = synthesis_period_from_args(args, tz)
    store = create_analysis_store()
    run_logger = create_run_logger(period.generated_at.date(), f"scheduled-synthesis-{period.report_type}")
    try:
        run_logger.log(
            "start",
            "scheduled synthesis run started",
            run_type="scheduled_synthesis",
            report_type=period.report_type,
            period_start=period.period_start.isoformat(),
            period_end=period.period_end.isoformat(),
            generated_at=period.generated_at.isoformat(),
            dry_run=args.dry_run,
            send_email=args.send_email,
        )
        if args.dry_run:
            analyses = (
                store.list_episode_analyses(
                    period_start=period.period_start,
                    period_end=period.period_end,
                    generated_at=period.generated_at,
                )
                if store.backend == "turso" or ANALYSIS_DB_PATH.exists()
                else []
            )
            subject = build_synthesis_email_subject(period)
            print("\n--- DRY RUN SCHEDULED SYNTHESIS ---\n")
            print(f"Report Type: {period.report_type}")
            print(f"Period: {period.period_start.isoformat()} to {period.period_end.isoformat()}")
            print(f"Generated At: {period.generated_at.isoformat()}")
            print(f"Input Analysis Count: {len(analyses)}")
            if args.send_email:
                print("\n--- DRY RUN SYNTHESIS EMAIL PREVIEW ---\n")
                recipient_configured = bool(load_json(args.config, default={}).get("email", {}).get("recipient"))
                print(f"Recipient Configured: {recipient_configured}")
                print(f"Subject: {subject}")
                print("Body: scheduled synthesis report would be generated and sent in a non-dry-run.")
            print(f"Run log written to {run_logger.path}")
            run_logger.log(
                "finish",
                "scheduled synthesis dry run completed",
                input_analysis_count=len(analyses),
            )
            return 0

        cost_tracker = CostTracker()
        prompts = load_prompt_templates()
        model = os.getenv("OPENAI_SYNTHESIS_MODEL", os.getenv("OPENAI_SUMMARY_MODEL", "gpt-4o-mini"))

        def synthesis_chat(_client, model, messages, temperature=0.2, cost_tracker=None):
            return call_openai_chat(
                create_openai_client(),
                model=model,
                messages=messages,
                temperature=temperature,
                cost_tracker=cost_tracker,
            )

        def mention_extractor(*, analyses, website_markdown):
            return extract_mentions_with_model(
                client=None,
                chat=synthesis_chat,
                model=model,
                analyses=analyses,
                website_markdown=website_markdown,
                cost_tracker=cost_tracker,
            )

        result = generate_scheduled_synthesis_report(
            client=None,
            store=store,
            period=period,
            output_dir=SYNTHESIS_OUTPUT_DIR,
            prompts=prompts,
            chat=synthesis_chat,
            model=model,
            cost_tracker=cost_tracker,
            mention_extractor=mention_extractor,
        )
        run_logger.log(
            "synthesis",
            "scheduled synthesis report generated",
            status=result.status,
            report_id=result.report_id,
            input_analysis_count=result.input_analysis_count,
            output_path=result.output_path,
        )
        if args.send_email:
            config = load_json(args.config, default={})
            run_logger.log("email", "sending scheduled synthesis email", recipient_configured=True)
            try:
                send_email(config, result.email_subject, result.email_markdown)
            except Exception as exc:
                run_logger.log("email", "scheduled synthesis email delivery failed", error=sanitize_error(exc))
                raise
            run_logger.log("email", "scheduled synthesis email delivered")
            print(f"Synthesis email sent to {config['email']['recipient']}")
        print(
            "Synthesis report written: "
            f"status={result.status} id={result.report_id} "
            f"input_analysis_count={result.input_analysis_count} path={result.output_path}"
        )
        print(f"Run log written to {run_logger.path}")
        run_logger.log("finish", "scheduled synthesis run completed", status=result.status)
        return 0
    finally:
        run_logger.close()


def backup_analysis_database(target: date) -> Path:
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_path = DATA_DIR / f"podcast_tracker.db.before-repair-{target.isoformat()}-{timestamp}.bak"
    with sqlite3.connect(ANALYSIS_DB_PATH) as source, sqlite3.connect(backup_path) as destination:
        source.backup(destination)
    with sqlite3.connect(backup_path) as connection:
        result = connection.execute("PRAGMA integrity_check").fetchone()
    if result is None or result[0] != "ok":
        raise RuntimeError(f"Backup integrity check failed: {backup_path}")
    return backup_path


def run_repair_digest_command(args: argparse.Namespace, config: dict, tz: ZoneInfo) -> int:
    if args.send_email:
        raise RuntimeError("Historical repair never sends email. Confirm delivery in a separate command.")
    target = date.fromisoformat(args.repair_digest_date)
    store = create_analysis_store()
    if store.backend != "sqlite":
        raise RuntimeError(
            "Historical repair requires the SQLite backend because it creates and verifies "
            "a local database backup."
        )
    episode_keys = store.list_episode_keys_for_digest_date(target.isoformat())
    if not episode_keys:
        raise RuntimeError(f"No Episode Analyses found for digest date {target.isoformat()}.")
    existing = store.get_daily_digest(target.isoformat())

    episodes: list[Episode] = []
    unresolved: list[Episode] = []
    for episode_key in episode_keys:
        episode = store.get_episode(episode_key)
        if episode is None:
            raise RuntimeError(f"Episode metadata missing for {episode_key}.")
        episodes.append(episode)
        if store.get_latest_successful_episode_analysis(episode_key) is None:
            unresolved.append(episode)

    print(f"Repair date: {target.isoformat()}")
    print(f"Episode count: {len(episodes)}")
    print(f"Episodes requiring transcript analysis: {len(unresolved)}")
    for episode in unresolved:
        print(f"- {episode.source_name}: {episode.title}")
    if existing is None:
        print("Stored Daily Digest: missing (repair will not create a historical Digest implicitly)")
    if args.dry_run:
        print("Dry run: no backup, analysis, digest, or database changes were made.")
        return 0
    if existing is None:
        raise RuntimeError(
            f"Daily Digest {target.isoformat()} does not exist; refusing to create a historical Digest implicitly."
        )

    backup_path = backup_analysis_database(target)
    print(f"Verified backup: {backup_path}")
    run_logger = create_run_logger(target, "repair-digest")
    cost_tracker = CostTracker()
    client = create_openai_client() if unresolved else None
    failures: list[str] = []
    for episode in unresolved:
        try:
            result = summarize_episode_for_digest(
                client,
                episode,
                transcribe_audio=True,
                max_mb=int(os.getenv("AUDIO_MAX_MB", "24")),
                cost_tracker=cost_tracker,
                run_logger=run_logger,
            )
            created_at = datetime.now(tz)
            TRANSCRIPT_DIR.mkdir(parents=True, exist_ok=True)
            transcript_path = TRANSCRIPT_DIR / f"{episode_slug(episode)}-repair-{target.isoformat()}.txt"
            transcript_path.write_text(result.transcript or "", encoding="utf-8")
            if transcript_path.stat().st_size == 0:
                raise RuntimeError("Successful repair produced an empty transcript artifact.")
            store.save_episode_analysis(
                EpisodeAnalysisRecord(
                    episode=episode,
                    analysis_text=result.summary,
                    analysis_created_at=created_at,
                    summary_source="transcript",
                    digest_date=target.isoformat(),
                    model=os.getenv("OPENAI_SUMMARY_MODEL", "gpt-4o-mini"),
                    transcript_path=transcript_path,
                    metadata={"kol_radar_signals": build_episode_radar_metadata(result.summary)},
                )
            )
        except Exception as exc:
            failures.append(f"{episode.source_name}: {episode.title}: {sanitize_error(exc)}")
    if failures:
        run_logger.close()
        raise RuntimeError("Repair stopped before Digest update:\n" + "\n".join(failures))

    latest = [store.get_latest_successful_episode_analysis(key) for key in episode_keys]
    if any(item is None for item in latest):
        run_logger.close()
        raise RuntimeError("Repair stopped because at least one episode still lacks a successful transcript Analysis.")
    latest_analyses = [item for item in latest if item is not None]
    episode_by_key = {episode.key: episode for episode in episodes}
    episode_summaries = [
        (episode_by_key[item.episode_key], item.analysis_text) for item in latest_analyses
    ]
    checked_sources = existing.checked_sources
    no_new_sources = existing.no_new_sources
    digest = build_daily_digest(
        client or create_openai_client(), target, episode_summaries,
        cost_tracker=cost_tracker, checked_sources=checked_sources,
        no_new_sources=no_new_sources, processing_errors=[], run_logger=run_logger,
    )
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    COST_DIR.mkdir(parents=True, exist_ok=True)
    output_path = OUTPUT_DIR / f"{target.isoformat()}.txt"
    cost_path = COST_DIR / f"{target.isoformat()}-repair.json"
    output_path.write_text(digest, encoding="utf-8")
    cost_payload = {
        "repair": True,
        "target_date": target.isoformat(),
        "backup_path": str(backup_path),
        "episode_analysis_ids": [item.id for item in latest_analyses],
        "costs": cost_tracker.summary(),
    }
    save_json(cost_path, cost_payload)
    store.save_daily_digest(
        DailyDigestRecord(
            digest_date=target.isoformat(), generated_at=datetime.now(tz),
            digest_markdown=digest, checked_sources=checked_sources,
            no_new_sources=no_new_sources, errors=[],
            episode_analysis_ids=[item.id for item in latest_analyses],
            output_path=output_path, cost_path=cost_path, cost_metadata=cost_payload,
            email_subject=build_daily_digest_subject(config, target),
            email_status="repair_pending_confirmation",
        )
    )
    with sqlite3.connect(ANALYSIS_DB_PATH) as connection:
        integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
        foreign_keys = connection.execute("PRAGMA foreign_key_check").fetchall()
    run_logger.close()
    if integrity != "ok" or foreign_keys:
        raise RuntimeError(f"Post-repair database validation failed: integrity={integrity}, foreign_keys={foreign_keys}")
    print(f"Repaired Daily Digest with Analysis IDs: {[item.id for item in latest_analyses]}")
    print("Email and Synthesis Report regeneration require separate human confirmation.")
    return 0


def run_resend_daily_digest_command(
    args: argparse.Namespace,
    config: dict,
    tz: ZoneInfo,
) -> int:
    try:
        digest_date = date.fromisoformat(args.resend_digest).isoformat()
    except ValueError as exc:
        raise RuntimeError("--resend-digest must use YYYY-MM-DD.") from exc

    store = create_analysis_store()
    store.initialize()
    digest = store.get_daily_digest(digest_date)
    if digest is None:
        raise RuntimeError(f"No stored Daily Digest exists for {digest_date}.")
    if not digest.episode_analysis_ids:
        raise RuntimeError("Stored Daily Digest has no successful Episode Analyses; resend refused.")
    if any(error.get("stage") == "transcription" for error in digest.errors):
        raise RuntimeError("Stored Daily Digest has an unresolved transcription failure; resend refused.")

    subscriber_delivery = store.get_daily_digest_delivery(
        digest_date=digest_date,
        audience=DAILY_DIGEST_AUDIENCE_SUBSCRIBER,
    )
    if (
        digest.email_status == "delivered"
        or (
            subscriber_delivery is not None
            and subscriber_delivery.status in {"delivered", "sending"}
        )
    ):
        raise RuntimeError("Subscriber delivery is already complete or in progress; resend refused.")

    subject = (
        f"[補寄] {digest.email_subject}"
        if digest.email_subject
        else f"[補寄] {build_daily_digest_subject(config, date.fromisoformat(digest_date))}"
    )
    if args.dry_run:
        print("\n--- DRY RUN RESEND PREVIEW ---\n")
        print(f"Digest date: {digest_date}")
        print(f"Subject: {subject}")
        print("Audience: configured subscriber recipients")
        return 0
    if not args.send_email:
        raise RuntimeError("--resend-digest requires --send-email (or --dry-run for preview).")

    if not store.claim_daily_digest_delivery(
        digest_date=digest_date,
        audience=DAILY_DIGEST_AUDIENCE_SUBSCRIBER,
        reason="manual_resend",
    ):
        raise RuntimeError("Subscriber delivery is already complete or in progress; resend refused.")
    try:
        send_email(config, subject, digest.digest_markdown)
    except Exception as exc:
        store.update_daily_digest_delivery(
            digest_date=digest_date,
            audience=DAILY_DIGEST_AUDIENCE_SUBSCRIBER,
            status="failed",
            reason="manual_resend",
            error=sanitize_error(exc),
        )
        raise

    emailed_at = datetime.now(tz)
    store.update_daily_digest_delivery(
        digest_date=digest_date,
        audience=DAILY_DIGEST_AUDIENCE_SUBSCRIBER,
        status="delivered",
        reason="manual_resend",
        emailed_at=emailed_at,
    )
    store.update_daily_digest_email_status(
        digest_date=digest_date,
        email_status="delivered",
        emailed_at=emailed_at,
    )
    print(f"Stored Daily Digest {digest_date} sent to configured subscriber recipients.")
    return 0


def run_daily_digest(args: argparse.Namespace, config: dict, tz: ZoneInfo) -> int:
    target = resolve_target_date(args.date, tz)
    dates = selected_dates(target, args.lookback_days)
    send_empty = args.send_email or os.getenv("SEND_EMPTY_EMAIL", "false").lower() == "true"
    transcribe_audio = os.getenv("TRANSCRIBE_AUDIO", "true").lower() == "true"
    max_mb = int(os.getenv("AUDIO_MAX_MB", "24"))

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    COST_DIR.mkdir(parents=True, exist_ok=True)
    output_path = OUTPUT_DIR / f"{target.isoformat()}.txt"
    cost_path = COST_DIR / f"{target.isoformat()}.json"

    run_logger = create_run_logger(target, "daily-radar")
    with contextlib.closing(run_logger):
        run_logger.log(
            "start",
            "daily digest run started",
            run_type="daily_radar",
            target_date=target.isoformat(),
            dry_run=args.dry_run,
            send_email=args.send_email,
        )
        state = load_json(STATE_PATH, default={"processed": {}})
        processed = state.setdefault("processed", {})
        failed_episodes = state.setdefault("failed_episodes", {})
        state_changed = False

        print(f"Target dates: {', '.join(sorted(d.isoformat() for d in dates))}")
        episodes: list[Episode] = []
        checked_sources: list[str] = []
        no_new_sources: list[str] = []
        processing_errors: list[ProcessingError] = []
        for source in find_sources(config, args.source_name):
            source_name = source.get("name", "(unnamed)")
            checked_sources.append(source_name)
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

            matching_count = 0
            for episode in source_episodes:
                if episode.pub_dt.date() in dates:
                    episodes.append(episode)
                    matching_count += 1
            if matching_count == 0:
                no_new_sources.append(source_name)
            run_logger.log("rss", "source fetched", source=source_name, episodes=len(source_episodes))

        episodes.sort(key=lambda item: item.pub_dt)
        if args.dry_run:
            print("\n--- DRY RUN RSS CHECK ---\n")
            print(f"Checked sources: {len(checked_sources)}")
            print(f"Matching episodes: {len(episodes)}")
            if episodes:
                for episode in episodes:
                    print(f"- {episode.source_name}: {episode.title} ({episode.pub_dt.isoformat()})")
            else:
                print("No matching episodes for target date range.")
            if no_new_sources:
                print("\nSources with no matching episodes:")
                for source_name in no_new_sources:
                    print(f"- {source_name}")
            if processing_errors:
                print("\nRSS errors:")
                for error in processing_errors:
                    print(f"- {error.format()}")
            if args.send_email:
                print("\n--send-email ignored during dry-run RSS check.")
            run_logger.log(
                "finish",
                "dry run rss check completed",
                checked_sources=len(checked_sources),
                matching_episodes=len(episodes),
                failure_count=len(processing_errors),
            )
            print(f"\nRun log written to {run_logger.path}")
            return 1 if processing_errors else 0

        selection_time = datetime.now(tz)
        successful_store = create_analysis_store()
        pending: list[Episode] = []
        pending_keys: set[str] = set()
        retry_keys: set[str] = set()
        stored_episode_summaries: list[tuple[Episode, str]] = []
        for episode in episodes:
            if not args.force:
                existing_analysis = successful_store.get_latest_successful_episode_analysis(
                    episode.key
                )
                if existing_analysis is not None:
                    stored_episode_summaries.append((episode, existing_analysis.analysis_text))
                    continue
            failure = failed_episodes.get(episode.key)
            if failure and not args.force and not retry_is_eligible(failure, selection_time):
                continue
            pending.append(episode)
            pending_keys.add(episode.key)
            if failure:
                retry_keys.add(episode.key)

        for episode_key, failure in list(failed_episodes.items()):
            if successful_store.has_successful_episode_analysis(episode_key):
                del failed_episodes[episode_key]
                state_changed = True
                if episode_key in pending_keys:
                    pending = [episode for episode in pending if episode.key != episode_key]
                    pending_keys.discard(episode_key)
                    retry_keys.discard(episode_key)
                continue
            if episode_key in pending_keys:
                continue
            if not args.force and not retry_is_eligible(failure, selection_time):
                continue
            try:
                retry_episode = episode_from_retry_record(failure)
            except Exception as exc:
                failure["status"] = "manual_confirmation"
                failure["next_retry_at"] = None
                failure["last_error"] = f"Invalid retry record: {sanitize_error(exc)}"
                state_changed = True
                continue
            pending.append(retry_episode)
            pending_keys.add(episode_key)
            retry_keys.add(episode_key)

        pending.sort(key=lambda item: item.pub_dt)

        existing_digest = (
            successful_store.get_daily_digest(target.isoformat()) if successful_store else None
        )
        print(f"Found {len(episodes)} episode(s), pending {len(pending)}.")
        run_logger.log("selection", "episodes selected", found=len(episodes), pending=len(pending))
        if (
            not pending
            and not processing_errors
            and (
                existing_digest is not None
                or (not stored_episode_summaries and not send_empty)
            )
        ):
            if state_changed and not args.dry_run:
                save_json(STATE_PATH, state)
            print("No pending episodes or the daily digest already exists. Skipping output.")
            run_logger.log(
                "finish",
                "no pending episodes; output skipped",
                existing_digest=existing_digest is not None,
            )
            return 0

        if pending or stored_episode_summaries:
            client = create_openai_client()
        else:
            client = None
        cost_tracker = CostTracker()
        episode_summaries = list(stored_episode_summaries)
        pending_state_records: list[tuple[str, dict]] = []
        pending_analysis_records: list[PendingEpisodeAnalysis] = []
        successful_retry_keys: set[str] = set()

        for episode in pending:
            print(f"Processing {episode.source_name}: {episode.title}")
            run_logger.log("episode", "processing started", source=episode.source_name, episode=episode.title)
            try:
                result = summarize_episode_for_digest(
                    client,
                    episode,
                    transcribe_audio=transcribe_audio,
                    max_mb=max_mb,
                    cost_tracker=cost_tracker,
                    run_logger=run_logger,
                )
                episode_summaries.append((episode, result.summary))

                if not args.dry_run:
                    processed_at = datetime.now(tz)
                    retry_record = failed_episodes.get(episode.key) if episode.key in retry_keys else None
                    analysis_digest_date = str(
                        (retry_record or {}).get("digest_date") or target.isoformat()
                    )
                    state_record = {
                        "source": episode.source_name,
                        "title": episode.title,
                        "guid": episode.guid,
                        "pub_dt": episode.pub_dt.isoformat(),
                        "processed_at": processed_at.isoformat(),
                        "digest_date": analysis_digest_date,
                        "delivery_status": "pending_email",
                        "summary_source": result.summary_source,
                    }
                    if result.transcription_error:
                        state_record["transcription_error"] = result.transcription_error
                    pending_state_records.append((episode.key, state_record))
                    pending_analysis_records.append(
                        PendingEpisodeAnalysis(
                            episode=episode,
                            analysis_text=result.summary,
                            analysis_created_at=processed_at,
                            summary_source=result.summary_source,
                            digest_date=analysis_digest_date,
                            transcription_error=result.transcription_error,
                            metadata={
                                "kol_radar_signals": build_episode_radar_metadata(result.summary),
                            },
                        )
                    )
                    if episode.key in retry_keys:
                        successful_retry_keys.add(episode.key)
                run_logger.log("episode", "processing completed", source=episode.source_name, episode=episode.title)
            except Exception as exc:  # Keep the digest running even if one episode fails.
                stage = exc.stage if isinstance(exc, EpisodeProcessingFailure) else "episode"
                reason = sanitize_error(exc)
                error = ProcessingError(
                    source=episode.source_name,
                    episode=episode.title,
                    stage=stage,
                    reason=reason,
                )
                processing_errors.append(error)
                if not args.dry_run:
                    failure = record_episode_failure(
                        failed_episodes,
                        episode=episode,
                        stage=stage,
                        error=reason,
                        failed_at=datetime.now(tz),
                        digest_date=target.isoformat(),
                    )
                    state_changed = True
                run_logger.log(
                    stage,
                    "processing failed",
                    source=episode.source_name,
                    episode=episode.title,
                    attempts=failure["attempts"] if not args.dry_run else None,
                    retry_status=failure["status"] if not args.dry_run else None,
                    next_retry_at=failure["next_retry_at"] if not args.dry_run else None,
                    error=reason,
                )
                print(f"ERROR: {error.format()}", file=sys.stderr)

        if episode_summaries:
            run_logger.log("digest", "building daily digest", summaries=len(episode_summaries))
            digest = build_daily_digest(
                client,
                target,
                episode_summaries,
                cost_tracker=cost_tracker,
                checked_sources=checked_sources,
                no_new_sources=no_new_sources,
                processing_errors=processing_errors,
                run_logger=run_logger,
            )
        else:
            digest = build_daily_digest(
                client,
                target,
                episode_summaries,
                cost_tracker=cost_tracker,
                checked_sources=checked_sources,
                no_new_sources=no_new_sources,
                processing_errors=processing_errors,
                run_logger=run_logger,
            )
        if processing_errors and "## 失敗需人工確認" not in digest:
            digest += "\n\n## 失敗需人工確認\n" + "\n".join(f"- {error.format()}" for error in processing_errors)

        output_path.write_text(digest, encoding="utf-8")
        error_records = [
            {
                "source": error.source,
                "episode": error.episode,
                "stage": error.stage,
                "reason": error.reason,
            }
            for error in processing_errors
        ]
        cost_payload = {
            "target_date": target.isoformat(),
            "episodes_found": len(episodes),
            "episodes_pending": len(pending),
            "episodes_summarized": len(episode_summaries),
            "errors": error_records,
            "log_path": str(run_logger.path),
            "costs": cost_tracker.summary(),
        }
        save_json(cost_path, cost_payload)
        run_logger.log("cost", "cost report written", path=cost_path)

        episode_analysis_ids: list[int] = []
        if pending_analysis_records:
            store = create_analysis_store()
            for record in pending_analysis_records:
                analysis_id = store.save_episode_analysis(
                    EpisodeAnalysisRecord(
                        episode=record.episode,
                        analysis_text=record.analysis_text,
                        analysis_created_at=record.analysis_created_at,
                        summary_source=record.summary_source,
                        digest_date=record.digest_date,
                        model=os.getenv("OPENAI_SUMMARY_MODEL", "gpt-4o-mini"),
                        digest_path=output_path,
                        cost_path=cost_path,
                        transcription_error=record.transcription_error,
                        metadata=record.metadata,
                    )
                )
                episode_analysis_ids.append(analysis_id)
                if record.episode.key in successful_retry_keys and record.episode.key in failed_episodes:
                    del failed_episodes[record.episode.key]
                    state_changed = True
            run_logger.log("analysis_store", "episode analyses persisted", count=len(pending_analysis_records))

        if not args.dry_run:
            store = create_analysis_store()
            episode_analysis_ids = []
            for episode, _summary in episode_summaries:
                analysis = store.get_latest_successful_episode_analysis(episode.key)
                if analysis is not None and analysis.id not in episode_analysis_ids:
                    episode_analysis_ids.append(analysis.id)

        if state_changed and not args.dry_run:
            save_json(STATE_PATH, state)

        subject = build_daily_digest_subject(config, target)
        email_route = select_daily_digest_email_route(
            matching_episode_count=len(episodes),
            successful_analysis_count=len(episode_analysis_ids),
            processing_errors=processing_errors,
        )
        if not args.dry_run:
            store.save_daily_digest(
                DailyDigestRecord(
                    digest_date=target.isoformat(),
                    generated_at=datetime.now(tz),
                    digest_markdown=digest,
                    checked_sources=checked_sources,
                    no_new_sources=no_new_sources,
                    errors=error_records,
                    episode_analysis_ids=episode_analysis_ids,
                    output_path=output_path,
                    cost_path=cost_path,
                    cost_metadata=cost_payload,
                    email_subject=subject,
                    email_status=(
                        "pending_email"
                        if args.send_email
                        and email_route.audience == DAILY_DIGEST_AUDIENCE_SUBSCRIBER
                        else (
                            "pending_administrator"
                            if args.send_email
                            else "not_requested"
                        )
                    ),
                )
            )
            existing_subscriber_delivery = store.get_daily_digest_delivery(
                digest_date=target.isoformat(),
                audience=DAILY_DIGEST_AUDIENCE_SUBSCRIBER,
            )
            if email_route.audience == DAILY_DIGEST_AUDIENCE_ADMINISTRATOR:
                if (
                    existing_subscriber_delivery is None
                    or existing_subscriber_delivery.status != "delivered"
                ):
                    store.update_daily_digest_delivery(
                        digest_date=target.isoformat(),
                        audience=DAILY_DIGEST_AUDIENCE_SUBSCRIBER,
                        status=(
                            "not_applicable"
                            if email_route.reason == "no_episodes"
                            else "pending_manual_release"
                        ),
                        reason=email_route.reason,
                    )
            if (
                email_route.audience != DAILY_DIGEST_AUDIENCE_SUBSCRIBER
                or existing_subscriber_delivery is None
                or existing_subscriber_delivery.status != "delivered"
            ):
                store.update_daily_digest_delivery(
                    digest_date=target.isoformat(),
                    audience=email_route.audience,
                    status="pending" if args.send_email else "not_requested",
                    reason=email_route.reason,
                )
            run_logger.log(
                "analysis_store",
                "daily digest persisted",
                digest_date=target.isoformat(),
                episode_analysis_count=len(episode_analysis_ids),
            )
        if args.dry_run:
            print("\n--- DRY RUN DIGEST ---\n")
            print(textwrap.shorten(digest.replace("\n", " "), width=2000, placeholder=" ..."))
            if args.send_email:
                print("\n--- DRY RUN EMAIL PREVIEW ---\n")
                print(f"Recipient: {config['email']['recipient']}")
                print(f"Subject: {subject}")
                print("Body:")
                print(digest)
            print(f"\nDigest written to {output_path}")
            print(f"Cost report written to {cost_path}")
            print(f"Run log written to {run_logger.path}")
            run_logger.log("finish", "dry run completed", digest_path=output_path, cost_path=cost_path)
            return 0

        if args.send_email:
            administrator_recipient = None
            if email_route.audience == DAILY_DIGEST_AUDIENCE_ADMINISTRATOR:
                try:
                    administrator_recipient = administrator_email()
                except RuntimeError:
                    delivery_store = create_analysis_store()
                    delivery_store.update_daily_digest_delivery(
                        digest_date=target.isoformat(),
                        audience=email_route.audience,
                        status="failed",
                        reason=email_route.reason,
                        error="Administrator email configuration is missing or invalid.",
                    )
                    delivery_store.update_daily_digest_email_status(
                        digest_date=target.isoformat(),
                        email_status="administrator_failed",
                    )
                    raise
            run_logger.log(
                "email",
                "sending daily radar email",
                audience=email_route.audience,
                reason=email_route.reason,
            )
            try:
                if email_route.audience == DAILY_DIGEST_AUDIENCE_ADMINISTRATOR:
                    send_email(
                        config,
                        subject,
                        digest,
                        recipient_override=administrator_recipient,
                    )
                else:
                    send_email(config, subject, digest)
            except Exception as exc:
                run_logger.log("email", "daily radar email delivery failed")
                delivery_error = (
                    "Administrator email delivery failed."
                    if email_route.audience == DAILY_DIGEST_AUDIENCE_ADMINISTRATOR
                    else sanitize_error(exc)
                )
                delivery_store = create_analysis_store()
                delivery_store.update_daily_digest_delivery(
                    digest_date=target.isoformat(),
                    audience=email_route.audience,
                    status="failed",
                    reason=email_route.reason,
                    error=delivery_error,
                )
                delivery_store.update_daily_digest_email_status(
                    digest_date=target.isoformat(),
                    email_status=(
                        "administrator_failed"
                        if email_route.audience == DAILY_DIGEST_AUDIENCE_ADMINISTRATOR
                        else "failed"
                    ),
                )
                if email_route.audience == DAILY_DIGEST_AUDIENCE_ADMINISTRATOR:
                    raise RuntimeError(delivery_error) from None
                raise
            print(f"Email sent to configured {email_route.audience} recipient(s).")
            emailed_at_dt = datetime.now(tz)
            emailed_at = emailed_at_dt.isoformat()
            if email_route.audience == DAILY_DIGEST_AUDIENCE_SUBSCRIBER:
                for episode_key, state_record in pending_state_records:
                    state_record["emailed_at"] = emailed_at
                    state_record["delivery_status"] = "delivered"
                    processed[episode_key] = state_record
                if pending_state_records:
                    save_json(STATE_PATH, state)
                create_analysis_store().update_daily_digest_email_status(
                    digest_date=target.isoformat(),
                    email_status="delivered",
                    emailed_at=emailed_at_dt,
                )
            else:
                create_analysis_store().update_daily_digest_email_status(
                    digest_date=target.isoformat(),
                    email_status="administrator_delivered",
                )
            create_analysis_store().update_daily_digest_delivery(
                digest_date=target.isoformat(),
                audience=email_route.audience,
                status="delivered",
                reason=email_route.reason,
                emailed_at=emailed_at_dt,
            )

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

    if args.check_database:
        return check_database_command()

    if args.check_transcriber:
        return check_transcriber()

    if args.transcribe_file:
        return transcribe_file_command(args.transcribe_file)

    if args.check_ffmpeg:
        return print_ffmpeg_status()

    if args.split_audio:
        max_mb = int(os.getenv("AUDIO_MAX_MB", "24"))
        return split_audio_command(args.split_audio, max_mb=max_mb)

    if args.compress_audio:
        return compress_audio_command(args.compress_audio)

    if args.send_telegram_file:
        return send_telegram_file_command(args.send_telegram_file, caption=args.telegram_caption)

    if args.analyze_audio:
        return analyze_audio_command(args)

    config = load_json(args.config, default={})
    validate_config(config)
    tz = ZoneInfo(config.get("timezone", "Asia/Taipei"))
    if args.backfill_analyses:
        result = backfill_episode_analyses(DATA_DIR, create_analysis_store(), tz)
        print(f"Backfilled episode analyses: imported={result.imported}, skipped={result.skipped}")
        return 0
    if args.repair_digest_date:
        return run_repair_digest_command(args, config, tz)
    if args.resend_digest:
        return run_resend_daily_digest_command(args, config, tz)
    if args.generate_synthesis:
        return run_synthesis_command(args, tz)
    if args.latest_only:
        return process_single_episode_command(args, config, tz)
    return run_daily_digest(args, config, tz)


if __name__ == "__main__":
    raise SystemExit(main())
