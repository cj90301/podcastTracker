from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class SynthesisReportPeriod:
    report_type: str
    period_start: datetime
    period_end: datetime
    generated_at: datetime


def scheduled_synthesis_report_period(generated_at: datetime, tz: ZoneInfo) -> SynthesisReportPeriod:
    generated_at = generated_at.astimezone(tz) if generated_at.tzinfo else generated_at.replace(tzinfo=tz)
    report_date = generated_at.date()
    weekday = report_date.weekday()

    if weekday == 0:
        start_date = report_date - timedelta(days=4)
        end_date = report_date - timedelta(days=1)
        report_type = "monday"
    elif weekday == 3:
        start_date = report_date - timedelta(days=3)
        end_date = report_date - timedelta(days=1)
        report_type = "thursday"
    else:
        raise ValueError("Scheduled synthesis reports are only generated on Monday or Thursday.")

    return SynthesisReportPeriod(
        report_type=report_type,
        period_start=datetime.combine(start_date, time.min, tzinfo=tz),
        period_end=datetime.combine(end_date, time(23, 59, 59, 999999), tzinfo=tz),
        generated_at=generated_at,
    )
