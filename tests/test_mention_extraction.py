from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from mention_extraction import build_common_mentions


def test_company_aliases_normalize_before_threshold():
    payload = {
        "companies": [
            {
                "name": "TSMC",
                "importance_rank": 2,
                "summary": "AI demand",
                "source_references": [{"episode_analysis_id": 1, "evidence_snippet": "TSMC"}],
            },
            {
                "name": "2330",
                "importance_rank": 1,
                "summary": "CoWoS demand",
                "source_references": [{"episode_analysis_id": 2, "evidence_snippet": "2330"}],
            },
        ]
    }
    analysis_lookup = {
        1: {"podcast_source": "Feed A", "episode_title": "Episode A", "episode_link": "https://a.test", "analysis_created_at": "2026-06-18T09:00:00+08:00"},
        2: {"podcast_source": "Feed B", "episode_title": "Episode B", "episode_link": "https://b.test", "analysis_created_at": "2026-06-18T10:00:00+08:00"},
    }

    mentions = build_common_mentions(payload, analysis_lookup=analysis_lookup)

    assert len(mentions.companies) == 1
    company = mentions.companies[0]
    assert company.canonical_name == "台積電"
    assert company.aliases == ["2330", "TSMC"]
    assert company.source_count == 2
    assert company.episode_count == 2
    assert [ref.episode_analysis_id for ref in company.source_references] == [1, 2]


def test_threshold_uses_episode_count_but_keeps_source_count_distinct():
    payload = {
        "topics": [
            {
                "name": "AI Server",
                "importance_rank": 1,
                "summary": "supply chain",
                "source_references": [
                    {"episode_analysis_id": 1, "evidence_snippet": "AI server"},
                    {"episode_analysis_id": 2, "evidence_snippet": "AI rack"},
                ],
            }
        ],
        "companies": [
            {
                "name": "鴻海",
                "importance_rank": 1,
                "summary": "AI server assembly",
                "source_references": [{"episode_analysis_id": 3, "evidence_snippet": "Foxconn"}],
            }
        ],
    }
    analysis_lookup = {
        1: {"podcast_source": "Feed A", "episode_title": "Episode A1", "episode_link": "https://a1.test", "analysis_created_at": "2026-06-18T09:00:00+08:00"},
        2: {"podcast_source": "Feed A", "episode_title": "Episode A2", "episode_link": "https://a2.test", "analysis_created_at": "2026-06-19T09:00:00+08:00"},
        3: {"podcast_source": "Feed B", "episode_title": "Episode B1", "episode_link": "https://b1.test", "analysis_created_at": "2026-06-19T10:00:00+08:00"},
    }

    mentions = build_common_mentions(payload, analysis_lookup=analysis_lookup)

    assert len(mentions.topics) == 1
    assert mentions.topics[0].source_count == 1
    assert mentions.topics[0].episode_count == 2
    assert mentions.companies == []


def test_mentions_sort_by_source_count_episode_count_then_importance():
    payload = {
        "topics": [
            {
                "name": "Lower Importance",
                "importance_rank": 5,
                "source_references": [
                    {"episode_analysis_id": 1},
                    {"episode_analysis_id": 2},
                    {"episode_analysis_id": 3},
                ],
            },
            {
                "name": "Cross Source",
                "importance_rank": 9,
                "source_references": [
                    {"episode_analysis_id": 1},
                    {"episode_analysis_id": 4},
                ],
            },
            {
                "name": "Higher Importance",
                "importance_rank": 1,
                "source_references": [
                    {"episode_analysis_id": 1},
                    {"episode_analysis_id": 2},
                    {"episode_analysis_id": 5},
                ],
            },
        ]
    }
    analysis_lookup = {
        1: {"podcast_source": "Feed A", "episode_title": "A1", "episode_link": "", "analysis_created_at": "2026-06-18T09:00:00+08:00"},
        2: {"podcast_source": "Feed A", "episode_title": "A2", "episode_link": "", "analysis_created_at": "2026-06-19T09:00:00+08:00"},
        3: {"podcast_source": "Feed A", "episode_title": "A3", "episode_link": "", "analysis_created_at": "2026-06-20T09:00:00+08:00"},
        4: {"podcast_source": "Feed B", "episode_title": "B1", "episode_link": "", "analysis_created_at": "2026-06-20T10:00:00+08:00"},
        5: {"podcast_source": "Feed A", "episode_title": "A4", "episode_link": "", "analysis_created_at": "2026-06-20T11:00:00+08:00"},
    }

    mentions = build_common_mentions(payload, analysis_lookup=analysis_lookup)

    assert [topic.canonical_name for topic in mentions.topics] == [
        "Cross Source",
        "Higher Importance",
        "Lower Importance",
    ]
