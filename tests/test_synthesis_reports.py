from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from analysis_store import EpisodeAnalysisRecord, EpisodeAnalysisStore
from podcast_models import Episode
from synthesis_periods import scheduled_synthesis_report_period
from synthesis_reports import (
    build_topic_heat_stats,
    format_topic_heat_consensus_section,
    format_episode_analyses,
    generate_scheduled_synthesis_report,
    parse_mentions_json,
)


def sample_episode(source: str, title: str, guid: str) -> Episode:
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


def seed_analysis(store: EpisodeAnalysisStore, source: str, title: str, guid: str, text: str) -> None:
    store.save_episode_analysis(
        EpisodeAnalysisRecord(
            episode=sample_episode(source, title, guid),
            analysis_text=text,
            analysis_created_at=datetime.fromisoformat("2026-06-18T09:00:00+08:00"),
            summary_source="transcript",
            digest_date="2026-06-18",
        )
    )


def test_format_episode_analyses_includes_structured_kol_radar_signals(tmp_path):
    store = EpisodeAnalysisStore(tmp_path / "podcast_tracker.db")
    store.save_episode_analysis(
        EpisodeAnalysisRecord(
            episode=sample_episode("Feed A", "Episode A", "guid-a"),
            analysis_text="AI server supply chain",
            analysis_created_at=datetime.fromisoformat("2026-06-18T09:00:00+08:00"),
            summary_source="transcript",
            digest_date="2026-06-18",
            metadata={
                "kol_radar_signals": {
                    "schema_version": 1,
                    "topics": [
                        {
                            "name": "AI 伺服器",
                            "stance": "bullish",
                            "stance_label": "偏多",
                            "thesis": "AI rack 拉貨明確",
                            "risks": ["估值偏高"],
                            "companies": ["台積電"],
                            "industries": ["半導體"],
                            "macro_keywords": ["降息"],
                        }
                    ],
                    "companies": [{"name": "台積電", "topic": "AI 伺服器", "context": "CoWoS"}],
                    "industries": ["半導體"],
                    "macro_keywords": ["降息"],
                }
            },
        )
    )

    analyses = store.list_episode_analyses(
        period_start=datetime.fromisoformat("2026-06-18T00:00:00+08:00"),
        period_end=datetime.fromisoformat("2026-06-21T23:59:59+08:00"),
        generated_at=datetime.fromisoformat("2026-06-22T08:00:00+08:00"),
    )

    formatted = format_episode_analyses(analyses)

    assert "Analysis Created At: 2026/06/18 09:00:00" in formatted
    assert "Structured KOL Radar Signals:" in formatted
    assert "AI 伺服器 | stance=bullish (偏多)" in formatted
    assert "companies=台積電" in formatted
    assert "Industries: 半導體" in formatted
    assert "Macro Keywords: 降息" in formatted


def seed_signal_analysis(
    store: EpisodeAnalysisStore,
    source: str,
    title: str,
    guid: str,
    *,
    topic: str,
    stance: str,
    company: str,
    industry: str = "半導體",
    macro: str = "降息",
    thesis: str = "AI demand is improving",
) -> None:
    store.save_episode_analysis(
        EpisodeAnalysisRecord(
            episode=sample_episode(source, title, guid),
            analysis_text=f"{topic} {company} {thesis}",
            analysis_created_at=datetime.fromisoformat("2026-06-18T09:00:00+08:00"),
            summary_source="transcript",
            digest_date="2026-06-18",
            metadata={
                "kol_radar_signals": {
                    "schema_version": 1,
                    "topics": [
                        {
                            "name": topic,
                            "stance": stance,
                            "stance_label": {"bullish": "偏多", "bearish": "偏空", "neutral": "中性"}[stance],
                            "thesis": thesis,
                            "risks": ["valuation risk"],
                            "companies": [company],
                            "industries": [industry],
                            "macro_keywords": [macro],
                            "evidence": f"{source} mentioned {topic}",
                        }
                    ],
                    "companies": [{"name": company, "topic": topic, "context": thesis}],
                    "industries": [industry],
                    "macro_keywords": [macro],
                }
            },
        )
    )


