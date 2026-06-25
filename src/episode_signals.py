from __future__ import annotations

import re
from dataclasses import dataclass, field


STANCE_BULLISH = "bullish"
STANCE_BEARISH = "bearish"
STANCE_NEUTRAL = "neutral"

STANCE_DISPLAY = {
    STANCE_BULLISH: "偏多",
    STANCE_BEARISH: "偏空",
    STANCE_NEUTRAL: "中性",
}

MACRO_KEYWORDS = [
    "Fed",
    "FOMC",
    "央行",
    "降息",
    "升息",
    "利率",
    "殖利率",
    "通膨",
    "CPI",
    "美元",
    "匯率",
    "日圓",
    "油價",
    "資金流",
    "資金輪動",
    "景氣",
    "衰退",
]


@dataclass(frozen=True)
class EpisodeTopicSignal:
    name: str
    stance: str
    stance_label: str
    thesis: str = ""
    risks: list[str] = field(default_factory=list)
    companies: list[str] = field(default_factory=list)
    industries: list[str] = field(default_factory=list)
    macro_keywords: list[str] = field(default_factory=list)
    evidence: str = ""

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "stance": self.stance,
            "stance_label": self.stance_label,
            "thesis": self.thesis,
            "risks": self.risks,
            "companies": self.companies,
            "industries": self.industries,
            "macro_keywords": self.macro_keywords,
            "evidence": self.evidence,
        }


@dataclass(frozen=True)
class EpisodeCompanySignal:
    name: str
    topic: str = ""
    context: str = ""

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "topic": self.topic,
            "context": self.context,
        }


@dataclass(frozen=True)
class EpisodeRadarSignals:
    topics: list[EpisodeTopicSignal]
    companies: list[EpisodeCompanySignal]
    industries: list[str]
    macro_keywords: list[str]
    schema_version: int = 1

    def to_dict(self) -> dict:
        return {
            "schema_version": self.schema_version,
            "topics": [topic.to_dict() for topic in self.topics],
            "companies": [company.to_dict() for company in self.companies],
            "industries": self.industries,
            "macro_keywords": self.macro_keywords,
        }


def build_episode_radar_metadata(analysis_text: str) -> dict:
    return extract_episode_radar_signals(analysis_text).to_dict()


def extract_episode_radar_signals(analysis_text: str) -> EpisodeRadarSignals:
    text = strip_description_label(analysis_text)
    topic_blocks = extract_topic_blocks(text)
    topics = [parse_topic_block(name, block) for name, block in topic_blocks]
    companies = unique_companies(
        EpisodeCompanySignal(name=company, topic=topic.name, context=topic.thesis or topic.evidence)
        for topic in topics
        for company in topic.companies
    )
    industries = unique_sorted(item for topic in topics for item in topic.industries)
    macro_keywords = unique_sorted(
        [item for topic in topics for item in topic.macro_keywords] + find_macro_keywords(text)
    )
    return EpisodeRadarSignals(
        topics=topics,
        companies=companies,
        industries=industries,
        macro_keywords=macro_keywords,
    )


def strip_description_label(text: str) -> str:
    lines = text.splitlines()
    if lines and lines[0].strip() in {"[description-only]", "[description-fallback]"}:
        lines = lines[1:]
        if lines and lines[0].startswith("Transcription error:"):
            lines = lines[1:]
    return "\n".join(lines).strip()


def extract_topic_blocks(text: str) -> list[tuple[str, str]]:
    matches = list(
        re.finditer(
            r"(?m)^\s*(?:[-*]\s*)?\*{2}(?:【(?P<bracket>[^】]+)】|(?P<plain>[^*\n：:]+))\*{2}(?P<tail>[^\n]*)",
            text,
        )
    )
    topic_matches = [
        match
        for match in matches
        if not is_field_label((match.group("bracket") or match.group("plain") or "").strip())
    ]
    blocks: list[tuple[str, str]] = []
    for index, match in enumerate(topic_matches):
        raw_name = (match.group("bracket") or match.group("plain") or "").strip()
        name = clean_topic_name(raw_name)
        if not name:
            continue
        end = topic_matches[index + 1].start() if index + 1 < len(topic_matches) else next_heading_index(text, match.end())
        block = text[match.start() : end].strip()
        blocks.append((name, block))
    return blocks


def next_heading_index(text: str, start: int) -> int:
    heading = re.search(r"(?m)^#{1,6}\s+", text[start:])
    return start + heading.start() if heading else len(text)


