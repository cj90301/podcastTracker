from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from analysis_store import (
    EpisodeAnalysisStore,
    MentionRecord,
    MentionSourceRecord,
    StoredEpisodeAnalysis,
    SynthesisReportRecord,
)
from episode_signals import STANCE_BEARISH, STANCE_BULLISH, STANCE_NEUTRAL
from mention_extraction import CommonMention, build_common_mentions
from synthesis_periods import SynthesisReportPeriod


@dataclass(frozen=True)
class SynthesisGenerationResult:
    report_id: int
    status: str
    output_path: Path
    input_analysis_count: int
    email_subject: str
    email_markdown: str


@dataclass(frozen=True)
class SignalSourceReference:
    episode_analysis_id: int
    podcast_source: str
    episode_title: str
    episode_link: str
    analysis_created_at: str
    evidence_snippet: str


@dataclass(frozen=True)
class TopicHeatStat:
    name: str
    source_count: int
    episode_count: int
    stance_counts: dict[str, int]
    companies: list[str]
    industries: list[str]
    macro_keywords: list[str]
    theses: list[str]
    risks: list[str]
    source_references: list[SignalSourceReference]


@dataclass(frozen=True)
class CompanyHeatStat:
    name: str
    source_count: int
    episode_count: int
    topics: list[str]
    contexts: list[str]
    source_references: list[SignalSourceReference]


def generate_scheduled_synthesis_report(
    *,
    client,
    store: EpisodeAnalysisStore,
    period: SynthesisReportPeriod,
    output_dir: Path,
    prompts: dict[str, str],
    chat,
    model: str,
    cost_tracker=None,
    mention_payload: dict | None = None,
    mention_extractor=None,
) -> SynthesisGenerationResult:
    analyses = store.list_episode_analyses(
        period_start=period.period_start,
        period_end=period.period_end,
        generated_at=period.generated_at,
    )
    input_ids = [analysis.id for analysis in analyses]
    report_title = build_report_title(period)
    email_subject = build_email_subject(period)
    output_path = synthesis_output_path(output_dir, period)

    if not analyses:
        website_markdown = build_empty_markdown(period)
        return save_report_result(
            store=store,
            period=period,
            output_path=output_path,
            status="empty",
            website_markdown=website_markdown,
            email_markdown=website_markdown,
            email_subject=email_subject,
            input_analysis_ids=[],
            input_analysis_count=0,
        )

    prompt = prompts["scheduled_synthesis_report_prompt"].format(
        report_type=report_label(period.report_type),
        report_title=report_title,
        period_start=period.period_start.isoformat(),
        period_end=period.period_end.isoformat(),
        generated_at=period.generated_at.isoformat(),
        episode_analyses=format_episode_analyses(analyses),
        topic_heat_consensus=format_topic_heat_consensus_section(analyses),
    )
    try:
        website_markdown = chat(
            client,
            model,
            [
                {"role": "system", "content": prompts["scheduled_synthesis_system_prompt"]},
                {"role": "user", "content": prompt},
            ],
            temperature=0.2,
            cost_tracker=cost_tracker,
        ).strip()
    except Exception as exc:
        error_summary = str(exc)
        website_markdown = build_failed_markdown(period, input_count=len(input_ids), error_summary=error_summary)
        return save_report_result(
            store=store,
            period=period,
            output_path=output_path,
            status="failed",
            website_markdown=website_markdown,
            email_markdown=website_markdown,
            email_subject=email_subject,
            input_analysis_ids=input_ids,
            input_analysis_count=len(input_ids),
            prompt_version="scheduled_synthesis_report_prompt",
            model=model,
            cost_metadata=cost_tracker.summary() if cost_tracker else {},
            error_summary=error_summary,
        )
    payload = mention_payload
    if payload is None and mention_extractor is not None:
        payload = mention_extractor(analyses=analyses, website_markdown=website_markdown)

    topic_heat_consensus = format_topic_heat_consensus_section(analyses)
    website_markdown = insert_section_after_title(website_markdown, topic_heat_consensus)

    signal_payload = build_signal_mentions_payload(analyses)
    if payload is None:
        payload = signal_payload
    else:
        payload = merge_mentions_payloads(signal_payload, payload)
    topics: list[MentionRecord] = []
    companies: list[MentionRecord] = []
    if payload is not None:
        mentions = build_common_mentions(payload, analysis_lookup=analysis_lookup(analyses))
        topics = [to_store_mention(mention) for mention in mentions.topics]
        companies = [to_store_mention(mention) for mention in mentions.companies]
    return save_report_result(
        store=store,
        period=period,
        output_path=output_path,
        status="completed",
        website_markdown=website_markdown,
        email_markdown=website_markdown,
        email_subject=email_subject,
        input_analysis_ids=input_ids,
        input_analysis_count=len(input_ids),
        prompt_version="scheduled_synthesis_report_prompt",
        model=model,
        cost_metadata=cost_tracker.summary() if cost_tracker else {},
        topics=topics,
        companies=companies,
    )