def test_generate_scheduled_synthesis_report_stores_completed_report(tmp_path):
    store = EpisodeAnalysisStore(tmp_path / "podcast_tracker.db")
    seed_analysis(store, "Feed A", "Episode A", "guid-a", "AI server supply chain")
    seed_analysis(store, "Feed B", "Episode B", "guid-b", "AI server demand")
    period = scheduled_synthesis_report_period(datetime.fromisoformat("2026-06-22T08:00:00+08:00"), ZoneInfo("Asia/Taipei"))
    captured = {}

    def fake_chat(client, model, messages, temperature=0.2, cost_tracker=None):
        captured["messages"] = messages
        return "# 週一綜整\n\n## 共同題材\nAI server"

    result = generate_scheduled_synthesis_report(
        client=object(),
        store=store,
        period=period,
        output_dir=tmp_path / "synthesis_reports",
        prompts={
            "scheduled_synthesis_system_prompt": "system prompt",
            "scheduled_synthesis_report_prompt": (
                "Report {report_type} {period_start} {period_end} {generated_at} "
                "{report_title}\n{episode_analyses}"
            ),
        },
        chat=fake_chat,
        model="gpt-test",
    )

    reports = store.list_synthesis_reports()

    assert result.status == "completed"
    assert result.report_id == reports[0].id
    assert result.output_path.exists()
    assert reports[0].status == "completed"
    assert reports[0].website_markdown.startswith("# 週一綜整\n\n## 題材熱度與共識雷達")
    assert "## 共同題材\nAI server" in reports[0].website_markdown
    assert reports[0].email_markdown == reports[0].website_markdown
    assert reports[0].email_subject == "週一 Podcast 綜整 2026-06-18 至 2026-06-21"
    assert reports[0].input_analysis_count == 2
    assert reports[0].input_analysis_ids == [1, 2]
    assert reports[0].prompt_version == "scheduled_synthesis_report_prompt"
    assert reports[0].model == "gpt-test"
    assert "Feed A" in captured["messages"][1]["content"]
    assert "AI server supply chain" in captured["messages"][1]["content"]


def test_topic_heat_consensus_uses_two_episode_threshold_and_source_references(tmp_path):
    store = EpisodeAnalysisStore(tmp_path / "podcast_tracker.db")
    seed_signal_analysis(
        store,
        "Feed A",
        "Episode A",
        "guid-a",
        topic="AI 伺服器",
        stance="bullish",
        company="台積電",
        thesis="AI rack demand is strong",
    )
    seed_signal_analysis(
        store,
        "Feed B",
        "Episode B",
        "guid-b",
        topic="AI 伺服器",
        stance="bearish",
        company="台積電",
        macro="CPI",
        thesis="Near-term valuation is stretched",
    )
    seed_signal_analysis(
        store,
        "Feed C",
        "Episode C",
        "guid-c",
        topic="量子運算",
        stance="neutral",
        company="IonQ",
    )
    analyses = store.list_episode_analyses(
        period_start=datetime.fromisoformat("2026-06-18T00:00:00+08:00"),
        period_end=datetime.fromisoformat("2026-06-21T23:59:59+08:00"),
        generated_at=datetime.fromisoformat("2026-06-22T08:00:00+08:00"),
    )

    markdown = format_topic_heat_consensus_section(analyses)

    assert "#### AI 伺服器" in markdown
    assert "heat: medium (2 集 / 2 source)" in markdown
    assert "consensus_level: mixed" in markdown
    assert "stance_distribution: bullish 1 / bearish 1 / neutral 0" in markdown
    assert "related_companies: 台積電" in markdown
    assert "macro_keywords: CPI, 降息" in markdown
    assert "Podcast Source: Feed A" in markdown
    assert "Episode Link: https://example.test/guid-b" in markdown
    assert "- 量子運算: 1 集 / 1 source; bullish 0 / bearish 0 / neutral 1" in markdown


