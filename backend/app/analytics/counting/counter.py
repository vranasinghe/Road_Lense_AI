"""Count each tracked vehicle at most once per line. The rules are explained in docs/COUNTING.md."""

import math
from collections import OrderedDict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from enum import StrEnum

from app.analytics.counting.geometry import (
    Line,
    Point,
    Region,
    check_setup,
    crossing_point,
    in_regions,
    signed_distance,
)
from app.vision.types import MAX_GAP_MS, TrackedVehicle, VehicleClass

MAX_LINES = 4
MAX_REGIONS = 4
# Longer than the tracker can remember a hidden vehicle, so a returning ID is still known.
TRACK_MEMORY_MS = 10_000.0
MAX_TRACKS = 2000
_CLASS_ORDER = {vehicle_class: index for index, vehicle_class in enumerate(VehicleClass)}


class Direction(StrEnum):
    FORWARD = "forward"
    REVERSE = "reverse"


@dataclass(frozen=True, slots=True)
class Observation:
    track_id: int
    vehicle_class: VehicleClass
    confidence: float
    ground: Point
    box: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)  # the model's, 0 to 1


@dataclass(frozen=True, slots=True)
class Crossing:
    """One vehicle passing one line. Its number never repeats within a counting period."""

    number: int  # 1, 2, 3... in the order confirmed
    captured_ms: float  # capture time of the frame that confirmed it
    line: int  # position in the list of lines
    direction: Direction
    vehicle_class: VehicleClass
    class_share: float  # part of the track's weighted class votes that agreed, 0 to 1
    # Only for measuring speed between two lines. Never sent, logged or kept.
    crossed_ms: float = 0.0  # when the path met the line, estimated between two frames
    within_ms: float = 0.0  # time between those frames
    track_id: int = 0


@dataclass(slots=True)
class _LineState:
    side: int = 0  # last side the vehicle was clearly on; 0 means not known yet
    sign: int = 0  # side of its last position, however close to the line
    valid_place: bool = False  # last change of sign was between a and b, and in a region
    crossed_ms: float = 0.0  # when that change happened
    within_ms: float = 0.0
    counted: bool = False


@dataclass(slots=True)
class _Track:
    seen_ms: float
    ground: Point
    lines: list[_LineState]
    votes: dict[VehicleClass, float] = field(default_factory=dict)


def observe(vehicles: Iterable[TrackedVehicle], width: int, height: int) -> list[Observation]:
    """Take each vehicle's ground point, the bottom centre of its smoothed box, held inside."""
    observations = []
    for vehicle in vehicles:
        left, top, right, bottom = vehicle.detection.box
        shown = (left / width, top / height, right / width, bottom / height)
        left, _, right, bottom = vehicle.path_box
        x, y = (left + right) / 2 / width, bottom / height
        if not all(map(math.isfinite, (x, y, *shown))):
            continue
        observations.append(
            Observation(
                vehicle.track_id,
                vehicle.detection.vehicle_class,
                vehicle.detection.confidence,
                Point(_unit(x), _unit(y)),
                (_unit(shown[0]), _unit(shown[1]), _unit(shown[2]), _unit(shown[3])),
            )
        )
    return observations


def _unit(value: float) -> float:
    return min(max(value, 0.0), 1.0)