def format_topic_heat_consensus_section(analyses: list[StoredEpisodeAnalysis]) -> str:
    topic_stats = build_topic_heat_stats(analyses)
    company_stats = build_company_heat_stats(analyses)
    common_topics = [stat for stat in topic_stats if stat.episode_count >= 2]
    common_companies = [stat for stat in company_stats if stat.episode_count >= 2]
    single_topics = [stat for stat in topic_stats if stat.episode_count == 1][:5]
    lines = [
        "## 題材熱度與共識雷達",
        "",
        f"- 分析集數: {len(analyses)}",
        f"- 共同題材: {len(common_topics)}",
        f"- 共同公司: {len(common_companies)}",
        "",
    ]

    if common_topics:
        lines.extend(["### 共同題材", ""])
        for stat in common_topics:
            lines.extend(format_topic_heat_stat(stat))
    else:
        lines.extend(["### 共同題材", "", "- 本期沒有達到 2 集門檻的共同題材。", ""])

    if common_companies:
        lines.extend(["### 共同公司", ""])
        for stat in common_companies:
            lines.extend(format_company_heat_stat(stat))
    else:
        lines.extend(["### 共同公司", "", "- 本期沒有達到 2 集門檻的共同公司。", ""])

    if single_topics:
        lines.extend(["### 單集但值得追蹤", ""])
        for stat in single_topics:
            lines.append(
                f"- {stat.name}: {stat.episode_count} 集 / {stat.source_count} source; "
                f"{format_stance_distribution(stat.stance_counts)}"
            )
    else:
        lines.extend(["### 單集但值得追蹤", "", "- 無"])

    return "\n".join(lines).rstrip()


