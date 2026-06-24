from __future__ import annotations

from dataclasses import dataclass


COMPANY_ALIASES = {
    "2330": "台積電",
    "TSMC": "台積電",
    "tsmc": "台積電",
    "台積電": "台積電",
    "2317": "鴻海",
    "Foxconn": "鴻海",
    "foxconn": "鴻海",
    "鴻海": "鴻海",
}


@dataclass(frozen=True)
class MentionSourceReference:
    episode_analysis_id: int
    podcast_source: str
    episode_title: str
    episode_link: str
    analysis_created_at: str
    evidence_snippet: str


@dataclass(frozen=True)
class CommonMention:
    canonical_name: str
    display_name: str
    aliases: list[str]
    source_count: int
    episode_count: int
    importance_rank: int
    summary: str
    source_references: list[MentionSourceReference]


@dataclass(frozen=True)
class CommonMentions:
    topics: list[CommonMention]
    companies: list[CommonMention]


def build_common_mentions(payload: dict, *, analysis_lookup: dict[int, dict]) -> CommonMentions:
    return CommonMentions(
        topics=group_items(
            payload.get("topics", []),
            analysis_lookup=analysis_lookup,
            normalizer=lambda name: name.strip(),
        ),
        companies=group_items(
            payload.get("companies", []),
            analysis_lookup=analysis_lookup,
            normalizer=normalize_company,
        ),
    )


def group_items(items: list[dict], *, analysis_lookup: dict[int, dict], normalizer) -> list[CommonMention]:
    grouped: dict[str, dict] = {}
    for item in items:
        name = str(item.get("name") or item.get("display_name") or "").strip()
        if not name:
            continue
        canonical = normalizer(name)
        group = grouped.setdefault(
            canonical,
            {
                "aliases": set(),
                "summary": str(item.get("summary") or ""),
                "importance_rank": int(item.get("importance_rank") or 9999),
                "references": [],
            },
        )
        group["aliases"].add(name)
        group["importance_rank"] = min(group["importance_rank"], int(item.get("importance_rank") or 9999))
        if item.get("summary") and not group["summary"]:
            group["summary"] = str(item["summary"])
        for reference in item.get("source_references", []):
            enriched = enrich_reference(reference, analysis_lookup=analysis_lookup)
            if enriched:
                group["references"].append(enriched)

    mentions: list[CommonMention] = []
    for canonical, group in grouped.items():
        unique_refs = unique_references(group["references"])
        episode_count = len({ref.episode_analysis_id for ref in unique_refs})
        if episode_count < 2:
            continue
        source_count = len({ref.podcast_source for ref in unique_refs})
        mentions.append(
            CommonMention(
                canonical_name=canonical,
                display_name=canonical,
                aliases=sorted(group["aliases"]),
                source_count=source_count,
                episode_count=episode_count,
                importance_rank=group["importance_rank"],
                summary=group["summary"],
                source_references=unique_refs,
            )
        )
    mentions.sort(key=lambda item: (-item.source_count, -item.episode_count, item.importance_rank, item.display_name))
    return mentions


def normalize_company(name: str) -> str:
    stripped = name.strip()
    return COMPANY_ALIASES.get(stripped, stripped)


def enrich_reference(reference: dict, *, analysis_lookup: dict[int, dict]) -> MentionSourceReference | None:
    try:
        analysis_id = int(reference.get("episode_analysis_id"))
    except (TypeError, ValueError):
        return None
    analysis = analysis_lookup.get(analysis_id)
    if not analysis:
        return None
    return MentionSourceReference(
        episode_analysis_id=analysis_id,
        podcast_source=str(analysis["podcast_source"]),
        episode_title=str(analysis["episode_title"]),
        episode_link=str(analysis["episode_link"]),
        analysis_created_at=str(analysis["analysis_created_at"]),
        evidence_snippet=str(reference.get("evidence_snippet") or ""),
    )


def unique_references(references: list[MentionSourceReference]) -> list[MentionSourceReference]:
    seen: set[tuple[int, str]] = set()
    unique: list[MentionSourceReference] = []
    for reference in references:
        key = (reference.episode_analysis_id, reference.evidence_snippet)
        if key in seen:
            continue
        seen.add(key)
        unique.append(reference)
    return unique
