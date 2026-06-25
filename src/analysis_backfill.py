from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from analysis_store import EpisodeAnalysisRecord, EpisodeAnalysisStore
from episode_signals import build_episode_radar_metadata
from podcast_models import Episode
from storage import load_json


@dataclass
class BackfillResult:
    imported: int
    skipped: int


def backfill_episode_analyses(data_dir: Path, store: EpisodeAnalysisStore, tz: ZoneInfo) -> BackfillResult:
    store.initialize()
    state = load_json(data_dir / "state.json", default={"processed": {}})
    processed = state.get("processed", {})
    imported = 0
    skipped = 0

    for episode_key, entry in processed.items():
        try:
            record = backfill_record_from_state_entry(episode_key, entry, data_dir, tz)
        except ValueError:
            skipped += 1
            continue
        store.save_episode_analysis(record)
        imported += 1

    for cost_path in sorted((data_dir / "costs").glob("*-cost.json")):
        try:
            record = backfill_record_from_single_episode_cost(cost_path, data_dir, tz)
        except ValueError:
            skipped += 1
            continue
        store.save_episode_analysis(record)
        imported += 1

    return BackfillResult(imported=imported, skipped=skipped)


def backfill_record_from_single_episode_cost(
    cost_path: Path,
    data_dir: Path,
    tz: ZoneInfo,
) -> EpisodeAnalysisRecord:
    payload = load_json(cost_path, default={})
    episode_payload = payload.get("episode") or {}
    artifacts = payload.get("artifacts") or {}

    source = str(episode_payload.get("source") or "")
    title = str(episode_payload.get("title") or "")
    guid = str(episode_payload.get("guid") or cost_path.stem.removesuffix("-cost"))
    if not source or not title:
        raise ValueError("Single episode cost artifact must include episode source and title.")

    analysis_path = resolve_artifact_path(artifacts.get("analysis_path"), data_dir)
    if analysis_path is None or not analysis_path.exists():
        raise ValueError("Single episode backfill could not find analysis text artifact.")
    analysis_text = analysis_path.read_text(encoding="utf-8").strip()
    if not analysis_text:
        raise ValueError("Single episode analysis artifact is empty.")

    transcript_path = resolve_artifact_path(artifacts.get("transcript_path"), data_dir)
    published_at = parse_state_datetime(episode_payload.get("pub_dt"), tz)
    analysis_created_at = datetime.fromtimestamp(analysis_path.stat().st_mtime, tz)
    metadata_quality = "artifact"
    if published_at is None:
        published_at = analysis_created_at
        metadata_quality = "inferred"

    episode = Episode(
        source_name=source,
        title=title,
        guid=guid,
        link=str(episode_payload.get("link") or ""),
        pub_dt=published_at,
        description=str(episode_payload.get("description") or ""),
        audio_url=episode_payload.get("audio_url"),
        duration_seconds=episode_payload.get("duration_seconds"),
    )

    return EpisodeAnalysisRecord(
        episode=episode,
        analysis_text=analysis_text,
        analysis_created_at=analysis_created_at,
        summary_source=str(payload.get("summary_source") or "transcript"),
        digest_date=analysis_created_at.date().isoformat(),
        digest_path=analysis_path,
        cost_path=cost_path,
        transcript_path=transcript_path if transcript_path and transcript_path.exists() else None,
        transcription_error=payload.get("transcription_error"),
        metadata={
            "backfilled": True,
            "metadata_quality": metadata_quality,
            "backfill_source": "single_episode_cost",
            "kol_radar_signals": build_episode_radar_metadata(analysis_text),
            "single_episode_artifacts": artifacts,
        },
    )


def resolve_artifact_path(value, data_dir: Path) -> Path | None:
    if not value:
        return None
    path = Path(str(value))
    if path.is_absolute():
        return path
    if path.exists():
        return path
    candidate = data_dir.parent / path
    if candidate.exists():
        return candidate
    return path


def backfill_record_from_state_entry(
    episode_key: str,
    entry: dict,
    data_dir: Path,
    tz: ZoneInfo,
) -> EpisodeAnalysisRecord:
    source = str(entry.get("source") or "")
    title = str(entry.get("title") or "")
    guid = str(entry.get("guid") or episode_key.split(":", 1)[-1])
    if not source or not title:
        raise ValueError("Backfill state entry must include source and title.")

    digest_date = str(entry.get("digest_date") or "")
    digest_path = data_dir / "digests" / f"{digest_date}.txt" if digest_date else None
    digest_text = digest_path.read_text(encoding="utf-8") if digest_path and digest_path.exists() else ""
    analysis_text = extract_episode_analysis_from_digest(digest_text, source=source, title=title)

    metadata_quality = "artifact"
    if not analysis_text:
        analysis_text = digest_text
        metadata_quality = "inferred"
    if not analysis_text:
        raise ValueError("Backfill could not find analysis text.")

    analysis_created_at = parse_state_datetime(entry.get("processed_at"), tz)
    if analysis_created_at is None and digest_path and digest_path.exists():
        analysis_created_at = datetime.fromtimestamp(digest_path.stat().st_mtime, tz)
        metadata_quality = "inferred"
    if analysis_created_at is None:
        raise ValueError("Backfill could not infer analysis_created_at.")

    published_at = parse_state_datetime(entry.get("pub_dt"), tz) or analysis_created_at
    episode = Episode(
        source_name=source,
        title=title,
        guid=guid,
        link=str(entry.get("link") or ""),
        pub_dt=published_at,
        description=str(entry.get("description") or ""),
        audio_url=entry.get("audio_url"),
        duration_seconds=entry.get("duration_seconds"),
    )

    return EpisodeAnalysisRecord(
        episode=episode,
        analysis_text=analysis_text,
        analysis_created_at=analysis_created_at,
        summary_source=str(entry.get("summary_source") or "unknown"),
        digest_date=digest_date or analysis_created_at.date().isoformat(),
        digest_path=digest_path if digest_path and digest_path.exists() else None,
        cost_path=data_dir / "costs" / f"{digest_date}.json" if digest_date else None,
        transcription_error=entry.get("transcription_error"),
        metadata={
            "backfilled": True,
            "metadata_quality": metadata_quality,
            "kol_radar_signals": build_episode_radar_metadata(analysis_text),
        },
    )


def extract_episode_analysis_from_digest(digest_text: str, *, source: str, title: str) -> str:
    heading = f"### {source} - {title}"
    start = digest_text.find(heading)
    if start < 0:
        return ""

    body_start = start + len(heading)
    candidates = [
        index
        for marker in ("\n### ", "\n## 原始集數連結", "\n## 處理錯誤")
        if (index := digest_text.find(marker, body_start)) >= 0
    ]
    end = min(candidates) if candidates else len(digest_text)
    return digest_text[body_start:end].strip()


def parse_state_datetime(value, tz: ZoneInfo) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return parsed.astimezone(tz) if parsed.tzinfo else parsed.replace(tzinfo=tz)
