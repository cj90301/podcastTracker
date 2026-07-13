import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from analysis_store import (
    DailyDigestRecord,
    EpisodeAnalysisRecord,
    EpisodeAnalysisStore,
    MentionRecord,
    MentionSourceRecord,
    SynthesisReportRecord,
)
from podcast_models import Episode
from web_app import create_app


RADAR_METADATA = {
    "kol_radar_signals": {
        "schema_version": 1,
        "topics": [
            {
                "name": "AI Server",
                "stance": "bullish",
                "stance_label": "偏多",
                "thesis": "AI server demand remains strong",
                "risks": ["supply chain bottleneck"],
                "companies": ["台積電"],
                "industries": ["半導體"],
                "macro_keywords": ["利率"],
                "evidence": "AI server demand remains strong with 台積電 support",
            }
        ],
        "companies": [
            {
                "name": "台積電",
                "topic": "AI Server",
                "context": "TSMC benefits from AI server demand",
            }
        ],
        "industries": ["半導體"],
        "macro_keywords": ["利率"],
    }
}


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
            metadata=RADAR_METADATA,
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
    return report_id


def seed_daily_digest(db_path: Path, *, empty: bool = False) -> int:
    store = EpisodeAnalysisStore(db_path)
    analysis_ids = []
    if not empty:
        analysis_ids.append(
            store.save_episode_analysis(
                EpisodeAnalysisRecord(
                    episode=sample_episode(),
                    analysis_text="# Episode Analysis\n\nAI server demand should stay on episode page only",
                    analysis_created_at=datetime.fromisoformat("2026-06-18T09:00:00+08:00"),
                    summary_source="transcript",
                    digest_date="2026-06-18",
                    prompt_version="episode-v1",
                    model="gpt-episode",
                )
            )
        )
    return store.save_daily_digest(
        DailyDigestRecord(
            digest_date="2026-06-18",
            generated_at=datetime.fromisoformat("2026-06-18T10:00:00+08:00"),
            digest_markdown=(
                "# Podcast 財經摘要 - 2026-06-18\n\n"
                "## KOL 共識雷達\n\n"
                "今日共識題材：AI 伺服器\n\n"
                "## 成功摘要\n\n"
                "### Feed A - Episode A\n\n"
                "AI server demand should stay on episode page only\n\n"
                "## 原始集數連結\n\n"
                "- Feed A - Episode A: https://example.test/guid-a\n\n"
                "## 已檢查 Podcast Sources\n\n"
                "- Feed A\n"
            ),
            checked_sources=["Feed A", "Feed B"],
            no_new_sources=["Feed B"],
            errors=[{"source": "Bad Feed", "episode": "", "stage": "rss", "reason": "RSS exploded"}],
            episode_analysis_ids=analysis_ids,
            output_path=Path("data/digests/2026-06-18.txt"),
            cost_path=Path("data/costs/2026-06-18.json"),
            cost_metadata={"episodes_summarized": len(analysis_ids)},
            email_subject="[Podcast] KOL 共識雷達 2026-06-18",
            email_status="delivered",
            emailed_at=datetime.fromisoformat("2026-06-18T10:05:00+08:00"),
        )
    )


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
    digests = client_for(tmp_path / "podcast_tracker.db").get("/daily-digests")

    assert response.status_code == 200
    assert "尚無綜整報告" in response.text
    assert "歷史報告" in response.text
    assert "歷史分析結果" in response.text
    assert "尚無分析結果" in analyses.text
    assert digests.status_code == 200
    assert "尚無每日 Digest" in digests.text


def test_daily_digest_pages_show_digest_and_episode_links_without_analysis_body(tmp_path):
    db_path = tmp_path / "podcast_tracker.db"
    digest_id = seed_daily_digest(db_path)
    client = client_for(db_path)

    listing = client.get("/daily-digests")
    detail = client.get(f"/daily-digests/{digest_id}")

    assert listing.status_code == 200
    assert "[Podcast] KOL 共識雷達 2026-06-18" in listing.text
    assert "/daily-digests/" in listing.text
    assert "1 集分析" in listing.text
    assert detail.status_code == 200
    assert "今日共識題材：AI 伺服器" in detail.text
    assert "Episode A" in detail.text
    assert "/episodes/1" in detail.text
    assert "Feed A" in detail.text
    assert "Feed B" in detail.text
    assert "RSS exploded" in detail.text
    assert "AI server demand should stay on episode page only" not in detail.text
    assert "成功摘要" not in detail.text