def test_topic_heat_stats_aggregate_stances_and_threshold_candidates(tmp_path):
    store = EpisodeAnalysisStore(tmp_path / "podcast_tracker.db")
    seed_signal_analysis(
        store,
        "Feed A",
        "Episode A",
        "guid-a",
        topic="AI 伺服器",
        stance="bullish",
        company="台積電",
    )
    seed_signal_analysis(
        store,
        "Feed B",
        "Episode B",
        "guid-b",
        topic="AI 伺服器",
        stance="bullish",
        company="台積電",
    )
    analyses = store.list_episode_analyses(
        period_start=datetime.fromisoformat("2026-06-18T00:00:00+08:00"),
        period_end=datetime.fromisoformat("2026-06-21T23:59:59+08:00"),
        generated_at=datetime.fromisoformat("2026-06-22T08:00:00+08:00"),
    )

    stats = build_topic_heat_stats(analyses)

    assert stats[0].name == "AI 伺服器"
    assert stats[0].episode_count == 2
    assert stats[0].source_count == 2
    assert stats[0].stance_counts == {"bullish": 2, "bearish": 0, "neutral": 0}
    assert [reference.episode_title for reference in stats[0].source_references] == ["Episode A", "Episode B"]


def test_generate_completed_synthesis_report_persists_mentions(tmp_path):
    store = EpisodeAnalysisStore(tmp_path / "podcast_tracker.db")
    seed_analysis(store, "Feed A", "Episode A", "guid-a", "TSMC AI server")
    seed_analysis(store, "Feed B", "Episode B", "guid-b", "2330 CoWoS")
    period = scheduled_synthesis_report_period(datetime.fromisoformat("2026-06-22T08:00:00+08:00"), ZoneInfo("Asia/Taipei"))

    result = generate_scheduled_synthesis_report(
        client=object(),
        store=store,
        period=period,
        output_dir=tmp_path / "synthesis_reports",
        prompts={
            "scheduled_synthesis_system_prompt": "system prompt",
            "scheduled_synthesis_report_prompt": "{episode_analyses}",
        },
        chat=lambda *args, **kwargs: "# report",
        model="gpt-test",
        mention_payload={
            "companies": [
                {
                    "name": "TSMC",
                    "importance_rank": 2,
                    "summary": "AI demand",
                    "source_references": [{"episode_analysis_id": 1, "evidence_snippet": "TSMC AI server"}],
                },
                {
                    "name": "2330",
                    "importance_rank": 1,
                    "summary": "CoWoS demand",
                    "source_references": [{"episode_analysis_id": 2, "evidence_snippet": "2330 CoWoS"}],
                },
            ]
        },
    )

    mentions = store.list_mentions(report_id=result.report_id)

    assert mentions["topics"] == []
    assert len(mentions["companies"]) == 1
    assert mentions["companies"][0].canonical_name == "台積電"
    assert mentions["companies"][0].source_count == 2
    assert [ref.episode_title for ref in mentions["companies"][0].source_references] == ["Episode A", "Episode B"]


def test_generate_synthesis_report_persists_signal_mentions_without_extractor(tmp_path):
    store = EpisodeAnalysisStore(tmp_path / "podcast_tracker.db")
    seed_signal_analysis(
        store,
        "Feed A",
        "Episode A",
        "guid-a",
        topic="AI 伺服器",
        stance="bullish",
        company="台積電",
    )
    seed_signal_analysis(
        store,
        "Feed B",
        "Episode B",
        "guid-b",
        topic="AI 伺服器",
        stance="bearish",
        company="台積電",
    )
    seed_signal_analysis(
        store,
        "Feed C",
        "Episode C",
        "guid-c",
        topic="量子運算",
        stance="neutral",
        company="IonQ",
    )
    period = scheduled_synthesis_report_period(datetime.fromisoformat("2026-06-22T08:00:00+08:00"), ZoneInfo("Asia/Taipei"))

    result = generate_scheduled_synthesis_report(
        client=object(),
        store=store,
        period=period,
        output_dir=tmp_path / "synthesis_reports",
        prompts={
            "scheduled_synthesis_system_prompt": "system prompt",
            "scheduled_synthesis_report_prompt": "{episode_analyses}",
        },
        chat=lambda *args, **kwargs: "# report",
        model="gpt-test",
    )

    mentions = store.list_mentions(report_id=result.report_id)

    assert [topic.display_name for topic in mentions["topics"]] == ["AI 伺服器"]
    assert mentions["topics"][0].episode_count == 2
    assert [company.display_name for company in mentions["companies"]] == ["台積電"]
    assert mentions["companies"][0].source_count == 2
    assert [ref.episode_title for ref in mentions["topics"][0].source_references] == ["Episode A", "Episode B"]


