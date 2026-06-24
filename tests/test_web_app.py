import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from analysis_store import (
    EpisodeAnalysisRecord,
    EpisodeAnalysisStore,
    MentionRecord,
    MentionSourceRecord,
    SynthesisReportRecord,
)
from podcast_models import Episode
from web_app import create_app


def client_for(db_path: Path):
    from fastapi.testclient import TestClient

    return TestClient(create_app(db_path=db_path))


def sample_episode(source: str = "Feed A", title: str = "Episode A", guid: str = "guid-a") -> Episode:
    return Episode(
        source_name=source,
        title=title,
        guid=guid,
        link=f"https://example.test/{guid}",
        pub_dt=datetime.fromisoformat("2026-06-18T08:00:00+08:00"),
        description="episode description",
        audio_url=None,
        duration_seconds=None,
    )


def seed_completed_report(db_path: Path) -> int:
    store = EpisodeAnalysisStore(db_path)
    store.save_episode_analysis(
        EpisodeAnalysisRecord(
            episode=sample_episode(),
            analysis_text="# 單集分析\n\nAI server demand",
            analysis_created_at=datetime.fromisoformat("2026-06-18T09:00:00+08:00"),
            summary_source="transcript",
            digest_date="2026-06-18",
            prompt_version="episode-v1",
            model="gpt-episode",
            cost_path=Path("data/costs/2026-06-18.json"),
        )
    )
    report_id = store.save_synthesis_report(
        SynthesisReportRecord(
            report_type="monday",
            status="completed",
            period_start=datetime.fromisoformat("2026-06-18T00:00:00+08:00"),
            period_end=datetime.fromisoformat("2026-06-21T23:59:59+08:00"),
            generated_at=datetime.fromisoformat("2026-06-22T08:00:00+08:00"),
            website_markdown="# 週一綜整\n\n## 共同公司\n\n台積電",
            email_markdown="週一綜整 email",
            email_subject="週一 Podcast 綜整",
            input_analysis_ids=[1],
            input_analysis_count=1,
            prompt_version="scheduled_synthesis_report_prompt",
            model="gpt-synthesis",
            cost_metadata={"total_estimated_usd": 0.0123},
        )
    )
    store.save_mentions(
        report_id=report_id,
        topics=[
            MentionRecord(
                canonical_name="AI Server",
                display_name="AI Server",
                aliases=[],
                source_count=1,
                episode_count=1,
                importance_rank=1,
                summary="AI server topic",
                source_references=[
                    MentionSourceRecord(
                        episode_analysis_id=1,
                        podcast_source="Feed A",
                        episode_title="Episode A",
                        episode_link="https://example.test/guid-a",
                        analysis_created_at="2026-06-18T09:00:00+08:00",
                        evidence_snippet="AI server demand",
                    )
                ],
            )
        ],
        companies=[
            MentionRecord(
                canonical_name="台積電",
                display_name="台積電",
                aliases=["2330", "TSMC"],
                source_count=1,
                episode_count=1,
                importance_rank=1,
                summary="AI demand",
                source_references=[
                    MentionSourceRecord(
                        episode_analysis_id=1,
                        podcast_source="Feed A",
                        episode_title="Episode A",
                        episode_link="https://example.test/guid-a",
                        analysis_created_at="2026-06-18T09:00:00+08:00",
                        evidence_snippet="TSMC AI demand",
                    )
                ],
            )
        ],
    )
    store.update_synthesis_email_delivery(
        report_id,
        status="delivered",
        emailed_at=datetime.fromisoformat("2026-06-22T08:01:00+08:00"),
    )
    return report_id


def seed_report(db_path: Path, status: str, markdown: str, error_summary: str | None = None) -> int:
    store = EpisodeAnalysisStore(db_path)
    return store.save_synthesis_report(
        SynthesisReportRecord(
            report_type="thursday",
            status=status,
            period_start=datetime.fromisoformat("2026-06-22T00:00:00+08:00"),
            period_end=datetime.fromisoformat("2026-06-24T23:59:59+08:00"),
            generated_at=datetime.fromisoformat("2026-06-25T08:00:00+08:00"),
            website_markdown=markdown,
            email_markdown=markdown,
            email_subject=f"{status} report",
            input_analysis_ids=[],
            input_analysis_count=0,
            error_summary=error_summary,
        )
    )


def test_home_page_handles_empty_database(tmp_path):
    response = client_for(tmp_path / "podcast_tracker.db").get("/")
    analyses = client_for(tmp_path / "podcast_tracker.db").get("/analyses")

    assert response.status_code == 200
    assert "尚無綜整報告" in response.text
    assert "歷史報告" in response.text
    assert "歷史分析結果" in response.text
    assert "尚無分析結果" in analyses.text


def test_seeded_report_episode_company_and_topic_pages(tmp_path):
    db_path = tmp_path / "podcast_tracker.db"
    report_id = seed_completed_report(db_path)
    client = client_for(db_path)

    home = client.get("/")
    analyses = client.get("/analyses")
    report = client.get(f"/reports/{report_id}")
    episode = client.get("/episodes/1")
    company = client.get("/companies/%E5%8F%B0%E7%A9%8D%E9%9B%BB")
    topic = client.get("/topics/AI%20Server")

    assert "週一 Podcast 綜整" in home.text
    assert "Episode A" in analyses.text
    assert "/episodes/1" in analyses.text
    assert "Feed A" in analyses.text
    assert "completed" in report.text
    assert "delivered" in report.text
    assert "gpt-synthesis" in report.text
    assert "台積電" in report.text
    assert "AI server demand" in episode.text
    assert "episode-v1" in episode.text
    assert "TSMC" in company.text
    assert "Episode A" in company.text
    assert "AI Server" in topic.text
    assert "Episode A" in topic.text


def test_report_pages_show_empty_and_failed_states(tmp_path):
    db_path = tmp_path / "podcast_tracker.db"
    empty_id = seed_report(db_path, "empty", "# Empty\n\n沒有可綜整資料")
    failed_id = seed_report(db_path, "failed", "# Failed\n\n綜整失敗", error_summary="model exploded")
    client = client_for(db_path)

    reports = client.get("/reports")
    empty = client.get(f"/reports/{empty_id}")
    failed = client.get(f"/reports/{failed_id}")

    assert "empty report" in reports.text
    assert "failed report" in reports.text
    assert "empty" in empty.text
    assert "沒有可綜整資料" in empty.text
    assert "failed" in failed.text
    assert "model exploded" in failed.text
