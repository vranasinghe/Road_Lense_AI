"""Average speed between two counting lines that are a known distance apart on the road.

Distance comes only from the person who measured it, and time only from the frames' own times.
Pixels are never turned into metres. docs/ANALYTICS.md lists the limits and the likely errors.
"""

import math
from collections import Counter, OrderedDict, deque
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from app.analytics.counting.counter import Crossing
from app.analytics.counting.geometry import Line, signed_distance
from app.analytics.quality import SPEED_BLOCKING, Issue, first_blocking

MIN_DISTANCE_M, MAX_DISTANCE_M = 5.0, 500.0
MIN_SEPARATION = 0.05  # picture heights between the lines, everywhere along them
MIN_KMH, MAX_KMH = 3.0, 200.0
MAX_TIMING_ERROR = 0.1  # part of the travel time that the frame spacing leaves unknown
MAX_TRAVEL_MS = 300_000.0
WINDOW_MS = 300_000.0
MIN_VEHICLES = 5
MAX_REJECTED = 0.3  # more than this, and those left are not a fair sample
MAX_WAITING = 1000
MAX_RECORDS = 5000


@dataclass(frozen=True, slots=True)
class Calibration:
    first: int  # positions in the list of lines
    second: int
    distance_m: float

    def __post_init__(self) -> None:
        if self.first == self.second:
            raise ValueError("choose two different lines")
        if self.first < 0 or self.second < 0:
            raise ValueError("no such line")
        if not MIN_DISTANCE_M <= self.distance_m <= MAX_DISTANCE_M:
            raise ValueError(f"the distance must be {MIN_DISTANCE_M:.0f} to {MAX_DISTANCE_M:.0f} m")

    def check(self, lines: Sequence[Line]) -> None:
        """Refuse lines that cannot be two places along one road."""
        if max(self.first, self.second) >= len(lines):
            raise ValueError("no such line")
        a, b = lines[self.first], lines[self.second]
        for line, other in ((a, b), (b, a)):
            sides = [signed_distance(line, p, 1.0) for p in (other.a, other.b)]
            if min(abs(s) for s in sides) < MIN_SEPARATION or sides[0] * sides[1] < 0:
                raise ValueError("the two lines must be apart and must not cross, even if extended")


class SpeedReason(StrEnum):
    NOT_CALIBRATED = "not_calibrated"
    NOT_ENOUGH_VEHICLES = "not_enough_vehicles"
    FRAME_RATE_TOO_LOW = "frame_rate_too_low"
    CALIBRATION_SUSPECT = "calibration_suspect"


class Rejection(StrEnum):
    TIMING = "timing"
    IMPLAUSIBLE = "implausible"


@dataclass(frozen=True, slots=True)
class Speed:
    average_kmh: float | None = None
    reason: SpeedReason | Issue | None = None
    vehicles: int = 0  # measured in the last five minutes
    rejected_timing: int = 0
    rejected_implausible: int = 0


@dataclass(frozen=True, slots=True)
class _Start:
    line: int
    crossed_ms: float
    within_ms: float


class SpeedEstimator:
    def __init__(self, calibration: Calibration | None) -> None:
        self.calibration = calibration
        self._waiting: OrderedDict[int, _Start] = OrderedDict()  # by temporary vehicle ID
        self._records: deque[tuple[float, float | Rejection]] = deque(maxlen=MAX_RECORDS)
        self.current = Speed(
            reason=SpeedReason.NOT_CALIBRATED
            if calibration is None
            else SpeedReason.NOT_ENOUGH_VEHICLES
        )

    @property
    def waiting(self) -> int:
        return len(self._waiting)

    def update(self, now: float, crossings: Sequence[Crossing], issues: Sequence[Issue]) -> Speed:
        if self.calibration is None:
            return self.current
        problem = first_blocking(issues, SPEED_BLOCKING)
        if problem is not None:
            # The lines may no longer be where they were measured.
            self._waiting.clear()
        else:
            for crossing in crossings:
                self._add(crossing, self.calibration)
        while self._waiting:
            start = next(iter(self._waiting.values()))
            if now - start.crossed_ms <= MAX_TRAVEL_MS and len(self._waiting) <= MAX_WAITING:
                break
            self._waiting.popitem(last=False)
        while self._records and now - self._records[0][0] > WINDOW_MS:
            self._records.popleft()
        self.current = self._summary(problem)
        return self.current

    def forget_vehicles(self) -> None:
        self._waiting.clear()

    def _add(self, crossing: Crossing, calibration: Calibration) -> None:
        if crossing.line not in (calibration.first, calibration.second):
            return
        start = self._waiting.pop(crossing.track_id, None)
        if start is None or start.line == crossing.line:
            self._waiting[crossing.track_id] = _Start(
                crossing.line, crossing.crossed_ms, crossing.within_ms
            )
            return
        found = measure(
            calibration.distance_m,
            abs(crossing.crossed_ms - start.crossed_ms),
            (start.within_ms + crossing.within_ms) / 2,
        )
        self._records.append((crossing.captured_ms, found))

    def _summary(self, problem: Issue | None) -> Speed:
        speeds = [found for _, found in self._records if not isinstance(found, Rejection)]
        rejected = Counter(found for _, found in self._records if isinstance(found, Rejection))
        timing, implausible = rejected[Rejection.TIMING], rejected[Rejection.IMPLAUSIBLE]
        reason: SpeedReason | Issue | None = problem
        if reason is None and len(self._records) < MIN_VEHICLES:
            reason = SpeedReason.NOT_ENOUGH_VEHICLES
        if reason is None and timing > MAX_REJECTED * len(self._records):
            reason = SpeedReason.FRAME_RATE_TOO_LOW  # the fastest vehicles are the ones missing
        if reason is None and implausible > MAX_REJECTED * len(self._records):
            reason = SpeedReason.CALIBRATION_SUSPECT
        if reason is None and len(speeds) < MIN_VEHICLES:
            reason = SpeedReason.NOT_ENOUGH_VEHICLES
        average = None if reason is not None else math.fsum(speeds) / len(speeds)
        return Speed(average, reason, len(speeds), timing, implausible)


def measure(distance_m: float, travel_ms: float, unknown_ms: float) -> float | Rejection:
    """km/h, or why it cannot be trusted. unknown_ms is how far the travel time may be wrong."""
    if travel_ms <= 0 or unknown_ms > MAX_TIMING_ERROR * travel_ms:
        return Rejection.TIMING
    kmh = distance_m / (travel_ms / 1000) * 3.6
    return kmh if MIN_KMH <= kmh <= MAX_KMH else Rejection.IMPLAUSIBLE
