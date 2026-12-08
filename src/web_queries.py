from __future__ import annotations

import json
from pathlib import Path

try:
    from analysis_store import EpisodeAnalysisStore
except ModuleNotFoundError:
    from .analysis_store import EpisodeAnalysisStore


DatabaseSource = Path | EpisodeAnalysisStore


def as_store(source: DatabaseSource) -> EpisodeAnalysisStore:
    return source if isinstance(source, EpisodeAnalysisStore) else EpisodeAnalysisStore(source)


def connect(source: DatabaseSource):
    return as_store(source).connect()


def row_to_dict(row) -> dict | None:
    return dict(row) if row else None


def unique_values(values) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        item = str(value or "").strip()
        if not item or item in seen:
            continue
        seen.add(item)
        result.append(item)
    return result


def load_json_object(value: str | None) -> dict:
    try:
        parsed = json.loads(value or "{}")
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def load_radar_signals(value: str | None) -> dict:
    metadata = load_json_object(value)
    signals = metadata.get("kol_radar_signals")
    return signals if isinstance(signals, dict) else {}


def signal_episode_rows(db_path: DatabaseSource) -> list[dict]:
    with connect(db_path) as connection:
        rows = connection.execute(
            """
            SELECT ea.id, ea.metadata_json, ea.analysis_created_at, ea.digest_date,
                   e.podcast_source, e.title AS episode_title, e.link AS episode_link
            FROM episode_analyses ea
            JOIN episodes e ON e.episode_key = ea.episode_key
            ORDER BY ea.analysis_created_at DESC, ea.id DESC
            """
        ).fetchall()

    episodes = []
    for row in rows:
        item = dict(row)
        signals = load_radar_signals(item.pop("metadata_json", None))
        item["topics"] = signals.get("topics") if isinstance(signals.get("topics"), list) else []
        item["companies"] = signals.get("companies") if isinstance(signals.get("companies"), list) else []
        item["industries"] = signals.get("industries") if isinstance(signals.get("industries"), list) else []
        item["macro_keywords"] = signals.get("macro_keywords") if isinstance(signals.get("macro_keywords"), list) else []
        episodes.append(item)
    return episodes


def radar_topic_index(db_path: DatabaseSource) -> dict[str, dict]:
    topics: dict[str, dict] = {}
    for episode in signal_episode_rows(db_path):
        for signal in episode["topics"]:
            if not isinstance(signal, dict):
                continue
            name = str(signal.get("name") or "").strip()
            if not name:
                continue
            item = topics.setdefault(
                name,
                {
                    "name": name,
                    "display_name": name,
                    "source_count": 0,
                    "episode_count": 0,
                    "signal_count": 0,
                    "episodes": [],
                    "stance_distribution": {},
                    "related_companies": [],
                    "industries": [],
                    "macro_keywords": [],
                    "history": {},
                },
            )
            source_ref = signal_source_reference(episode, signal)
            item["episodes"].append(source_ref)
            item["signal_count"] += 1
            stance = str(signal.get("stance_label") or signal.get("stance") or "未記錄").strip()
            item["stance_distribution"][stance] = item["stance_distribution"].get(stance, 0) + 1
            item["related_companies"].extend(signal.get("companies") or [])
            item["industries"].extend(signal.get("industries") or [])
            item["macro_keywords"].extend(signal.get("macro_keywords") or [])
            day = str(episode.get("digest_date") or episode.get("analysis_created_at") or "")[:10]
            if day:
                item["history"][day] = item["history"].get(day, 0) + 1

    for item in topics.values():
        item["source_count"] = len({episode["podcast_source"] for episode in item["episodes"]})
        item["episode_count"] = len({episode["episode_analysis_id"] for episode in item["episodes"]})
        item["related_companies"] = unique_values(item["related_companies"])
        item["industries"] = unique_values(item["industries"])
        item["macro_keywords"] = unique_values(item["macro_keywords"])
        item["history"] = [
            {"date": date, "count": count}
            for date, count in sorted(item["history"].items(), reverse=True)
        ]
    return topics


def radar_company_index(db_path: DatabaseSource) -> dict[str, dict]:
    companies: dict[str, dict] = {}
    for episode in signal_episode_rows(db_path):
        for signal in episode["companies"]:
            if not isinstance(signal, dict):
                continue
            name = str(signal.get("name") or "").strip()
            if not name:
                continue
            item = companies.setdefault(
                name,
                {
                    "name": name,
                    "display_name": name,
                    "aliases": [],
                    "source_count": 0,
                    "episode_count": 0,
                    "signal_count": 0,
                    "episodes": [],
                    "related_topics": [],
                    "history": {},
                },
            )
            item["episodes"].append(signal_source_reference(episode, signal))
            item["signal_count"] += 1
            if signal.get("topic"):
                item["related_topics"].append(signal["topic"])
            day = str(episode.get("digest_date") or episode.get("analysis_created_at") or "")[:10]
            if day:
                item["history"][day] = item["history"].get(day, 0) + 1

        for topic in episode["topics"]:
            if not isinstance(topic, dict):
                continue
            for company_name in topic.get("companies") or []:
                name = str(company_name or "").strip()
                if name in companies and topic.get("name"):
                    companies[name]["related_topics"].append(topic["name"])

    for item in companies.values():
        item["source_count"] = len({episode["podcast_source"] for episode in item["episodes"]})
        item["episode_count"] = len({episode["episode_analysis_id"] for episode in item["episodes"]})
        item["related_topics"] = unique_values(item["related_topics"])
        item["history"] = [
            {"date": date, "count": count}
            for date, count in sorted(item["history"].items(), reverse=True)
        ]
    return companies


