"""What the vehicles in the regions are doing, measured in the picture.

Nothing here is a road measurement. Lengths are in picture heights or in vehicle sizes, areas are
shares of the picture, and none can be turned into metres without a calibration. docs/ANALYTICS.md
explains each figure and how perspective and hidden vehicles bias it.
"""

import math
from collections import OrderedDict, deque
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

from app.analytics.counting.counter import Observation
from app.analytics.counting.geometry import Point, Region, in_regions
from app.vision.types import MAX_GAP_MS

SAMPLE_MS = 500.0
MAX_WINDOW_MS = 300_000.0
GRID_WIDTH, GRID_HEIGHT = 128, 72  # cells used to measure covered area

MOTION_WINDOW_MS = 1000.0  # long enough that a shaking box is not movement
MOTION_MIN_MS = 500.0
STOPPED_BELOW = 0.12  # vehicle sizes per second
MOVING_ABOVE = 0.25  # must be exceeded before a stopped vehicle counts as moving again
STOPPED_AFTER_MS = 2000.0
EDGE = 0.004  # a box this close to the border is probably cut off
QUEUE_GAP = 2.5  # vehicle sizes between neighbours in one queue
MAX_COMPLETED = 200

Box = tuple[float, float, float, float]


@dataclass(slots=True)
class _Track:
    seen_ms: float
    frame: int
    path: deque[tuple[float, float, float, float]] = field(default_factory=deque)
    motion: float | None = None  # vehicle sizes per second; None if it cannot be measured
    slow_since: float | None = None
    stopped: bool = False
    entered_ms: float | None = None  # when it came into the regions
    size: float = 0.0
    place: tuple[float, float] = (0.0, 0.0)  # in picture heights


@dataclass(frozen=True, slots=True)
class Queue:
    """Stopped vehicles close to each other. Vehicles hidden behind others are not in it."""

    vehicles: int = 0
    extent: float = 0.0  # greatest distance between two of them, in picture heights


@dataclass(frozen=True, slots=True)
class Dwell:
    """Time each tracked vehicle has been in the regions. A new ID starts again from zero."""

    current_median_ms: float | None = None
    current_longest_ms: float | None = None
    completed_median_ms: float | None = None
    completed: int = 0  # how many the median of finished stays is based on


@dataclass(frozen=True, slots=True)
class Sample:
    captured_ms: float
    observed_ms: float  # observed time since the previous sample
    vehicles: int
    measured: int  # vehicles whose motion is known
    stopped: int
    motion_sum: float
    covered: float


@dataclass(frozen=True, slots=True)
class Averages:
    """Over the latest samples. A ratio without any vehicle to measure is None, not zero."""

    observed_ms: float
    vehicles: float
    vehicle_samples: int
    measured_samples: int
    covered: float | None
    stopped_ratio: float | None
    motion: float | None


class CoverageGrid:
    """Share of the regions covered by at least one box. Overlapping boxes count once."""

    def __init__(self, regions: Sequence[Region]) -> None:
        self._rows = [
            sum(
                1 << column
                for column in range(GRID_WIDTH)
                if in_regions(
                    regions, Point((column + 0.5) / GRID_WIDTH, (row + 0.5) / GRID_HEIGHT)
                )
            )
            for row in range(GRID_HEIGHT)
        ]
        self._cells = sum(row.bit_count() for row in self._rows)

    def covered(self, boxes: Iterable[Box]) -> float:
        if not self._cells:
            return 0.0
        union = [0] * GRID_HEIGHT
        for left, top, right, bottom in boxes:
            first, last = _cells(left, right, GRID_WIDTH)
            if last <= first:
                continue
            mask = ((1 << (last - first)) - 1) << first
            for row in range(*_cells(top, bottom, GRID_HEIGHT)):
                union[row] |= mask
        both = zip(union, self._rows, strict=True)
        return sum((boxed & road).bit_count() for boxed, road in both) / self._cells


def _cells(start: float, end: float, count: int) -> tuple[int, int]:
    """Cells whose centre is between start and end."""
    return max(math.ceil(start * count - 0.5), 0), min(math.ceil(end * count - 0.5), count)