def test_daily_digest_detail_handles_empty_day_and_404(tmp_path):
    db_path = tmp_path / "podcast_tracker.db"
    digest_id = seed_daily_digest(db_path, empty=True)
    client = client_for(db_path)

    detail = client.get(f"/daily-digests/{digest_id}")
    missing = client.get("/daily-digests/999")

    assert detail.status_code == 200
    assert "這天沒有成功產生新的 Episode Analysis。" in detail.text
    assert "0</dd>" in detail.text
    assert missing.status_code == 404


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
    sources = client.get("/sources")
    source = client.get("/sources/Feed%20A")

    assert "週一 Podcast 綜整" in home.text
    assert "Podcast Sources" in home.text
    assert "Episode A" in analyses.text
    assert "/episodes/1" in analyses.text
    assert "Feed A" in analyses.text
    assert "completed" in report.text
    assert "gpt-synthesis" in report.text
    assert "Source References" in report.text
    assert "台積電" in report.text
    assert "AI server demand" in episode.text
    assert "2026/06/18 09:00:00" in episode.text
    assert "2026-06-18T09:00:00+08:00" not in episode.text
    assert "episode-v1" in episode.text
    assert "題材 Signals" in episode.text
    assert "公司 Signals" in episode.text
    assert "TSMC" in company.text
    assert "Episode A" in company.text
    assert "AI Server" in company.text
    assert "TSMC benefits from AI server demand" in company.text
    assert "AI Server" in topic.text
    assert "Episode A" in topic.text
    assert "偏多" in topic.text
    assert "半導體" in topic.text
    assert "利率" in topic.text
    assert sources.status_code == 200
    assert "Feed A" in sources.text
    assert source.status_code == 200
    assert "AI Server" in source.text
    assert "台積電" in source.text


def test_analysis_pages_only_show_latest_successful_transcript_and_history_shows_fallback(tmp_path):
    db_path = tmp_path / "podcast_tracker.db"
    store = EpisodeAnalysisStore(db_path)
    episode = sample_episode()
    fallback_id = store.save_episode_analysis(
        EpisodeAnalysisRecord(
            episode=episode,
            analysis_text="RSS fallback body",
            analysis_created_at=datetime.fromisoformat("2026-06-18T08:00:00+08:00"),
            summary_source="description_fallback",
            digest_date="2026-06-18",
            transcription_error="timeout",
        )
    )
    older_id = store.save_episode_analysis(
        EpisodeAnalysisRecord(
            episode=episode,
            analysis_text="older transcript body",
            analysis_created_at=datetime.fromisoformat("2026-06-18T09:00:00+08:00"),
            summary_source="transcript",
            digest_date="2026-06-18",
        )
    )
    latest_id = store.save_episode_analysis(
        EpisodeAnalysisRecord(
            episode=episode,
            analysis_text="latest transcript body",
            analysis_created_at=datetime.fromisoformat("2026-06-18T10:00:00+08:00"),
            summary_source="transcript",
            digest_date="2026-06-18",
        )
    )
    client = client_for(db_path)

    listing = client.get("/analyses")
    history = client.get("/transcription-history")

    assert f'/episodes/{latest_id}' in listing.text
    assert f'/episodes/{older_id}' not in listing.text
    assert client.get(f"/episodes/{fallback_id}").status_code == 404
    assert client.get(f"/episodes/{older_id}").status_code == 200
    assert "RSS fallback body" not in history.text
    assert "description_fallback" in history.text
    assert "timeout" in history.text
    assert f"Analysis #{latest_id}" in history.text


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