def build_topic_heat_stats(analyses: list[StoredEpisodeAnalysis]) -> list[TopicHeatStat]:
    grouped: dict[str, dict] = {}
    for analysis in analyses:
        signals = analysis.metadata.get("kol_radar_signals") or {}
        for topic in signals.get("topics") or []:
            name = normalize_signal_name(topic.get("name"))
            if not name:
                continue
            group = grouped.setdefault(
                name,
                {
                    "sources": set(),
                    "episode_ids": set(),
                    "stances": Counter(),
                    "companies": set(),
                    "industries": set(),
                    "macro_keywords": set(),
                    "theses": [],
                    "risks": set(),
                    "source_references": [],
                },
            )
            group["sources"].add(analysis.podcast_source)
            group["episode_ids"].add(analysis.id)
            stance = normalize_stance(topic.get("stance"))
            group["stances"][stance] += 1
            group["companies"].update(unique_strings(topic.get("companies") or []))
            group["industries"].update(unique_strings(topic.get("industries") or []))
            group["macro_keywords"].update(unique_strings(topic.get("macro_keywords") or []))
            thesis = normalize_signal_name(topic.get("thesis"))
            if thesis:
                group["theses"].append(thesis)
            group["risks"].update(unique_strings(topic.get("risks") or []))
            group["source_references"].append(
                SignalSourceReference(
                    episode_analysis_id=analysis.id,
                    podcast_source=analysis.podcast_source,
                    episode_title=analysis.episode_title,
                    episode_link=analysis.episode_link,
                    analysis_created_at=analysis.analysis_created_at.isoformat(),
                    evidence_snippet=first_non_empty(
                        topic.get("evidence"),
                        topic.get("thesis"),
                        analysis.analysis_text.strip()[:160],
                    ),
                )
            )

    stats = [
        TopicHeatStat(
            name=name,
            source_count=len(group["sources"]),
            episode_count=len(group["episode_ids"]),
            stance_counts=stance_counts_dict(group["stances"]),
            companies=sorted(group["companies"]),
            industries=sorted(group["industries"]),
            macro_keywords=sorted(group["macro_keywords"]),
            theses=dedupe_preserve_order(group["theses"])[:5],
            risks=sorted(group["risks"]),
            source_references=dedupe_signal_references(group["source_references"]),
        )
        for name, group in grouped.items()
    ]
    return sorted(stats, key=lambda stat: (-stat.source_count, -stat.episode_count, stat.name))


def build_company_heat_stats(analyses: list[StoredEpisodeAnalysis]) -> list[CompanyHeatStat]:
    grouped: dict[str, dict] = {}
    for analysis in analyses:
        signals = analysis.metadata.get("kol_radar_signals") or {}
        for topic in signals.get("topics") or []:
            topic_name = normalize_signal_name(topic.get("name"))
            for company_name in unique_strings(topic.get("companies") or []):
                add_company_signal(
                    grouped,
                    analysis=analysis,
                    company_name=company_name,
                    topic_name=topic_name,
                    context=normalize_signal_name(topic.get("thesis")),
                )
        for company in signals.get("companies") or []:
            add_company_signal(
                grouped,
                analysis=analysis,
                company_name=company.get("name"),
                topic_name=normalize_signal_name(company.get("topic")),
                context=normalize_signal_name(company.get("context")),
            )

    stats = [
        CompanyHeatStat(
            name=name,
            source_count=len(group["sources"]),
            episode_count=len(group["episode_ids"]),
            topics=sorted(group["topics"]),
            contexts=dedupe_preserve_order(group["contexts"])[:5],
            source_references=dedupe_signal_references(group["source_references"]),
        )
        for name, group in grouped.items()
    ]
    return sorted(stats, key=lambda stat: (-stat.source_count, -stat.episode_count, stat.name))


def add_company_signal(
    grouped: dict[str, dict],
    *,
    analysis: StoredEpisodeAnalysis,
    company_name,
    topic_name: str,
    context: str,
) -> None:
    name = normalize_signal_name(company_name)
    if not name:
        return
    group = grouped.setdefault(
        name,
        {
            "sources": set(),
            "episode_ids": set(),
            "topics": set(),
            "contexts": [],
            "source_references": [],
        },
    )
    group["sources"].add(analysis.podcast_source)
    group["episode_ids"].add(analysis.id)
    if topic_name:
        group["topics"].add(topic_name)
    if context:
        group["contexts"].append(context)
    group["source_references"].append(
        SignalSourceReference(
            episode_analysis_id=analysis.id,
            podcast_source=analysis.podcast_source,
            episode_title=analysis.episode_title,
            episode_link=analysis.episode_link,
            analysis_created_at=analysis.analysis_created_at.isoformat(),
            evidence_snippet=first_non_empty(context, topic_name, analysis.analysis_text.strip()[:160]),
        )
    )


