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

    return BackfillResult(imported=imported, skipped=skipped)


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
