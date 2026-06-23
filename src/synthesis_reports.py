from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from analysis_store import EpisodeAnalysisStore, StoredEpisodeAnalysis, SynthesisReportRecord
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
