from datetime import datetime
from zoneinfo import ZoneInfo

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from synthesis_periods import scheduled_synthesis_report_period


def test_monday_synthesis_period_covers_previous_thursday_to_sunday():
    tz = ZoneInfo("Asia/Taipei")

    period = scheduled_synthesis_report_period(datetime.fromisoformat("2026-06-22T08:00:00+08:00"), tz)

    assert period.report_type == "monday"
    assert period.period_start.isoformat() == "2026-06-18T00:00:00+08:00"
    assert period.period_end.isoformat() == "2026-06-21T23:59:59.999999+08:00"
    assert period.generated_at.isoformat() == "2026-06-22T08:00:00+08:00"


def test_thursday_synthesis_period_covers_current_monday_to_wednesday():
    tz = ZoneInfo("Asia/Taipei")

    period = scheduled_synthesis_report_period(datetime.fromisoformat("2026-06-25T08:00:00+08:00"), tz)

    assert period.report_type == "thursday"
    assert period.period_start.isoformat() == "2026-06-22T00:00:00+08:00"
    assert period.period_end.isoformat() == "2026-06-24T23:59:59.999999+08:00"


def test_synthesis_period_rejects_non_scheduled_days():
    with pytest.raises(ValueError, match="only generated on Monday or Thursday"):
        scheduled_synthesis_report_period(
            datetime.fromisoformat("2026-06-23T08:00:00+08:00"),
            ZoneInfo("Asia/Taipei"),
        )
