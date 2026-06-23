from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from analysis_store import (
    EpisodeAnalysisStore,
    MentionRecord,
    MentionSourceRecord,
    StoredEpisodeAnalysis,
    SynthesisReportRecord,
)
from mention_extraction import CommonMention, build_common_mentions
from synthesis_periods import SynthesisReportPeriod


@dataclass(frozen=True)
class SynthesisGenerationResult:
    report_id: int
    status: str
    output_path: Path
    input_analysis_count: int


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
        email_markdown = build_empty_email_markdown(period)
        return save_report_result(
            store=store,
            period=period,
            output_path=output_path,
            status="empty",
            website_markdown=website_markdown,
            email_markdown=email_markdown,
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
        email_markdown = build_failed_email_markdown(
            period,
            input_count=len(input_ids),
            error_summary=error_summary,
        )
        return save_report_result(
            store=store,
            period=period,
            output_path=output_path,
            status="failed",
            website_markdown=website_markdown,
            email_markdown=email_markdown,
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
    mentions = build_common_mentions(payload, analysis_lookup=analysis_lookup(analyses)) if payload is not None else None
    email_markdown = build_completed_email_markdown(
        period=period,
        website_markdown=website_markdown,
        topics=[to_store_mention(mention) for mention in mentions.topics] if mentions else [],
        companies=[to_store_mention(mention) for mention in mentions.companies] if mentions else [],
        input_analysis_count=len(input_ids),
    )

    result = save_report_result(
        store=store,
        period=period,
        output_path=output_path,
        status="completed",
        website_markdown=website_markdown,
        email_markdown=email_markdown,
        email_subject=email_subject,
        input_analysis_ids=input_ids,
        input_analysis_count=len(input_ids),
        prompt_version="scheduled_synthesis_report_prompt",
        model=model,
        cost_metadata=cost_tracker.summary() if cost_tracker else {},
    )
    if mentions is not None:
        store.save_mentions(
            report_id=result.report_id,
            topics=[to_store_mention(mention) for mention in mentions.topics],
            companies=[to_store_mention(mention) for mention in mentions.companies],
        )
    return result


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
        )
    )
    return SynthesisGenerationResult(
        report_id=report_id,
        status=status,
        output_path=output_path,
        input_analysis_count=input_analysis_count,
    )


def format_episode_analyses(analyses: list[StoredEpisodeAnalysis]) -> str:
    sections: list[str] = []
    for analysis in analyses:
        sections.append(
            "\n".join(
                [
                    f"## Analysis ID: {analysis.id}",
                    f"Podcast Source: {analysis.podcast_source}",
                    f"Episode: {analysis.episode_title}",
                    f"Episode Link: {analysis.episode_link or '原始連結未提供'}",
                    f"Analysis Created At: {analysis.analysis_created_at.isoformat()}",
                    "",
                    analysis.analysis_text.strip(),
                ]
            )
        )
    return "\n\n---\n\n".join(sections)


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


def build_completed_email_markdown(
    *,
    period: SynthesisReportPeriod,
    website_markdown: str,
    topics: list[MentionRecord],
    companies: list[MentionRecord],
    input_analysis_count: int,
) -> str:
    lines = [
        f"# {report_label(period.report_type)} Podcast 綜整摘要",
        "",
        f"- 報告期間: {period.period_start.isoformat()} 至 {period.period_end.isoformat()}",
        f"- 分析筆數: {input_analysis_count}",
        "",
        "## 共同題材",
    ]
    lines.extend(format_email_mentions(topics, empty_text="- 本期沒有可萃取的共同題材。"))
    lines.extend(["", "## 共同公司"])
    lines.extend(format_email_mentions(companies, empty_text="- 本期沒有可萃取的共同公司。"))
    lines.extend(["", "## 代表來源"])
    lines.extend(format_representative_sources(topics + companies))
    lines.extend(["", "## 後續追蹤問題"])
    lines.extend(extract_follow_up_questions(website_markdown))
    lines.extend(["", "完整網站報告已保存，可回到本機網站查看完整脈絡。"])
    return "\n".join(lines).strip()


def build_empty_email_markdown(period: SynthesisReportPeriod) -> str:
    return (
        f"# {report_label(period.report_type)} Podcast 綜整摘要\n\n"
        f"排程已於 {period.generated_at.isoformat()} 執行。\n\n"
        f"報告期間 {period.period_start.isoformat()} 至 {period.period_end.isoformat()} "
        "沒有可用的逐集分析結果，因此本次沒有產生共同題材或公司綜整。"
    )


def build_failed_email_markdown(period: SynthesisReportPeriod, *, input_count: int, error_summary: str) -> str:
    return (
        f"# {report_label(period.report_type)} Podcast 綜整失敗通知\n\n"
        f"- 報告期間: {period.period_start.isoformat()} 至 {period.period_end.isoformat()}\n"
        f"- 分析筆數: {input_count}\n"
        f"- 錯誤摘要: {error_summary}\n\n"
        "排程已執行，但綜整報告產生失敗。請檢查模型/API 或執行紀錄後再重試。"
    )


def format_email_mentions(mentions: list[MentionRecord], *, empty_text: str) -> list[str]:
    if not mentions:
        return [empty_text]
    lines: list[str] = []
    for mention in mentions[:5]:
        lines.append(
            f"- {mention.display_name}: {mention.summary} "
            f"(來源 {mention.source_count}、集數 {mention.episode_count})"
        )
    return lines


def format_representative_sources(mentions: list[MentionRecord]) -> list[str]:
    seen: set[tuple[str, str]] = set()
    lines: list[str] = []
    for mention in mentions:
        for reference in mention.source_references[:2]:
            key = (reference.podcast_source, reference.episode_title)
            if key in seen:
                continue
            seen.add(key)
            lines.append(
                f"- {mention.display_name}: {reference.podcast_source} / "
                f"{reference.episode_title} - {reference.evidence_snippet}"
            )
            if len(lines) >= 8:
                return lines
    return lines or ["- 本期沒有可列出的代表來源。"]


def extract_follow_up_questions(website_markdown: str) -> list[str]:
    section = extract_markdown_section(website_markdown, "本期可追蹤問題")
    questions = [
        line.strip()
        for line in section.splitlines()
        if line.strip().startswith(("-", "*"))
    ]
    if questions:
        return questions[:5]
    fallback = [
        line.strip()
        for line in website_markdown.splitlines()
        if line.strip().startswith(("-", "*")) and ("?" in line or "？" in line)
    ]
    return fallback[:5] or ["- 回到完整報告查看可追蹤問題，並在下次綜整比對是否延續。"]


def extract_markdown_section(markdown: str, heading: str) -> str:
    pattern = rf"^##\s+{re.escape(heading)}\s*$"
    lines = markdown.splitlines()
    for index, line in enumerate(lines):
        if re.match(pattern, line.strip()):
            section: list[str] = []
            for candidate in lines[index + 1 :]:
                if candidate.startswith("## "):
                    break
                section.append(candidate)
            return "\n".join(section).strip()
    return ""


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
