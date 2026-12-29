"""An explainable estimate of congestion from three image measurements.

Each measurement is scaled to 0..1 and the score is their weighted sum, 0 to 100:

    score = 100 * (occupancy weight * occupancy
                   + support * (stopped weight * stopped + slow weight * slow))

"support" stops one parked car from looking like a traffic jam. The numbers are reasoned starting
points. They have not been fitted to, or validated on, labelled traffic. See docs/ANALYTICS.md.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from app.analytics.features import Averages
from app.analytics.quality import Issue, first_blocking
from app.vision.types import MAX_GAP_MS


class Level(StrEnum):
    INSUFFICIENT_DATA = "insufficient_data"
    FREE_FLOW = "free_flow"
    LIGHT = "light"
    MODERATE = "moderate"
    HEAVY = "heavy"
    SEVERE = "severe"


LEVELS = (Level.FREE_FLOW, Level.LIGHT, Level.MODERATE, Level.HEAVY, Level.SEVERE)


class Reason(StrEnum):
    """Why there is no level, besides the blocking data problems."""

    NO_REGION = "no_region"
    NOT_ENOUGH_OBSERVED = "not_enough_observed"
    NO_VEHICLE_SEEN = "no_vehicle_seen"
    MOTION_UNKNOWN = "motion_unknown"


@dataclass(frozen=True, slots=True)
class CongestionSettings:
    window_ms: float = 30_000
    min_observed_ms: float = 15_000
    hold_ms: float = 5_000  # a new level must last this long
    margin: float = 3  # score points past a threshold before the level may change

    # Scores where light, moderate, heavy and severe begin.
    thresholds: tuple[float, float, float, float] = (20, 40, 60, 80)
    occupancy_weight: float = 0.3
    stopped_weight: float = 0.4
    slow_weight: float = 0.3

    # Measurements that scale to 0 and to 1.
    occupancy_range: tuple[float, float] = (0.05, 0.5)
    stopped_range: tuple[float, float] = (0.0, 0.8)
    motion_range: tuple[float, float] = (0.1, 1.0)  # vehicle sizes per second; slow scales to 1

    # Occupied share and average vehicles at which standing or slow vehicles count fully.
    support_occupancy: float = 0.1
    support_vehicles: float = 3
    min_measured_share: float = 0.3  # of vehicle sightings, those with a known motion

    def __post_init__(self) -> None:
        def require(ok: bool, message: str) -> None:
            if not ok:
                raise ValueError(message)

        weights = (self.occupancy_weight, self.stopped_weight, self.slow_weight)
        require(all(w >= 0 for w in weights), "weights cannot be negative")
        require(math.isclose(sum(weights), 1, abs_tol=1e-6), "the weights must add up to 1")
        edges = (0.0, *self.thresholds, 100.0)
        require(
            all(b - a > 2 * self.margin for a, b in zip(edges, edges[1:], strict=False)),
            "thresholds must rise from 0 to 100, more than two margins apart",
        )
        for low, high in (self.occupancy_range, self.stopped_range, self.motion_range):
            require(0 <= low < high, "each range must start at 0 or more and rise")
        require(self.margin >= 0 and self.hold_ms >= 0, "margin and hold cannot be negative")
        require(
            0 < self.min_observed_ms <= self.window_ms <= 300_000,
            "the window must be up to 300 s and hold the minimum observation",
        )
        require(self.support_occupancy > 0 and self.support_vehicles > 0, "support must be above 0")
        require(0 <= self.min_measured_share <= 1, "a share is between 0 and 1")


class FactorName(StrEnum):
    OCCUPANCY = "occupancy"
    STOPPED_RATIO = "stopped_ratio"
    RELATIVE_MOTION = "relative_motion"


@dataclass(frozen=True, slots=True)
class Factor:
    name: FactorName
    value: float | None  # as measured
    scaled: float  # 0 to 1, where 1 is most congested
    weight: float
    points: float  # what it adds to the score


@dataclass(frozen=True, slots=True)
class Congestion:
    level: Level
    reason: Issue | Reason | None = None  # only without a level
    score: float | None = None
    support: float | None = None
    factors: tuple[Factor, ...] = ()
    observed_ms: float = 0.0
    since_ms: float | None = None  # when this level began


def assess(measured: Averages, settings: CongestionSettings) -> Congestion:
    """The score and its parts, without smoothing. The caller has checked the data quality."""
    nearly_empty = measured.vehicles < 0.5
    known = measured.measured_samples >= settings.min_measured_share * measured.vehicle_samples
    if measured.covered is None or (not known and not nearly_empty):
        return Congestion(
            Level.INSUFFICIENT_DATA, Reason.MOTION_UNKNOWN, observed_ms=measured.observed_ms
        )
    s = settings
    occupancy = _scale(measured.covered, *s.occupancy_range)
    stopped = _scale(measured.stopped_ratio or 0.0, *s.stopped_range)
    slow = 0.0 if measured.motion is None else 1 - _scale(measured.motion, *s.motion_range)
    support = min(
        measured.covered / s.support_occupancy, measured.vehicles / s.support_vehicles, 1.0
    )
    factors = (
        Factor(
            FactorName.OCCUPANCY,
            measured.covered,
            occupancy,
            s.occupancy_weight,
            100 * s.occupancy_weight * occupancy,
        ),
        Factor(
            FactorName.STOPPED_RATIO,
            measured.stopped_ratio,
            stopped,
            s.stopped_weight,
            100 * s.stopped_weight * stopped * support,
        ),
        Factor(
            FactorName.RELATIVE_MOTION,
            measured.motion,
            slow,
            s.slow_weight,
            100 * s.slow_weight * slow * support,
        ),
    )
    score = sum(f.points for f in factors)
    return Congestion(
        LEVELS[sum(score >= t for t in s.thresholds)],
        None,
        score,
        support,
        factors,
        measured.observed_ms,
    )


def _scale(value: float, low: float, high: float) -> float:
    return min(max((value - low) / (high - low), 0.0), 1.0)


class CongestionEstimator:
    """Adds the data checks, and keeps the level from jumping back and forth."""

    def __init__(self, settings: CongestionSettings) -> None:
        self.settings = settings
        self.current = Congestion(Level.INSUFFICIENT_DATA, Issue.INSUFFICIENT_FRAMES)
        self.usable_since = -math.inf  # samples from before the last blocking problem are not used
        self._pending: tuple[Level, float] | None = None
        self._last_ms: float | None = None

    def blocked(self, now: float, issues: Sequence[Issue]) -> Issue | None:
        """Call on every frame, so that no bad sample enters the window later."""
        problem = first_blocking(issues)
        if problem is not None:
            self.usable_since = now
        return problem

    def update(
        self,
        now: float,
        measured: Averages,
        problem: Issue | None,
        has_region: bool,
        any_vehicle: bool,
    ) -> Congestion:
        reason: Issue | Reason | None = None
        if not has_region:
            reason = Reason.NO_REGION
        elif problem is not None:
            reason = problem
        elif measured.observed_ms < self.settings.min_observed_ms:
            reason = Reason.NOT_ENOUGH_OBSERVED
        elif not any_vehicle:
            # An empty road and a camera that sees no road look the same.
            reason = Reason.NO_VEHICLE_SEEN
        found = (
            assess(measured, self.settings)
            if reason is None
            else Congestion(Level.INSUFFICIENT_DATA, reason, observed_ms=measured.observed_ms)
        )
        level = self._settle(now, found)
        changed = level is not self.current.level
        since = now if changed or self.current.since_ms is None else self.current.since_ms
        self.current = Congestion(
            level,
            found.reason,
            found.score,
            found.support,
            found.factors,
            found.observed_ms,
            since,
        )
        self._last_ms = now
        return self.current

    def _settle(self, now: float, found: Congestion) -> Level:
        """The level to show: the current one, until another is clear and lasting."""
        shown = self.current.level
        if self._last_ms is not None and now - self._last_ms > MAX_GAP_MS:
            self._pending = None
        if found.score is None or shown is Level.INSUFFICIENT_DATA:
            self._pending = None
            return found.level
        index = LEVELS.index(shown)
        edges = (-math.inf, *self.settings.thresholds, math.inf)
        margin = self.settings.margin
        if edges[index] - margin <= found.score < edges[index + 1] + margin:
            self._pending = None
            return shown
        rising = found.score >= edges[index + 1]
        if self._pending is None or (LEVELS.index(self._pending[0]) > index) != rising:
            self._pending = (found.level, now)
        if now - self._pending[1] < self.settings.hold_ms:
            return shown
        self._pending = None
        return found.level