def format_topic_heat_stat(stat: TopicHeatStat) -> list[str]:
    lines = [
        f"#### {stat.name}",
        "",
        f"- heat: {heat_label(stat)} ({stat.episode_count} 集 / {stat.source_count} source)",
        f"- consensus_level: {consensus_label(stat.stance_counts)}",
        f"- stance_distribution: {format_stance_distribution(stat.stance_counts)}",
        f"- related_companies: {join_or_none(stat.companies)}",
        f"- related_industries: {join_or_none(stat.industries)}",
        f"- macro_keywords: {join_or_none(stat.macro_keywords)}",
        f"- viewpoint_differences: {viewpoint_differences(stat)}",
    ]
    if stat.theses:
        lines.append(f"- thesis_samples: {'; '.join(stat.theses)}")
    if stat.risks:
        lines.append(f"- risks: {', '.join(stat.risks)}")
    lines.extend(["- Source References:"])
    lines.extend(format_source_references(stat.source_references))
    lines.append("")
    return lines


def format_company_heat_stat(stat: CompanyHeatStat) -> list[str]:
    lines = [
        f"#### {stat.name}",
        "",
        f"- heat: {heat_label(stat)} ({stat.episode_count} 集 / {stat.source_count} source)",
        f"- related_topics: {join_or_none(stat.topics)}",
    ]
    if stat.contexts:
        lines.append(f"- context_samples: {'; '.join(stat.contexts)}")
    lines.extend(["- Source References:"])
    lines.extend(format_source_references(stat.source_references))
    lines.append("")
    return lines


def format_source_references(references: list[SignalSourceReference]) -> list[str]:
    lines: list[str] = []
    for reference in references:
        lines.extend(
            [
                f"  - Podcast Source: {reference.podcast_source}",
                f"    Episode: {reference.episode_title}",
                f"    Episode Link: {reference.episode_link or 'unavailable'}",
                f"    Analysis Created At: {reference.analysis_created_at}",
                f"    Evidence Snippet: {reference.evidence_snippet or 'unavailable'}",
            ]
        )
    return lines


def build_signal_mentions_payload(analyses: list[StoredEpisodeAnalysis]) -> dict:
    return {
        "topics": [
            {
                "name": stat.name,
                "importance_rank": index + 1,
                "summary": (
                    f"{stat.episode_count} episodes / {stat.source_count} sources; "
                    f"{consensus_label(stat.stance_counts)}; {format_stance_distribution(stat.stance_counts)}"
                ),
                "source_references": [
                    {
                        "episode_analysis_id": reference.episode_analysis_id,
                        "evidence_snippet": reference.evidence_snippet,
                    }
                    for reference in stat.source_references
                ],
            }
            for index, stat in enumerate(build_topic_heat_stats(analyses))
            if stat.episode_count >= 2
        ],
        "companies": [
            {
                "name": stat.name,
                "importance_rank": index + 1,
                "summary": f"{stat.episode_count} episodes / {stat.source_count} sources",
                "source_references": [
                    {
                        "episode_analysis_id": reference.episode_analysis_id,
                        "evidence_snippet": reference.evidence_snippet,
                    }
                    for reference in stat.source_references
                ],
            }
            for index, stat in enumerate(build_company_heat_stats(analyses))
            if stat.episode_count >= 2
        ],
    }


def merge_mentions_payloads(base: dict, extra: dict) -> dict:
    return {
        "topics": list(base.get("topics") or []) + list(extra.get("topics") or []),
        "companies": list(base.get("companies") or []) + list(extra.get("companies") or []),
    }


def insert_section_after_title(markdown: str, section: str) -> str:
    cleaned = markdown.strip()
    if not section.strip():
        return cleaned
    lines = cleaned.splitlines()
    if lines and lines[0].startswith("# "):
        return "\n".join([lines[0], "", section.strip(), "", *lines[1:]]).strip()
    return f"{section.strip()}\n\n{cleaned}".strip()


