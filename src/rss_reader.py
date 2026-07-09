from __future__ import annotations

import ssl
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import timezone
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

from podcast_models import Episode
from text_utils import html_to_text, normalize_text, parse_duration

NS = {
    "itunes": "http://www.itunes.com/dtds/podcast-1.0.dtd",
    "content": "http://purl.org/rss/1.0/modules/content/",
}


def system_ssl_context() -> ssl.SSLContext:
    context = ssl.create_default_context()
    if sys.platform == "win32" and hasattr(ssl, "enum_certificates"):
        for store_name in ("ROOT", "CA"):
            for certificate, encoding, _trust in ssl.enum_certificates(store_name):
                if encoding == "x509_asn":
                    context.load_verify_locations(cadata=ssl.DER_cert_to_PEM_cert(certificate))
    return context


def get_text(parent: ET.Element, tag: str, default: str = "") -> str:
    node = parent.find(tag)
    return normalize_text(node.text if node is not None and node.text else default)


def get_namespaced_text(parent: ET.Element, path: str, default: str = "") -> str:
    node = parent.find(path, NS)
    return normalize_text(node.text if node is not None and node.text else default)


def fetch_url(url: str) -> bytes:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "podcast-digest/0.1 (+local personal automation)",
            "Accept": "application/rss+xml, application/xml, text/xml, */*",
        },
    )
    with urllib.request.urlopen(request, timeout=45, context=system_ssl_context()) as response:
        return response.read()


def parse_rss(source: dict, tz: ZoneInfo) -> list[Episode]:
    xml_bytes = fetch_url(source["url"])
    root = ET.fromstring(xml_bytes)
    channel = root.find("channel")
    if channel is None:
        raise ValueError(f"RSS channel not found: {source['name']}")

    episodes: list[Episode] = []
    for item in channel.findall("item"):
        title = get_text(item, "title", "(untitled)")
        guid = get_text(item, "guid", get_text(item, "link", title))
        link = get_text(item, "link")
        pub_text = get_text(item, "pubDate")
        if not pub_text:
            continue

        pub_dt = parsedate_to_datetime(pub_text)
        if pub_dt.tzinfo is None:
            pub_dt = pub_dt.replace(tzinfo=timezone.utc)
        pub_dt = pub_dt.astimezone(tz)

        encoded = get_namespaced_text(item, "content:encoded")
        description = encoded or get_text(item, "description")
        description = html_to_text(description)

        enclosure = item.find("enclosure")
        audio_url = enclosure.attrib.get("url") if enclosure is not None else None
        duration = parse_duration(get_namespaced_text(item, "itunes:duration"))

        episodes.append(
            Episode(
                source_name=source["name"],
                title=title,
                guid=guid,
                link=link,
                pub_dt=pub_dt,
                description=description,
                audio_url=audio_url,
                duration_seconds=duration,
            )
        )
    return episodes


def find_sources(config: dict, source_name: str | None) -> list[dict]:
    sources = [source for source in config.get("sources", []) if source.get("type") == "podcast_rss"]
    if not source_name:
        return sources

    matched = [source for source in sources if source.get("name") == source_name]
    if not matched:
        available = ", ".join(source.get("name", "(unnamed)") for source in sources)
        raise RuntimeError(f"Source not found: {source_name}. Available sources: {available}")
    return matched


def latest_episode(source: dict, tz: ZoneInfo) -> Episode:
    episodes = parse_rss(source, tz)
    if not episodes:
        raise RuntimeError(f"No episodes found for source: {source['name']}")
    return max(episodes, key=lambda episode: episode.pub_dt)
