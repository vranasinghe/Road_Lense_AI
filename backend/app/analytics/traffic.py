"""Totals for one counting period: one set of lines and regions, until either changes.

Time is capture time. Minute 0 starts at the period's first frame. A gap over 2 s between frames was
not observed, so it adds no observed time.

Rolling figures all use the same one-second steps and end at the latest frame.
"""

import math
from collections import Counter, OrderedDict
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field

from app.analytics.counting.counter import Crossing, Direction
from app.vision.types import MAX_GAP_MS, VehicleClass

MINUTE_MS = 60_000.0
MAX_MINUTES = 24 * 60
SECOND_MS = 1000.0
FLOW_SECONDS = 300
RATE_SECONDS = 60
MIN_RATE_MS = 30_000.0  # of the last 60 s
MIN_FLOW_MS = 60_000.0
# A class that won less than this share of its votes is reported as uncertain.
CERTAIN_SHARE = 0.6

CrossingKey = tuple[int, Direction, VehicleClass]


@dataclass(slots=True)
class Minute:
    index: int
    observed_ms: float = 0.0
    processed_frames: int = 0
    vehicle_ms: float = 0.0  # vehicles in the regions, multiplied by time
    max_visible: int = 0  # in the regions; without regions, in the whole picture
    crossings: Counter[CrossingKey] = field(default_factory=Counter)

    @property
    def average_visible(self) -> float | None:
        return self.vehicle_ms / self.observed_ms if self.observed_ms else None


@dataclass(frozen=True, slots=True)
class Flow:
    """Crossings and observed time in the most recent seconds."""

    crossings: int
    window_ms: float  # observed time only
    forward: int = 0  # of the crossings; the rest were in reverse

    @property
    def per_hour(self) -> float | None:
        return self._hourly(self.crossings)

    def per_hour_in(self, direction: Direction) -> float | None:
        forward = direction is Direction.FORWARD
        return self._hourly(self.forward if forward else self.crossings - self.forward)

    def _hourly(self, crossings: int) -> float | None:
        return crossings * 3_600_000 / self.window_ms if self.window_ms >= MIN_FLOW_MS else None


@dataclass(slots=True)
class _Second:
    observed_ms: float = 0.0
    crossings: int = 0
    forward: int = 0


class TrafficAnalytics:
    def __init__(self) -> None:
        self.totals: Counter[CrossingKey] = Counter()
        self.observed_ms = 0.0
        self.uncertain_types = 0
        self.earlier_crossings = 0  # from minutes older than the 24 hours kept
        self._minutes: OrderedDict[int, Minute] = OrderedDict()
        self._seconds: OrderedDict[int, _Second] = OrderedDict()
        self._last_crossing = 0
        self._origin: float | None = None
        self._last_ms = 0.0
        self._last_visible = 0

    @property
    def total(self) -> int:
        return self.totals.total()

    def update(self, captured_ms: float, visible: int, crossings: Sequence[Crossing]) -> None:
        """Add one processed frame. A repeated or older frame changes nothing.

        Crossings are numbered in order, so one that arrives again is recognised and ignored.
        """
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
            if crossing.number <= self._last_crossing:
                continue
            self._last_crossing = crossing.number
            second = self._second(math.floor((captured_ms - self._origin) / SECOND_MS))
            second.crossings += 1
            second.forward += crossing.direction is Direction.FORWARD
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
        """The last five minutes."""
        return self._recent(FLOW_SECONDS)

    def rate(self) -> tuple[Flow, float | None]:
        """The last 60 s, and vehicles per minute once there is enough to say."""
        recent = self._recent(RATE_SECONDS)
        enough = self.observed_ms >= MINUTE_MS and recent.window_ms >= MIN_RATE_MS
        return recent, recent.crossings * MINUTE_MS / recent.window_ms if enough else None

    def _recent(self, seconds: int) -> Flow:
        if self._origin is None:
            return Flow(0, 0.0)
        first = math.floor((self._last_ms - self._origin) / SECOND_MS) - seconds + 1
        window = [s for index, s in self._seconds.items() if index >= first]
        return Flow(
            sum(s.crossings for s in window),
            sum(s.observed_ms for s in window),
            sum(s.forward for s in window),
        )

    def _observe(self, start: float, end: float) -> None:
        """Share the time between two frames among the minutes it covers."""
        self.observed_ms += end - start
        for index, part in _split(start, end, MINUTE_MS):
            minute = self._minute(index)
            minute.observed_ms += part
            minute.vehicle_ms += self._last_visible * part
        for index, part in _split(start, end, SECOND_MS):
            self._second(index).observed_ms += part

    def _second(self, index: int) -> _Second:
        second = self._seconds.get(index)
        if second is None:
            second = self._seconds[index] = _Second()
            if len(self._seconds) > FLOW_SECONDS:
                self._seconds.popitem(last=False)
        return second

    def _minute(self, index: int) -> Minute:
        minute = self._minutes.get(index)
        if minute is None:
            minute = self._minutes[index] = Minute(index)
            if len(self._minutes) > MAX_MINUTES:
                _, oldest = self._minutes.popitem(last=False)
                self.earlier_crossings += oldest.crossings.total()
        return minute


def _split(start: float, end: float, step: float) -> Iterator[tuple[int, float]]:
    """Divide start->end at multiples of step: which step, and how much of it."""
    while start < end:
        index = math.floor(start / step)
        stop = min(end, (index + 1) * step)
        if stop <= start:  # rounding, right at a boundary
            index, stop = index + 1, min(end, (index + 2) * step)
        yield index, stop - start
        start = stop