def signal_source_reference(episode: dict, signal: dict) -> dict:
    evidence = signal.get("evidence") or signal.get("context") or signal.get("thesis") or ""
    return {
        "episode_analysis_id": episode["id"],
        "podcast_source": episode["podcast_source"],
        "episode_title": episode["episode_title"],
        "episode_link": episode["episode_link"],
        "analysis_created_at": episode["analysis_created_at"],
        "evidence_snippet": evidence,
        "topic": signal.get("topic") or signal.get("name") or "",
        "stance": signal.get("stance_label") or signal.get("stance") or "",
        "context": signal.get("context") or signal.get("thesis") or "",
    }


def list_daily_digests(db_path: Path) -> list[dict]:
    with connect(db_path) as connection:
        rows = connection.execute(
            """
            SELECT dd.id, dd.digest_date, dd.generated_at, dd.email_subject,
                   dd.email_status, dd.output_path, dd.cost_metadata_json,
                   COUNT(ddi.id) AS episode_analysis_count
            FROM daily_digests dd
            LEFT JOIN daily_digest_items ddi ON ddi.daily_digest_id = dd.id
            GROUP BY dd.id
            ORDER BY dd.digest_date DESC, dd.generated_at DESC, dd.id DESC
            """
        ).fetchall()
    digests = []
    for row in rows:
        item = dict(row)
        item["cost_metadata"] = json.loads(item["cost_metadata_json"] or "{}")
        digests.append(item)
    return digests


def get_daily_digest(db_path: Path, digest_id: int) -> dict | None:
    with connect(db_path) as connection:
        row = connection.execute(
            """
            SELECT id, digest_date, generated_at, digest_markdown,
                   checked_sources_json, no_new_sources_json, errors_json,
                   output_path, cost_path, cost_metadata_json,
                   email_subject, email_status, emailed_at
            FROM daily_digests
            WHERE id = ?
            """,
            (digest_id,),
        ).fetchone()
        if row is None:
            return None
        episode_rows = connection.execute(
            """
            SELECT ea.id, e.podcast_source, e.title AS episode_title,
                   e.link AS episode_link, ea.analysis_created_at,
                   ea.summary_source, ddi.position
            FROM daily_digest_items ddi
            JOIN episode_analyses ea ON ea.id = ddi.episode_analysis_id
            JOIN episodes e ON e.episode_key = ea.episode_key
            WHERE ddi.daily_digest_id = ?
            ORDER BY ddi.position, ddi.id
            """,
            (digest_id,),
        ).fetchall()

    digest = dict(row)
    digest["checked_sources"] = json.loads(digest["checked_sources_json"] or "[]")
    digest["no_new_sources"] = json.loads(digest["no_new_sources_json"] or "[]")
    digest["errors"] = json.loads(digest["errors_json"] or "[]")
    digest["cost_metadata"] = json.loads(digest["cost_metadata_json"] or "{}")
    digest["display_markdown"] = daily_digest_display_markdown(digest["digest_markdown"])
    digest["episode_analyses"] = [dict(episode_row) for episode_row in episode_rows]
    return digest


def daily_digest_display_markdown(markdown_text: str) -> str:
    omitted_headings = {"成功摘要", "原始集數連結"}
    sections: list[list[str]] = []
    current: list[str] = []
    for line in (markdown_text or "").splitlines():
        if line.startswith("## "):
            if current:
                sections.append(current)
            current = [line]
        else:
            current.append(line)
    if current:
        sections.append(current)

    kept_sections = []
    for section in sections:
        heading = section[0].removeprefix("## ").strip() if section and section[0].startswith("## ") else ""
        if heading in omitted_headings:
            continue
        kept_sections.append("\n".join(section).strip())
    return "\n\n".join(section for section in kept_sections if section).strip()


def get_episode_analysis(db_path: Path, analysis_id: int) -> dict | None:
    with connect(db_path) as connection:
        row = connection.execute(
            """
            SELECT ea.id, ea.episode_key, e.podcast_source, e.title AS episode_title,
                   e.link AS episode_link, e.published_at, ea.analysis_text,
                   ea.analysis_created_at, ea.summary_source, ea.digest_date,
                   ea.prompt_version, ea.model, ea.digest_path, ea.cost_path,
                   ea.transcript_path, ea.transcription_error, ea.metadata_json
            FROM episode_analyses ea
            JOIN episodes e ON e.episode_key = ea.episode_key
            WHERE ea.id = ?
              AND ea.summary_source = 'transcript'
              AND ea.transcription_error IS NULL
            """,
            (analysis_id,),
        ).fetchone()
    item = row_to_dict(row)
    if item:
        item["radar_signals"] = load_radar_signals(item.pop("metadata_json", None))
    return item


