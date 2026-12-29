"""What one counting period leaves behind for storage: one record for each clock minute.

Unlike the live totals, minute n here starts at a whole minute of the clock (UTC for a camera, video
time for a file), so minutes of different sessions can be added together. Records hold totals so
far, not changes, so saving one twice is harmless. They hold no vehicle ID.
"""

import math
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace

from app.analytics.congestion import Level
from app.analytics.counting.counter import Crossing, Direction
from app.analytics.quality import Issue
from app.analytics.traffic import MINUTE_MS, split
from app.vision.types import MAX_GAP_MS, VehicleClass

FLAG_SHARE = 0.1  # of a minute's observed time that a problem must last to be recorded
SETUP_ISSUES = (Issue.NOT_CALIBRATED, Issue.NO_REGION)  # known from the setup, not from the video
MAX_WAITING = 24 * 60


@dataclass(slots=True)
class MinuteRecord:
    index: int
    observed_ms: float = 0.0
    processed_frames: int = 0
    vehicle_ms: float = 0.0
    max_visible: int = 0
    directions: Counter[Direction] = field(default_factory=Counter)
    classes: Counter[VehicleClass] = field(default_factory=Counter)
    level_ms: Counter[Level] = field(default_factory=Counter)  # only while a level was known
    score_ms: float = 0.0  # score multiplied by the time it held
    issue_ms: Counter[Issue] = field(default_factory=Counter)

    @property
    def crossings(self) -> int:
        return self.directions.total()

    @property
    def flags(self) -> list[Issue]:
        least = FLAG_SHARE * self.observed_ms
        return [i for i in Issue if self.issue_ms[i] > least and i not in SETUP_ISSUES]

    def copy(self) -> "MinuteRecord":
        return replace(
            self,
            directions=self.directions.copy(),
            classes=self.classes.copy(),
            level_ms=self.level_ms.copy(),
            issue_ms=self.issue_ms.copy(),
        )


class MinuteLog:
    """Collects minutes until they are taken for saving."""

    def __init__(self) -> None:
        self._minutes: dict[int, MinuteRecord] = {}
        self._changed: set[int] = set()
        self._last_ms: float | None = None
        self._state: tuple[int, Level, float, tuple[Issue, ...]] = (
            0,
            Level.INSUFFICIENT_DATA,
            0.0,
            (),
        )
        self.observed_ms = 0.0
        self.lost_minutes = 0

    def update(
        self,
        now: float,
        visible: int,
        crossings: Sequence[Crossing],
        level: Level,
        score: float | None,
        issues: Iterable[Issue],
    ) -> None:
        """Add one frame at a clock time. The time since the last frame belongs to what was known
        then. A clock that steps back adds no observed time, but its crossings still count.
        """
        if self._last_ms is not None:
            now = max(now, self._last_ms)
            if now - self._last_ms <= MAX_GAP_MS:
                self._observe(self._last_ms, now)
        minute = self._minute(math.floor(now / MINUTE_MS))
        minute.processed_frames += 1
        minute.max_visible = max(minute.max_visible, visible)
        for crossing in crossings:
            minute.directions[crossing.direction] += 1
            minute.classes[crossing.vehicle_class] += 1
        self._last_ms = now
        self._state = (visible, level, score or 0.0, tuple(issues))

    def _observe(self, start: float, end: float) -> None:
        visible, level, score, issues = self._state
        self.observed_ms += end - start
        for index, part in split(start, end, MINUTE_MS):
            minute = self._minute(index)
            minute.observed_ms += part
            minute.vehicle_ms += visible * part
            if level is not Level.INSUFFICIENT_DATA:
                minute.level_ms[level] += part  # type: ignore[assignment]
                minute.score_ms += score * part
            for issue in issues:
                minute.issue_ms[issue] += part  # type: ignore[assignment]

    def _minute(self, index: int) -> MinuteRecord:
        self._changed.add(index)
        return self._minutes.setdefault(index, MinuteRecord(index))

    def take(self) -> list[MinuteRecord]:
        """Minutes changed since the last call. Only the latest can still change, so it stays."""
        taken = [self._minutes[i].copy() for i in sorted(self._changed)]
        self._changed.clear()
        latest = max(self._minutes, default=None)
        self._minutes = {i: m for i, m in self._minutes.items() if i == latest}
        return taken

    def restore(self, records: Iterable[MinuteRecord]) -> None:
        """Give back what could not be saved. A newer state of the same minute wins."""
        for record in records:
            self._minutes.setdefault(record.index, record)
            self._changed.add(record.index)
        while len(self._minutes) > MAX_WAITING:
            oldest = min(self._minutes)
            del self._minutes[oldest]
            self._changed.discard(oldest)
            self.lost_minutes += 1