class TrafficFeatures:
    def __init__(self, regions: Sequence[Region]) -> None:
        self._regions = tuple(regions)
        self._grid = CoverageGrid(regions)
        self._tracks: OrderedDict[int, _Track] = OrderedDict()  # least recently seen first
        self._samples: deque[Sample] = deque()
        self._completed: deque[float] = deque(maxlen=MAX_COMPLETED)
        self._aspect: float | None = None
        self._last_ms: float | None = None
        self._frame = 0
        self._unsampled_ms = 0.0
        self.queue = Queue()
        self.dwell = Dwell()
        self.any_vehicle = False  # ever, in the regions

    @property
    def track_count(self) -> int:
        return len(self._tracks)

    @property
    def latest(self) -> Sample | None:
        return self._samples[-1] if self._samples else None

    def update(
        self, now: float, observations: Sequence[Observation], aspect: float
    ) -> tuple[bool, int, int]:
        """Add one frame, later than the last. Returns whether a sample was taken, and how many
        vehicles were seen, and how many sightings the tracker bridged because one was missing."""
        if self._aspect is not None and abs(aspect / self._aspect - 1) > 0.01:
            self._tracks.clear()  # positions in the old picture mean nothing in the new one
        self._aspect = aspect
        gap = None if self._last_ms is None else now - self._last_ms
        if gap is not None and gap <= MAX_GAP_MS:
            self._unsampled_ms += gap
        self._last_ms = now
        self._frame += 1
        self._expire(now)

        inside: list[tuple[Observation, _Track]] = []
        missed = 0
        for seen in observations:
            track = self._tracks.pop(seen.track_id, None)
            if track is None:
                track = _Track(now, self._frame)
            self._tracks[seen.track_id] = track
            missed += max(self._frame - track.frame - 1, 0)
            track.seen_ms, track.frame = now, self._frame
            self._move(track, now, seen, aspect)
            if in_regions(self._regions, seen.ground):
                if track.entered_ms is None:
                    track.entered_ms = now
                inside.append((seen, track))
            else:
                self._leave(track, now)
        self.any_vehicle |= bool(inside)

        last = self.latest
        if last is not None and now - last.captured_ms < SAMPLE_MS - 1:
            return False, len(observations), missed
        self._sample(now, inside)
        return True, len(observations), missed

    def averages(self, window_ms: float, since_ms: float = -math.inf) -> Averages:
        """The latest window_ms, but nothing from before since_ms.

        Each vehicle weighs as much as the time it was there.
        """
        end = self._samples[-1].captured_ms if self._samples else 0.0
        start = max(end - window_ms, since_ms)
        window = [s for s in self._samples if s.captured_ms > start]
        observed = sum(s.observed_ms for s in window)
        vehicles = sum(s.vehicles for s in window)
        measured = sum(s.measured for s in window)
        return Averages(
            observed_ms=observed,
            vehicles=vehicles / len(window) if window else 0.0,
            vehicle_samples=vehicles,
            measured_samples=measured,
            covered=sum(s.covered for s in window) / len(window) if window else None,
            stopped_ratio=sum(s.stopped for s in window) / measured if measured else None,
            motion=sum(s.motion_sum for s in window) / measured if measured else None,
        )

    def forget_vehicles(self) -> None:
        self._tracks.clear()

    def _move(self, track: _Track, now: float, seen: Observation, aspect: float) -> None:
        left, top, right, bottom = seen.box
        track.size = math.sqrt(max((right - left) * aspect * (bottom - top), 0.0))
        track.place = (seen.ground.x * aspect, seen.ground.y)
        cut_off = left <= EDGE or right >= 1 - EDGE or bottom >= 1 - EDGE
        if cut_off or track.size <= 0:
            # Its ground point is out of sight, so the visible part would seem to stand still.
            track.path.clear()
            track.motion = track.slow_since = None
            track.stopped = False
            return
        path = track.path
        path.append((now, *track.place, track.size))
        while len(path) > 1 and now - path[1][0] >= MOTION_WINDOW_MS:
            path.popleft()
        then, x, y, size = path[0]
        if now - then < MOTION_MIN_MS:
            return
        distance = math.hypot(track.place[0] - x, track.place[1] - y)
        track.motion = distance / ((size + track.size) / 2) / ((now - then) / 1000)
        if track.motion < STOPPED_BELOW:
            if track.slow_since is None:
                track.slow_since = then
            track.stopped = track.stopped or now - track.slow_since >= STOPPED_AFTER_MS
        elif track.motion > MOVING_ABOVE:
            track.slow_since, track.stopped = None, False
        elif not track.stopped:
            track.slow_since = None

    def _leave(self, track: _Track, now: float) -> None:
        if track.entered_ms is not None:
            self._completed.append(now - track.entered_ms)
            track.entered_ms = None

    def _expire(self, now: float) -> None:
        while self._tracks:
            track = next(iter(self._tracks.values()))
            if now - track.seen_ms <= MAX_GAP_MS:
                return
            self._leave(track, track.seen_ms)
            self._tracks.popitem(last=False)

    def _sample(self, now: float, inside: list[tuple[Observation, _Track]]) -> None:
        measured = [t for _, t in inside if t.motion is not None]
        stopped = [t for t in measured if t.stopped]
        self._samples.append(
            Sample(
                captured_ms=now,
                observed_ms=self._unsampled_ms,
                vehicles=len(inside),
                measured=len(measured),
                stopped=len(stopped),
                motion_sum=sum(t.motion or 0.0 for t in measured),
                covered=self._grid.covered(seen.box for seen, _ in inside),
            )
        )
        self._unsampled_ms = 0.0
        while now - self._samples[0].captured_ms >= MAX_WINDOW_MS:
            self._samples.popleft()
        self.queue = longest_queue([(*t.place, t.size) for t in stopped])
        stays = [now - t.entered_ms for _, t in inside if t.entered_ms is not None]
        self.dwell = Dwell(
            median(stays), max(stays, default=None), median(self._completed), len(self._completed)
        )


def longest_queue(stopped: Sequence[tuple[float, float, float]]) -> Queue:
    """The largest group in which each vehicle is near another. Each is x, y and size."""
    waiting = set(range(len(stopped)))
    best: list[int] = []
    while waiting:
        group = [waiting.pop()]
        for member in group:  # grows while it is read
            x, y, size = stopped[member]
            near = {
                other
                for other in waiting
                if math.hypot(stopped[other][0] - x, stopped[other][1] - y)
                <= QUEUE_GAP * (stopped[other][2] + size) / 2
            }
            waiting -= near
            group.extend(near)
        if len(group) > len(best):
            best = group
    if len(best) < 2:
        return Queue()
    places = [stopped[i] for i in best]
    extent = max(math.hypot(a[0] - b[0], a[1] - b[1]) for a in places for b in places)
    return Queue(len(best), extent)


def median(values: Iterable[float]) -> float | None:
    ordered = sorted(values)
    if not ordered:
        return None
    middle = len(ordered) // 2
    return ordered[middle] if len(ordered) % 2 else (ordered[middle - 1] + ordered[middle]) / 2