def list_episode_analyses(db_path: Path) -> list[dict]:
    with connect(db_path) as connection:
        rows = connection.execute(
            """
            SELECT ea.id, e.podcast_source, e.title AS episode_title,
                   e.link AS episode_link, ea.analysis_created_at,
                   ea.summary_source, ea.digest_date, ea.prompt_version,
                   ea.model, ea.cost_path
            FROM episode_analyses ea
            JOIN episodes e ON e.episode_key = ea.episode_key
            WHERE ea.summary_source = 'transcript'
              AND ea.transcription_error IS NULL
              AND NOT EXISTS (
                  SELECT 1 FROM episode_analyses newer
                  WHERE newer.episode_key = ea.episode_key
                    AND newer.summary_source = 'transcript'
                    AND newer.transcription_error IS NULL
                    AND (
                        newer.analysis_created_at > ea.analysis_created_at
                        OR (
                            newer.analysis_created_at = ea.analysis_created_at
                            AND newer.id > ea.id
                        )
                    )
              )
            ORDER BY ea.analysis_created_at DESC, ea.id DESC
            """
        ).fetchall()
    return [dict(row) for row in rows]


def list_transcription_history(db_path: DatabaseSource) -> list[dict]:
    with connect(db_path) as connection:
        rows = connection.execute(
            """
            SELECT ea.id, ea.episode_key, e.podcast_source,
                   e.title AS episode_title, ea.analysis_created_at,
                   ea.summary_source, ea.digest_date, ea.transcription_error,
                   (
                       SELECT successful.id
                       FROM episode_analyses successful
                       WHERE successful.episode_key = ea.episode_key
                         AND successful.summary_source = 'transcript'
                         AND successful.transcription_error IS NULL
                       ORDER BY successful.analysis_created_at DESC, successful.id DESC
                       LIMIT 1
                   ) AS successful_analysis_id,
                   COUNT(DISTINCT ddi.daily_digest_id) AS daily_digest_count
            FROM episode_analyses ea
            JOIN episodes e ON e.episode_key = ea.episode_key
            LEFT JOIN daily_digest_items ddi ON ddi.episode_analysis_id = ea.id
            WHERE ea.summary_source <> 'transcript' OR ea.transcription_error IS NOT NULL
            GROUP BY ea.id
            ORDER BY ea.analysis_created_at DESC, ea.id DESC
            """
        ).fetchall()
    return [dict(row) for row in rows]


def list_companies(db_path: DatabaseSource) -> list[dict]:
    return sorted(
        radar_company_index(db_path).values(),
        key=lambda item: (-item["source_count"], -item["episode_count"], item["name"]),
    )


def get_company(db_path: DatabaseSource, name: str) -> dict | None:
    return radar_company_index(db_path).get(name)


def list_topics(db_path: DatabaseSource) -> list[dict]:
    return sorted(
        radar_topic_index(db_path).values(),
        key=lambda item: (-item["source_count"], -item["episode_count"], item["name"]),
    )


def get_topic(db_path: DatabaseSource, name: str) -> dict | None:
    return radar_topic_index(db_path).get(name)


def list_sources(db_path: Path) -> list[dict]:
    sources: dict[str, dict] = {}
    for episode in signal_episode_rows(db_path):
        item = sources.setdefault(
            episode["podcast_source"],
            {
                "name": episode["podcast_source"],
                "episode_count": 0,
                "topic_count": 0,
                "company_count": 0,
                "latest_analysis_created_at": episode["analysis_created_at"],
                "topics": [],
                "companies": [],
            },
        )
        item["episode_count"] += 1
        item["topics"].extend(topic.get("name") for topic in episode["topics"] if isinstance(topic, dict))
        item["companies"].extend(company.get("name") for company in episode["companies"] if isinstance(company, dict))
        item["latest_analysis_created_at"] = max(item["latest_analysis_created_at"], episode["analysis_created_at"])

    for item in sources.values():
        item["topics"] = unique_values(item["topics"])
        item["companies"] = unique_values(item["companies"])
        item["topic_count"] = len(item["topics"])
        item["company_count"] = len(item["companies"])
    return sorted(sources.values(), key=lambda item: (item["name"]))


def get_source(db_path: Path, name: str) -> dict | None:
    matching = [episode for episode in signal_episode_rows(db_path) if episode["podcast_source"] == name]
    if not matching:
        return None
    topics = unique_values(
        topic.get("name")
        for episode in matching
        for topic in episode["topics"]
        if isinstance(topic, dict)
    )
    companies = unique_values(
        company.get("name")
        for episode in matching
        for company in episode["companies"]
        if isinstance(company, dict)
    )
    return {
        "name": name,
        "episode_count": len(matching),
        "topics": topics,
        "companies": companies,
        "episodes": matching,
    }
