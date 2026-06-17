from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from text_utils import html_to_text, normalize_text, parse_duration


def test_parse_duration_accepts_seconds_and_colon_formats():
    assert parse_duration("90") == 90
    assert parse_duration("01:02") == 62
    assert parse_duration("1:02:03") == 3723


def test_parse_duration_returns_none_for_missing_or_invalid_values():
    assert parse_duration("") is None
    assert parse_duration("not-a-duration") is None
    assert parse_duration("01:xx") is None


def test_html_to_text_preserves_readable_text_without_tags():
    html = "<p>第一段&nbsp;文字</p><ul><li>重點 A</li><li>重點 B</li></ul>"

    assert html_to_text(html) == "第一段 文字\n重點 A\n重點 B"


def test_normalize_text_unescapes_html_and_collapses_whitespace():
    assert normalize_text("  A&nbsp;&nbsp;<b>B</b>\t C  ") == "A B C"
