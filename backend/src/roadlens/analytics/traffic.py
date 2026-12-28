"""Totals for one counting period: one set of lines, from when it was set until it changes.

Time is capture time. Minute 0 starts at the period's first frame. A gap over 2 s between frames was
not observed, so it adds no observed time.
"""

import math
from collections import Counter, OrderedDict
from collections.abc import Sequence
from dataclasses import dataclass, field

from roadlens.counting.counter import Crossing, Direction
from roadlens.vision.types import MAX_GAP_MS, VehicleClass

MINUTE_MS = 60_000.0
MAX_MINUTES = 24 * 60
FLOW_MINUTES = 5
MIN_FLOW_MS = 60_000.0
# A class that won less than this share of its votes is reported as uncertain.
CERTAIN_SHARE = 0.6

CrossingKey = tuple[int, Direction, VehicleClass]


@dataclass(slots=True)
class Minute:
    index: int
    observed_ms: float = 0.0
    processed_frames: int = 0
    vehicle_ms: float = 0.0  # vehicles in view multiplied by time
    max_visible: int = 0
    crossings: Counter[CrossingKey] = field(default_factory=Counter)

    @property
    def average_visible(self) -> float | None:
        return self.vehicle_ms / self.observed_ms if self.observed_ms else None


@dataclass(frozen=True, slots=True)
class Flow:
    """Crossings per observed time over the most recent minutes."""

    crossings: int
    window_ms: float

    @property
    def per_hour(self) -> float | None:
        if self.window_ms < MIN_FLOW_MS:
            return None
        return self.crossings * 3_600_000 / self.window_ms


class TrafficAnalytics:
    def __init__(self) -> None:
        self.totals: Counter[CrossingKey] = Counter()
        self.observed_ms = 0.0
        self.uncertain_types = 0
        self.earlier_crossings = 0  # from minutes older than the 24 hours kept
        self._minutes: OrderedDict[int, Minute] = OrderedDict()
        self._origin: float | None = None
        self._last_ms = 0.0
        self._last_visible = 0

    @property
    def total(self) -> int:
        return self.totals.total()

    def update(self, captured_ms: float, visible: int, crossings: Sequence[Crossing]) -> None:
        """Add one processed frame. A repeated or older frame changes nothing."""
        if self._origin is None:
            self._origin = captured_ms
        elif captured_ms <= self._last_ms:
            return
        elif captured_ms - self._last_ms <= MAX_GAP_MS:
            self._observe(self._last_ms - self._origin, captured_ms - self._origin)
        self._last_ms, self._last_visible = captured_ms, visible

        minute = self._minute(math.floor((captured_ms - self._origin) / MINUTE_MS))
        minute.processed_frames += 1
        minute.max_visible = max(minute.max_visible, visible)
        for crossing in crossings:
            key = (crossing.line, crossing.direction, crossing.vehicle_class)
            self.totals[key] += 1
            minute.crossings[key] += 1
            self.uncertain_types += crossing.class_share < CERTAIN_SHARE

    def minutes(self, last: int | None = None) -> list[Minute]:
        """Observed minutes, oldest first. Minutes without observation are absent, not zero."""
        chosen: list[Minute] = []
        for minute in reversed(self._minutes.values()):
            if last is not None and len(chosen) == last:
                break
            if minute.observed_ms or minute.crossings:
                chosen.append(minute)
        return chosen[::-1]

    def flow(self) -> Flow:
        if not self._minutes:
            return Flow(0, 0.0)
        first = next(reversed(self._minutes)) - FLOW_MINUTES + 1
        window = [m for i in range(FLOW_MINUTES) if (m := self._minutes.get(first + i))]
        return Flow(sum(m.crossings.total() for m in window), sum(m.observed_ms for m in window))

    def _observe(self, start: float, end: float) -> None:
        """Share the time between two frames among the minutes it covers."""
        self.observed_ms += end - start
        while start < end:
            index = math.floor(start / MINUTE_MS)
            stop = min(end, (index + 1) * MINUTE_MS)
            minute = self._minute(index)
            minute.observed_ms += stop - start
            minute.vehicle_ms += self._last_visible * (stop - start)
            start = stop

    def _minute(self, index: int) -> Minute:
        minute = self._minutes.get(index)
        if minute is None:
            minute = self._minutes[index] = Minute(index)
            if len(self._minutes) > MAX_MINUTES:
                _, oldest = self._minutes.popitem(last=False)
                self.earlier_crossings += oldest.crossings.total()
        return minute