def heat_label(stat) -> str:
    if stat.source_count >= 3 or stat.episode_count >= 4:
        return "high"
    if stat.source_count >= 2 or stat.episode_count >= 2:
        return "medium"
    return "single"


def consensus_label(stance_counts: dict[str, int]) -> str:
    bullish = stance_counts.get(STANCE_BULLISH, 0)
    bearish = stance_counts.get(STANCE_BEARISH, 0)
    neutral = stance_counts.get(STANCE_NEUTRAL, 0)
    if bullish and bearish:
        return "mixed"
    if bullish and not bearish:
        return "bullish_consensus"
    if bearish and not bullish:
        return "bearish_consensus"
    if neutral:
        return "neutral"
    return "unknown"


def viewpoint_differences(stat: TopicHeatStat) -> str:
    active = [stance for stance, count in stat.stance_counts.items() if count]
    if len(active) >= 2:
        return "multiple stances appeared across source episodes"
    return "no major stance split detected"


def format_stance_distribution(stance_counts: dict[str, int]) -> str:
    return (
        f"bullish {stance_counts.get(STANCE_BULLISH, 0)} / "
        f"bearish {stance_counts.get(STANCE_BEARISH, 0)} / "
        f"neutral {stance_counts.get(STANCE_NEUTRAL, 0)}"
    )


def stance_counts_dict(counter: Counter) -> dict[str, int]:
    return {
        STANCE_BULLISH: int(counter.get(STANCE_BULLISH, 0)),
        STANCE_BEARISH: int(counter.get(STANCE_BEARISH, 0)),
        STANCE_NEUTRAL: int(counter.get(STANCE_NEUTRAL, 0)),
    }


def normalize_stance(value) -> str:
    if value in {STANCE_BULLISH, STANCE_BEARISH, STANCE_NEUTRAL}:
        return str(value)
    return STANCE_NEUTRAL


def normalize_signal_name(value) -> str:
    return " ".join(str(value or "").strip().split())


def unique_strings(values) -> list[str]:
    return [item for item in dedupe_preserve_order(normalize_signal_name(value) for value in values) if item]


def dedupe_preserve_order(values) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if not value or value in seen:
            continue
        seen.add(value)
        result.append(value)
    return result


def dedupe_signal_references(references: list[SignalSourceReference]) -> list[SignalSourceReference]:
    seen: set[tuple[int, str]] = set()
    result: list[SignalSourceReference] = []
    for reference in references:
        key = (reference.episode_analysis_id, reference.evidence_snippet)
        if key in seen:
            continue
        seen.add(key)
        result.append(reference)
    return result


def first_non_empty(*values) -> str:
    for value in values:
        normalized = normalize_signal_name(value)
        if normalized:
            return normalized
    return ""


def join_or_none(values: list[str]) -> str:
    return ", ".join(values) if values else "none"


def extract_mentions_with_model(
    *,
    client,
    chat,
    model: str,
    analyses: list[StoredEpisodeAnalysis],
    website_markdown: str,
    cost_tracker=None,
) -> dict:
    prompt = (
        "請從以下 Synthesis Report 與 Episode Analyses 抽出結構化共同題材與共同公司。\n"
        "只輸出 JSON，不要 Markdown，不要解釋。\n\n"
        "JSON schema:\n"
        "{\n"
        '  "topics": [\n'
        '    {"name": "...", "importance_rank": 1, "summary": "...", '
        '"source_references": [{"episode_analysis_id": 1, "evidence_snippet": "..."}]}\n'
        "  ],\n"
        '  "companies": [\n'
        '    {"name": "...", "importance_rank": 1, "summary": "...", '
        '"source_references": [{"episode_analysis_id": 1, "evidence_snippet": "..."}]}\n'
        "  ]\n"
        "}\n\n"
        "規則：\n"
        "- source_references 必須使用輸入中存在的 Analysis ID。\n"
        "- evidence_snippet 必須來自輸入文字，不得捏造。\n"
        "- 公司可使用 alias，例如 台積電、TSMC、2330，系統會再做 canonical grouping。\n\n"
        f"Synthesis Report:\n{website_markdown}\n\n"
        f"Episode Analyses:\n{format_episode_analyses(analyses)}"
    )
    raw = chat(
        client,
        model,
        [
            {"role": "system", "content": "你是只輸出 JSON 的財經 podcast mentions extraction assistant。"},
            {"role": "user", "content": prompt},
        ],
        temperature=0.0,
        cost_tracker=cost_tracker,
    )
    return parse_mentions_json(raw)


