from __future__ import annotations

import json
import sqlite3
from pathlib import Path

try:
    from analysis_store import EpisodeAnalysisStore
except ModuleNotFoundError:
    from .analysis_store import EpisodeAnalysisStore


def connect(db_path: Path) -> sqlite3.Connection:
    EpisodeAnalysisStore(db_path).initialize()
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def row_to_dict(row: sqlite3.Row | None) -> dict | None:
    return dict(row) if row else None


def list_reports(db_path: Path) -> list[dict]:
    with connect(db_path) as connection:
        rows = connection.execute(
            """
            SELECT id, report_type, status, period_start, period_end, generated_at,
                   email_subject, input_analysis_count, prompt_version, model,
                   cost_metadata_json, error_summary
            FROM synthesis_reports
            ORDER BY generated_at DESC, id DESC
            """
        ).fetchall()
    return [dict(row) for row in rows]


def latest_report(db_path: Path) -> dict | None:
    reports = list_reports(db_path)
    return reports[0] if reports else None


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


def get_report(db_path: Path, report_id: int) -> dict | None:
    with connect(db_path) as connection:
        row = connection.execute(
            """
            SELECT id, report_type, status, period_start, period_end, generated_at,
                   website_markdown, email_markdown, email_subject,
                   input_analysis_ids_json, input_analysis_count, prompt_version,
                   model, cost_metadata_json, error_summary, output_path
            FROM synthesis_reports
            WHERE id = ?
            """,
            (report_id,),
        ).fetchone()
    report = row_to_dict(row)
    if report:
        report["input_analysis_ids"] = json.loads(report["input_analysis_ids_json"] or "[]")
        report["cost_metadata"] = json.loads(report["cost_metadata_json"] or "{}")
    return report


