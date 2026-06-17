from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass
class Episode:
    source_name: str
    title: str
    guid: str
    link: str
    pub_dt: datetime
    description: str
    audio_url: str | None
    duration_seconds: int | None

    @property
    def key(self) -> str:
        return f"{self.source_name}:{self.guid}"