def parse_mentions_json(raw: str) -> dict:
    text = raw.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    payload = json.loads(text)
    if not isinstance(payload, dict):
        raise RuntimeError("Mention extraction output must be a JSON object.")
    return payload


def analysis_lookup(analyses: list[StoredEpisodeAnalysis]) -> dict[int, dict]:
    return {
        analysis.id: {
            "podcast_source": analysis.podcast_source,
            "episode_title": analysis.episode_title,
            "episode_link": analysis.episode_link,
            "analysis_created_at": analysis.analysis_created_at.isoformat(),
        }
        for analysis in analyses
    }


def to_store_mention(mention: CommonMention) -> MentionRecord:
    return MentionRecord(
        canonical_name=mention.canonical_name,
        display_name=mention.display_name,
        aliases=mention.aliases,
        source_count=mention.source_count,
        episode_count=mention.episode_count,
        importance_rank=mention.importance_rank,
        summary=mention.summary,
        source_references=[
            MentionSourceRecord(
                episode_analysis_id=reference.episode_analysis_id,
                podcast_source=reference.podcast_source,
                episode_title=reference.episode_title,
                episode_link=reference.episode_link,
                analysis_created_at=reference.analysis_created_at,
                evidence_snippet=reference.evidence_snippet,
            )
            for reference in mention.source_references
        ],
    )


def save_report_result(
    *,
    store: EpisodeAnalysisStore,
    period: SynthesisReportPeriod,
    output_path: Path,
    status: str,
    website_markdown: str,
    email_markdown: str,
    email_subject: str,
    input_analysis_ids: list[int],
    input_analysis_count: int,
    prompt_version: str | None = None,
    model: str | None = None,
    cost_metadata: dict | None = None,
    error_summary: str | None = None,
    topics: list[MentionRecord] | None = None,
    companies: list[MentionRecord] | None = None,
) -> SynthesisGenerationResult:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(website_markdown, encoding="utf-8")

    report_id = store.save_synthesis_report(
        SynthesisReportRecord(
            report_type=period.report_type,
            status=status,
            period_start=period.period_start,
            period_end=period.period_end,
            generated_at=period.generated_at,
            website_markdown=website_markdown,
            email_markdown=email_markdown,
            email_subject=email_subject,
            input_analysis_ids=input_analysis_ids,
            input_analysis_count=input_analysis_count,
            prompt_version=prompt_version,
            model=model,
            cost_metadata=cost_metadata or {},
            error_summary=error_summary,
            output_path=output_path,
        ),
        topics=topics,
        companies=companies,
    )
    return SynthesisGenerationResult(
        report_id=report_id,
        status=status,
        output_path=output_path,
        input_analysis_count=input_analysis_count,
        email_subject=email_subject,
        email_markdown=email_markdown,
    )


