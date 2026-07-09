from __future__ import annotations

import html
from datetime import datetime

import markdown
from markupsafe import Markup


def markdown_to_html(value: str) -> Markup:
    return Markup(
        markdown.markdown(
            value or "",
            extensions=["extra", "sane_lists"],
            output_format="html5",
        )
    )


def plain_text(value: object) -> str:
    return html.escape(str(value or ""))


def format_datetime(value: object) -> str:
    if value is None or value == "":
        return ""
    parsed = value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
    return parsed.strftime("%Y/%m/%d %H:%M:%S")