class LineCounter:
    def __init__(
        self, lines: Sequence[Line], dead_band: float, regions: Sequence[Region] = ()
    ) -> None:
        """dead_band is the distance, in picture heights, needed to be clearly on one side."""
        if len(lines) > MAX_LINES:
            raise ValueError(f"at most {MAX_LINES} lines are supported")
        if len(regions) > MAX_REGIONS:
            raise ValueError(f"at most {MAX_REGIONS} regions are supported")
        check_setup(lines, regions)
        if not 0 <= dead_band <= 0.1:
            raise ValueError("the dead band must be between 0 and 0.1")
        self.lines = tuple(lines)
        self.regions = tuple(regions)
        self._confirmed = 0
        self._band = dead_band
        self._tracks: OrderedDict[int, _Track] = OrderedDict()  # least recently seen first
        self._last_ms = -math.inf
        self._aspect: float | None = None

    @property
    def track_count(self) -> int:
        return len(self._tracks)

    def update(
        self, captured_ms: float, observations: Iterable[Observation], aspect: float
    ) -> list[Crossing]:
        """Advance one frame. A repeated or older frame changes nothing."""
        if not captured_ms > self._last_ms:
            return []
        self._last_ms = captured_ms
        if self._aspect is not None and abs(aspect / self._aspect - 1) > 0.01:
            # The picture changed shape, so earlier positions cannot be compared with new ones.
            for track in self._tracks.values():
                self._forget_sides(track)
        self._aspect = aspect
        crossings = []
        for seen in observations:
            crossings += self._advance(captured_ms, seen, aspect)
        self._expire(captured_ms)
        return crossings

    def _advance(self, now: float, seen: Observation, aspect: float) -> list[Crossing]:
        track = self._tracks.pop(seen.track_id, None)
        if track is None:
            track = _Track(now, seen.ground, [_LineState() for _ in self.lines])
        elif now - track.seen_ms > MAX_GAP_MS:
            self._forget_sides(track)  # nobody saw what happened in between
        self._tracks[seen.track_id] = track
        track.votes[seen.vehicle_class] = track.votes.get(seen.vehicle_class, 0.0) + seen.confidence
        crossings = []
        for index, (line, state) in enumerate(zip(self.lines, track.lines, strict=True)):
            if state.counted:
                continue
            sign = state.sign
            crossed = self._crossed(line, state, track.ground, seen.ground, aspect)
            if state.sign != sign and sign:
                before = abs(signed_distance(line, track.ground, aspect))
                after = abs(signed_distance(line, seen.ground, aspect))
                part = before / (before + after) if before + after else 1.0
                state.within_ms = now - track.seen_ms
                state.crossed_ms = track.seen_ms + part * state.within_ms
            if crossed:
                state.counted = True
                vehicle_class, share = _elect(track.votes)
                direction = Direction.FORWARD if state.sign > 0 else Direction.REVERSE
                self._confirmed += 1
                crossings.append(
                    Crossing(
                        self._confirmed,
                        now,
                        index,
                        direction,
                        vehicle_class,
                        share,
                        state.crossed_ms,
                        state.within_ms,
                        seen.track_id,
                    )
                )
        track.seen_ms, track.ground = now, seen.ground
        return crossings

    def _crossed(
        self, line: Line, state: _LineState, before: Point, now: Point, aspect: float
    ) -> bool:
        distance = signed_distance(line, now, aspect)
        sign = (distance > 0) - (distance < 0)
        if state.side and sign and sign != state.sign:
            state.sign = sign
            place = crossing_point(line, before, now, aspect)
            state.valid_place = place is not None and in_regions(self.regions, place)
        if abs(distance) <= self._band:
            return False  # too close to call
        if state.side and sign != state.side and state.valid_place:
            return True
        # First clear sighting, no change, or it passed outside the line or the regions.
        state.side = state.sign = sign
        return False

    @staticmethod
    def _forget_sides(track: _Track) -> None:
        track.lines = [_LineState(counted=state.counted) for state in track.lines]

    def _expire(self, now: float) -> None:
        while self._tracks:
            track = next(iter(self._tracks.values()))
            if now - track.seen_ms <= TRACK_MEMORY_MS and len(self._tracks) <= MAX_TRACKS:
                return
            self._tracks.popitem(last=False)


def _elect(votes: dict[VehicleClass, float]) -> tuple[VehicleClass, float]:
    """Confidence-weighted majority. A tie goes to the class listed first in VehicleClass."""
    winner = min(votes, key=lambda c: (-votes[c], _CLASS_ORDER[c]))
    total = sum(votes.values())
    return winner, votes[winner] / total if total > 0 else 0.0