def format_episode_analyses(analyses: list[StoredEpisodeAnalysis]) -> str:
    sections: list[str] = []
    for analysis in analyses:
        radar_signals = analysis.metadata.get("kol_radar_signals") or {}
        signal_lines = format_episode_radar_signals(radar_signals)
        sections.append(
            "\n".join(
                [
                    f"## Analysis ID: {analysis.id}",
                    f"Podcast Source: {analysis.podcast_source}",
                    f"Episode: {analysis.episode_title}",
                    f"Episode Link: {analysis.episode_link or '原始連結未提供'}",
                    f"Analysis Created At: {analysis.analysis_created_at.strftime('%Y/%m/%d %H:%M:%S')}",
                    "",
                    "Structured KOL Radar Signals:",
                    signal_lines,
                    "",
                    analysis.analysis_text.strip(),
                ]
            )
        )
    return "\n\n---\n\n".join(sections)


def format_episode_radar_signals(signals: dict) -> str:
    if not signals:
        return "- unavailable"

    lines: list[str] = []
    topics = signals.get("topics") or []
    if topics:
        lines.append("- Topics:")
        for topic in topics:
            companies = ", ".join(topic.get("companies") or []) or "none"
            industries = ", ".join(topic.get("industries") or []) or "none"
            macro = ", ".join(topic.get("macro_keywords") or []) or "none"
            lines.append(
                "  - "
                f"{topic.get('name', '')} | stance={topic.get('stance', 'neutral')} "
                f"({topic.get('stance_label', '中性')}) | companies={companies} | "
                f"industries={industries} | macro={macro}"
            )
            if topic.get("thesis"):
                lines.append(f"    thesis: {topic['thesis']}")
            if topic.get("risks"):
                lines.append(f"    risks: {', '.join(topic['risks'])}")
    companies = signals.get("companies") or []
    if companies:
        lines.append("- Companies:")
        for company in companies:
            topic = company.get("topic") or "unknown topic"
            lines.append(f"  - {company.get('name', '')} | topic={topic}")
    industries = signals.get("industries") or []
    if industries:
        lines.append(f"- Industries: {', '.join(industries)}")
    macro_keywords = signals.get("macro_keywords") or []
    if macro_keywords:
        lines.append(f"- Macro Keywords: {', '.join(macro_keywords)}")
    return "\n".join(lines) if lines else "- unavailable"


def build_report_title(period: SynthesisReportPeriod) -> str:
    return (
        f"# {report_label(period.report_type)} "
        f"({period.period_start.date().isoformat()} 至 {period.period_end.date().isoformat()})"
    )


def build_empty_markdown(period: SynthesisReportPeriod) -> str:
    return (
        f"{build_report_title(period)}\n\n"
        "## 本期總覽\n\n"
        "本期沒有可綜整的逐集分析，因此沒有產生共同題材或共同公司。\n\n"
        "## 資料限制\n\n"
        "- input_analysis_count: 0\n"
        "- 排程有正常執行，但期間內沒有符合條件的 Episode Analysis。"
    )


def build_failed_markdown(period: SynthesisReportPeriod, *, input_count: int, error_summary: str) -> str:
    return (
        f"{build_report_title(period)}\n\n"
        "## 綜整失敗\n\n"
        "本期已找到可綜整的逐集分析，但模型/API 呼叫失敗，因此未產生共同題材或共同公司。\n\n"
        "## Failure Metadata\n\n"
        f"- input_analysis_count: {input_count}\n"
        f"- error_summary: {error_summary}"
    )


def build_email_subject(period: SynthesisReportPeriod) -> str:
    return (
        f"{report_label(period.report_type)} Podcast 綜整 "
        f"{period.period_start.date().isoformat()} 至 {period.period_end.date().isoformat()}"
    )


def report_label(report_type: str) -> str:
    labels = {
        "monday": "週一",
        "thursday": "週四",
    }
    return labels.get(report_type, report_type)


def synthesis_output_path(output_dir: Path, period: SynthesisReportPeriod) -> Path:
    generated = period.generated_at.strftime("%Y%m%d-%H%M%S")
    name = (
        f"{period.report_type}-"
        f"{period.period_start.date().isoformat()}-"
        f"{period.period_end.date().isoformat()}-"
        f"{generated}.md"
    )
    return output_dir / name
