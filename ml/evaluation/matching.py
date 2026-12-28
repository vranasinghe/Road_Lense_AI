"""Match counted crossings to labelled ones and score them.

A match needs the same line and direction, and times at most 1 s apart. Each event is used once.
"""

from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass

from app.analytics.counting.counter import Direction
from app.vision.types import VehicleClass

TOLERANCE_MS = 1000.0


@dataclass(frozen=True, slots=True)
class Event:
    time_ms: float
    line: int
    direction: Direction
    vehicle_class: VehicleClass


@dataclass(frozen=True, slots=True)
class Score:
    labelled: int
    counted: int
    matched: int
    same_class: int  # among matches
    matched_any_direction: int  # matches when direction is ignored
    same_direction: int  # among those

    @property
    def false_positives(self) -> int:
        return self.counted - self.matched

    @property
    def false_negatives(self) -> int:
        return self.labelled - self.matched

    @property
    def precision(self) -> float | None:
        return _ratio(self.matched, self.counted)

    @property
    def recall(self) -> float | None:
        return _ratio(self.matched, self.labelled)

    @property
    def f1(self) -> float | None:
        return _ratio(2 * self.matched, self.counted + self.labelled)

    @property
    def count_error(self) -> float | None:
        """Absolute error of the total, as a share of the labelled total."""
        return _ratio(abs(self.counted - self.labelled), self.labelled)

    @property
    def class_accuracy(self) -> float | None:
        return _ratio(self.same_class, self.matched)

    @property
    def direction_accuracy(self) -> float | None:
        return _ratio(self.same_direction, self.matched_any_direction)


def _ratio(part: int, whole: int) -> float | None:
    return part / whole if whole else None


def score(counted: Sequence[Event], labelled: Sequence[Event]) -> Score:
    strict = match(counted, labelled)
    loose = _match(counted, labelled, lambda e: (e.line,))
    return Score(
        labelled=len(labelled),
        counted=len(counted),
        matched=len(strict),
        same_class=sum(c.vehicle_class is t.vehicle_class for c, t in strict),
        matched_any_direction=len(loose),
        same_direction=sum(c.direction is t.direction for c, t in loose),
    )


def match(counted: Iterable[Event], labelled: Iterable[Event]) -> list[tuple[Event, Event]]:
    """Pairs of the same line and direction, at most 1 s apart."""
    return _match(counted, labelled, lambda e: (e.line, e.direction))


def _match(
    counted: Iterable[Event], labelled: Iterable[Event], group: Callable[[Event], object]
) -> list[tuple[Event, Event]]:
    """Pair events in time order, which gives the most possible matches in each group."""
    groups: dict[object, tuple[list[Event], list[Event]]] = defaultdict(lambda: ([], []))
    for event in counted:
        groups[group(event)][0].append(event)
    for event in labelled:
        groups[group(event)][1].append(event)
    pairs = []
    for found, truth in groups.values():
        found.sort(key=lambda e: e.time_ms)
        truth.sort(key=lambda e: e.time_ms)
        i = j = 0
        while i < len(found) and j < len(truth):
            gap = found[i].time_ms - truth[j].time_ms
            if abs(gap) <= TOLERANCE_MS:
                pairs.append((found[i], truth[j]))
                i, j = i + 1, j + 1
            elif gap < 0:
                i += 1
            else:
                j += 1
    return pairs