def test_generate_scheduled_synthesis_report_stores_empty_report_without_model_call(tmp_path):
    store = EpisodeAnalysisStore(tmp_path / "podcast_tracker.db")
    period = scheduled_synthesis_report_period(datetime.fromisoformat("2026-06-22T08:00:00+08:00"), ZoneInfo("Asia/Taipei"))

    def fail_if_called(*args, **kwargs):
        raise AssertionError("empty synthesis report should not call the model")

    result = generate_scheduled_synthesis_report(
        client=object(),
        store=store,
        period=period,
        output_dir=tmp_path / "synthesis_reports",
        prompts={
            "scheduled_synthesis_system_prompt": "system prompt",
            "scheduled_synthesis_report_prompt": "{episode_analyses}",
        },
        chat=fail_if_called,
        model="gpt-test",
    )

    reports = store.list_synthesis_reports()

    assert result.status == "empty"
    assert result.input_analysis_count == 0
    assert reports[0].status == "empty"
    assert reports[0].input_analysis_ids == []
    assert reports[0].input_analysis_count == 0
    assert reports[0].model is None
    assert "沒有可綜整的逐集分析" in reports[0].website_markdown
    assert result.output_path.read_text(encoding="utf-8") == reports[0].website_markdown


def test_generate_scheduled_synthesis_report_stores_failed_report_on_model_error(tmp_path):
    store = EpisodeAnalysisStore(tmp_path / "podcast_tracker.db")
    seed_analysis(store, "Feed A", "Episode A", "guid-a", "AI server supply chain")
    seed_analysis(store, "Feed B", "Episode B", "guid-b", "AI server demand")
    period = scheduled_synthesis_report_period(datetime.fromisoformat("2026-06-22T08:00:00+08:00"), ZoneInfo("Asia/Taipei"))

    def failing_chat(*args, **kwargs):
        raise RuntimeError("model exploded")

    result = generate_scheduled_synthesis_report(
        client=object(),
        store=store,
        period=period,
        output_dir=tmp_path / "synthesis_reports",
        prompts={
            "scheduled_synthesis_system_prompt": "system prompt",
            "scheduled_synthesis_report_prompt": "{episode_analyses}",
        },
        chat=failing_chat,
        model="gpt-test",
    )

    reports = store.list_synthesis_reports()

    assert result.status == "failed"
    assert result.input_analysis_count == 2
    assert reports[0].status == "failed"
    assert reports[0].input_analysis_ids == [1, 2]
    assert reports[0].input_analysis_count == 2
    assert reports[0].model == "gpt-test"
    assert reports[0].error_summary == "model exploded"
    assert "綜整失敗" in reports[0].website_markdown
    assert "input_analysis_count: 2" in reports[0].website_markdown
    assert result.output_path.read_text(encoding="utf-8") == reports[0].website_markdown
    assert store.list_mentions(report_id=result.report_id) == {"topics": [], "companies": []}


def test_parse_mentions_json_accepts_fenced_json():
    payload = parse_mentions_json(
        """```json
{"topics": [], "companies": [{"name": "TSMC", "source_references": []}]}
```"""
    )

    assert payload["companies"][0]["name"] == "TSMC"
