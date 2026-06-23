from __future__ import annotations

import html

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