def clean_topic_name(name: str) -> str:
    name = re.sub(r"^\d+[.)、]\s*", "", name.strip())
    return name.strip(" ：:")


def is_field_label(value: str) -> bool:
    normalized = value.strip(" ：:")
    return normalized in {
        "邏輯 / 現況",
        "邏輯",
        "現況",
        "涉及標的",
        "語氣",
        "產業",
        "宏觀",
        "風險",
        "風險 / 反方",
        "公司",
        "標籤",
        "📝 一句話總結",
    }


def parse_topic_block(name: str, block: str) -> EpisodeTopicSignal:
    stance = detect_stance(block)
    thesis = extract_field(block, ["邏輯 / 現況", "邏輯", "現況", "重點整理", "討論內容"])
    risks = extract_list_field(block, ["風險 / 反方", "風險", "反方"])
    companies = extract_companies(block)
    industries = extract_inline_values(block, ["產業", "產業關鍵字"])
    macro_keywords = unique_sorted(
        extract_inline_values(block, ["宏觀", "宏觀關鍵字"]) + find_macro_keywords(block)
    )
    return EpisodeTopicSignal(
        name=name,
        stance=stance,
        stance_label=STANCE_DISPLAY[stance],
        thesis=thesis,
        risks=risks,
        companies=companies,
        industries=industries,
        macro_keywords=macro_keywords,
        evidence=compact_block(block),
    )


def detect_stance(text: str) -> str:
    explicit = re.search(r"(?:語氣|評價|立場)\s*[：:]\s*(偏多|看多|正面|偏空|看空|負面|中性|觀望)", text)
    target = explicit.group(1) if explicit else text
    if re.search(r"偏空|看空|負面", target):
        return STANCE_BEARISH
    if re.search(r"偏多|看多|正面", target):
        return STANCE_BULLISH
    return STANCE_NEUTRAL


def extract_field(block: str, labels: list[str]) -> str:
    for label in labels:
        pattern = rf"\*{{0,2}}{re.escape(label)}\*{{0,2}}\s*[：:]\s*(?P<value>[^\n]+)"
        match = re.search(pattern, block)
        if match:
            return clean_value(match.group("value"))
    return ""


def extract_list_field(block: str, labels: list[str]) -> list[str]:
    value = extract_field(block, labels)
    if not value:
        return []
    return split_values(value)


def extract_inline_values(block: str, labels: list[str]) -> list[str]:
    values: list[str] = []
    for label in labels:
        pattern = rf"\*{{0,2}}{re.escape(label)}\*{{0,2}}\s*[：:]\s*(?P<value>[^\n]+)"
        for match in re.finditer(pattern, block):
            values.extend(split_values(match.group("value")))
    return unique_sorted(values)


def extract_companies(block: str) -> list[str]:
    companies: list[str] = []
    companies.extend(re.findall(r"\[([^\]\n]{1,40})\]\s*[：:]", block))
    for match in re.finditer(r"^\s*[-*]\s*\*{0,2}([^：:\n\[\]#*]{2,40})\*{0,2}\s*[：:]", block, flags=re.MULTILINE):
        candidate = clean_value(match.group(1))
        if candidate and not is_field_label(candidate) and not candidate.startswith("【"):
            companies.append(candidate)
    return unique_sorted(companies)


def find_macro_keywords(text: str) -> list[str]:
    lowered = text.lower()
    found = []
    for keyword in MACRO_KEYWORDS:
        if keyword.lower() in lowered:
            found.append(keyword)
    return unique_sorted(found)


def split_values(value: str) -> list[str]:
    cleaned = clean_value(value)
    if not cleaned or cleaned in {"無", "無特別記錄"}:
        return []
    parts = re.split(r"[,，、/／；;]", cleaned)
    return [part.strip() for part in parts if part.strip()]


def clean_value(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip(" -*：:")


def compact_block(block: str) -> str:
    lines = [clean_value(line) for line in block.splitlines() if clean_value(line)]
    return "\n".join(lines[:8])


def unique_sorted(values) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        item = str(value).strip()
        if not item or item in seen:
            continue
        seen.add(item)
        result.append(item)
    return sorted(result)


def unique_companies(companies) -> list[EpisodeCompanySignal]:
    seen: set[str] = set()
    result: list[EpisodeCompanySignal] = []
    for company in companies:
        if company.name in seen:
            continue
        seen.add(company.name)
        result.append(company)
    return result