def get_episode_analysis(db_path: Path, analysis_id: int) -> dict | None:
    with connect(db_path) as connection:
        row = connection.execute(
            """
            SELECT ea.id, ea.episode_key, e.podcast_source, e.title AS episode_title,
                   e.link AS episode_link, e.published_at, ea.analysis_text,
                   ea.analysis_created_at, ea.summary_source, ea.digest_date,
                   ea.prompt_version, ea.model, ea.digest_path, ea.cost_path,
                   ea.transcript_path, ea.transcription_error
            FROM episode_analyses ea
            JOIN episodes e ON e.episode_key = ea.episode_key
            WHERE ea.id = ?
            """,
            (analysis_id,),
        ).fetchone()
    return row_to_dict(row)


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
            ORDER BY ea.analysis_created_at DESC, ea.id DESC
            """
        ).fetchall()
    return [dict(row) for row in rows]


def mention_rows(db_path: Path, report_id: int | None = None, mention_type: str | None = None) -> list[dict]:
    clauses = []
    params: list[object] = []
    if report_id is not None:
        clauses.append("sr.report_id = ?")
        params.append(report_id)
    if mention_type:
        clauses.append("sr.mention_type = ?")
        params.append(mention_type)
    where = "WHERE " + " AND ".join(clauses) if clauses else ""
    with connect(db_path) as connection:
        rows = connection.execute(
            f"""
            SELECT sr.report_id, sr.mention_type, sr.mention_id,
                   sr.episode_analysis_id, sr.podcast_source, sr.episode_title,
                   sr.episode_link, sr.analysis_created_at, sr.evidence_snippet
            FROM source_references sr
            {where}
            ORDER BY sr.report_id DESC, sr.id
            """,
            params,
        ).fetchall()
    return [dict(row) for row in rows]


def report_mentions(db_path: Path, report_id: int) -> dict[str, list[dict]]:
    with connect(db_path) as connection:
        topics = [
            dict(row)
            for row in connection.execute(
                """
                SELECT id, canonical_topic AS canonical_name, display_name,
                       source_count, episode_count, importance_rank, summary
                FROM topic_mentions
                WHERE report_id = ?
                ORDER BY source_count DESC, episode_count DESC, importance_rank, display_name
                """,
                (report_id,),
            ).fetchall()
        ]
        companies = []
        for row in connection.execute(
            """
            SELECT id, canonical_company AS canonical_name, display_name, aliases_json,
                   source_count, episode_count, importance_rank, summary
            FROM company_mentions
            WHERE report_id = ?
            ORDER BY source_count DESC, episode_count DESC, importance_rank, display_name
            """,
            (report_id,),
        ).fetchall():
            item = dict(row)
            item["aliases"] = json.loads(item["aliases_json"] or "[]")
            companies.append(item)
    refs = mention_rows(db_path, report_id=report_id)
    for item in topics:
        item["source_references"] = [
            ref for ref in refs if ref["mention_type"] == "topic" and ref["mention_id"] == item["id"]
        ]
    for item in companies:
        item["source_references"] = [
            ref for ref in refs if ref["mention_type"] == "company" and ref["mention_id"] == item["id"]
        ]
    return {"topics": topics, "companies": companies}


def list_companies(db_path: Path) -> list[dict]:
    with connect(db_path) as connection:
        rows = connection.execute(
            """
            SELECT canonical_company AS name,
                   MAX(display_name) AS display_name,
                   MAX(aliases_json) AS aliases_json,
                   COUNT(DISTINCT report_id) AS report_count,
                   SUM(source_count) AS source_count,
                   SUM(episode_count) AS episode_count
            FROM company_mentions
            GROUP BY canonical_company
            ORDER BY source_count DESC, episode_count DESC, name
            """
        ).fetchall()
    companies = []
    for row in rows:
        item = dict(row)
        item["aliases"] = json.loads(item["aliases_json"] or "[]")
        companies.append(item)
    return companies


def get_company(db_path: Path, name: str) -> dict | None:
    companies = [item for item in list_companies(db_path) if item["name"] == name]
    if not companies:
        return None
    item = companies[0]
    with connect(db_path) as connection:
        mentions = [
            dict(row)
            for row in connection.execute(
                """
                SELECT cm.id, cm.report_id, cm.summary, cm.source_count,
                       cm.episode_count, sr.generated_at, sr.email_subject
                FROM company_mentions cm
                JOIN synthesis_reports sr ON sr.id = cm.report_id
                WHERE cm.canonical_company = ?
                ORDER BY sr.generated_at DESC
                """,
                (name,),
            ).fetchall()
        ]
    item["mentions"] = mentions
    item["source_references"] = [
        ref for ref in mention_rows(db_path, mention_type="company") if ref_for_mentions(ref, mentions)
    ]
    return item


def list_topics(db_path: Path) -> list[dict]:
    with connect(db_path) as connection:
        rows = connection.execute(
            """
            SELECT canonical_topic AS name,
                   MAX(display_name) AS display_name,
                   COUNT(DISTINCT report_id) AS report_count,
                   SUM(source_count) AS source_count,
                   SUM(episode_count) AS episode_count
            FROM topic_mentions
            GROUP BY canonical_topic
            ORDER BY source_count DESC, episode_count DESC, name
            """
        ).fetchall()
    return [dict(row) for row in rows]


def get_topic(db_path: Path, name: str) -> dict | None:
    topics = [item for item in list_topics(db_path) if item["name"] == name]
    if not topics:
        return None
    item = topics[0]
    with connect(db_path) as connection:
        mentions = [
            dict(row)
            for row in connection.execute(
                """
                SELECT tm.id, tm.report_id, tm.summary, tm.source_count,
                       tm.episode_count, sr.generated_at, sr.email_subject
                FROM topic_mentions tm
                JOIN synthesis_reports sr ON sr.id = tm.report_id
                WHERE tm.canonical_topic = ?
                ORDER BY sr.generated_at DESC
                """,
                (name,),
            ).fetchall()
        ]
    item["mentions"] = mentions
    item["source_references"] = [
        ref for ref in mention_rows(db_path, mention_type="topic") if ref_for_mentions(ref, mentions)
    ]
    return item


def ref_for_mentions(ref: dict, mentions: list[dict]) -> bool:
    mention_keys = {(mention["report_id"], mention["id"]) for mention in mentions}
    return (ref["report_id"], ref["mention_id"]) in mention_keys
