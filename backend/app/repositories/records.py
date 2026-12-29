"""What one save contains. Plain copies, so a thread can write them while monitoring continues."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app.analytics.alerts import Alert
from app.analytics.counting.counter import Crossing
from app.analytics.minutes import MinuteRecord


@dataclass(frozen=True, slots=True)
class PeriodRecord:
    """A counting period, with what is new in it."""

    revision: int
    lines: list[dict[str, Any]]
    regions: list[dict[str, Any]]
    settings: dict[str, Any]
    calibration: tuple[int, int, float] | None  # first line, second line, metres
    started_ms: int
    minutes: Sequence[MinuteRecord] = ()
    alerts: Sequence[Alert] = ()


@dataclass(frozen=True, slots=True)
class EventRecord:
    event_id: str
    revision: int
    crossing: Crossing
    clock_ms: float  # UTC since 1970, or video time


@dataclass(frozen=True, slots=True)
class ModelRef:
    name: str
    version: str
    sha256: str
    license: str | None


@dataclass(frozen=True, slots=True)
class SessionBatch:
    id: str
    workspace_id: str
    token_hash: bytes
    name: str
    source: str
    status: str
    image_size: int
    max_fps: int
    processed_frames: int
    dropped_frames: int
    duration_ms: int
    lost_records: int
    created_at: datetime
    started_at: datetime
    ended_at: datetime | None
    save_number: int
    origin_ms: float  # capture time of position 0
    clock_offset_ms: float | None  # capture time to UTC, or None for a video file
    model: ModelRef | None = None  # None for sample data: no model saw it
    periods: list[PeriodRecord] = field(default_factory=list)
    events: list[EventRecord] = field(default_factory=list)

    @property
    def final(self) -> bool:
        return self.ended_at is not None
