"""The congestion formula and its state changes, on SYNTHETIC measurements."""

import pytest

from app.analytics.congestion import (
    LEVELS,
    CongestionEstimator,
    CongestionSettings,
    Level,
    Reason,
    assess,
)
from app.analytics.features import Averages
from app.analytics.quality import Issue

S = CongestionSettings()


def measured(covered=0.3, stopped=0.0, motion=1.5, vehicles=6.0, share=1.0, observed=30_000):
    samples = round(vehicles * 60)
    return Averages(observed, vehicles, samples, round(samples * share), covered, stopped, motion)


JAM = measured(0.5, 1.0, 0.0, 10)
FREE = measured(0.05, 0.0, 1.5, 3)


# Formula


def test_the_score_is_the_sum_of_its_factors():
    # occupancy (0.275-0.05)/0.45 = 0.5; stopped 0.4/0.8 = 0.5; slow 1-(0.55-0.1)/0.9 = 0.5
    found = assess(measured(0.275, 0.4, 0.55), S)
    assert [round(f.scaled, 6) for f in found.factors] == [0.5, 0.5, 0.5]
    assert [round(f.points, 6) for f in found.factors] == [15, 20, 15]
    assert found.score == pytest.approx(50)
    assert found.level is Level.MODERATE


def test_the_extremes_are_0_and_100():
    assert assess(JAM, S).score == pytest.approx(100)
    assert assess(FREE, S).score == pytest.approx(0)


@pytest.mark.parametrize(
    ("score", "level"),
    [(0, 0), (19.9, 0), (20, 1), (39.9, 1), (40, 2), (59.9, 2), (60, 3), (79.9, 3), (80, 4)],
)
def test_levels_begin_at_their_thresholds(score, level):
    only_occupancy = CongestionSettings(occupancy_weight=1, stopped_weight=0, slow_weight=0)
    covered = 0.05 + 0.45 * (score + 1e-9) / 100
    assert assess(measured(covered), only_occupancy).level is LEVELS[level]


def test_many_moving_vehicles_are_not_congestion():
    """However many there are, vehicles that move freely cannot pass "light"."""
    for vehicles in (5, 50, 500):
        found = assess(measured(0.9, 0.0, 1.5, vehicles), S)
        assert found.score == pytest.approx(30)
        assert found.level is Level.LIGHT


def test_the_number_of_vehicles_alone_never_raises_the_score():
    few, many = (assess(measured(vehicles=n), S).score for n in (3, 300))
    assert few == many


def test_one_parked_car_is_not_a_traffic_jam():
    found = assess(measured(0.03, 1.0, 0.0, 1), S)
    assert found.support == pytest.approx(0.3)
    assert found.level is Level.LIGHT or found.level is Level.FREE_FLOW
    assert assess(measured(0.4, 1.0, 0.0, 1), S).score < 50  # even one that fills the view


def test_every_factor_can_only_raise_the_score():
    base = assess(measured(0.2, 0.3, 0.6), S).score
    assert assess(measured(0.3, 0.3, 0.6), S).score > base
    assert assess(measured(0.2, 0.5, 0.6), S).score > base
    assert assess(measured(0.2, 0.3, 0.3), S).score > base


def test_unknown_motion_gives_no_level():
    found = assess(measured(share=0.2, stopped=None, motion=None), S)
    assert (found.level, found.reason) == (Level.INSUFFICIENT_DATA, Reason.MOTION_UNKNOWN)
    assert found.score is None


def test_an_empty_road_is_free_flow():
    found = assess(Averages(30_000, 0, 0, 0, 0.0, None, None), S)
    assert (found.level, found.score) == (Level.FREE_FLOW, 0)
    assert [f.value for f in found.factors] == [0.0, None, None]


# Settings


@pytest.mark.parametrize(
    "bad",
    [
        {"occupancy_weight": 0.5},
        {"occupancy_weight": -0.1, "stopped_weight": 0.8},
        {"thresholds": (40, 20, 60, 80)},
        {"thresholds": (20, 24, 60, 80)},
        {"thresholds": (20, 40, 60, 100)},
        {"motion_range": (1.0, 1.0)},
        {"occupancy_range": (-0.1, 0.5)},
        {"window_ms": 10_000},
        {"window_ms": 400_000},
        {"min_observed_ms": 0},
        {"hold_ms": -1},
        {"support_vehicles": 0},
        {"min_measured_share": 2},
    ],
)
def test_unusable_settings_are_refused(bad):
    with pytest.raises(ValueError):
        CongestionSettings(**bad)


# Over time


class Watch:
    def __init__(self, settings=S):
        self.estimator, self.now = CongestionEstimator(settings), 0

    def see(self, what, seconds=0.5, problem=None, region=True, any_vehicle=True):
        for _ in range(round(seconds * 2)):
            self.now += 500
            if problem:
                self.estimator.blocked(self.now, [problem])
            found = self.estimator.update(self.now, what, problem, region, any_vehicle)
        return found


def test_the_first_level_is_shown_at_once():
    watch = Watch()
    assert watch.estimator.current.level is Level.INSUFFICIENT_DATA
    assert watch.see(JAM).level is Level.SEVERE


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"region": False}, Reason.NO_REGION),
        ({"problem": Issue.CAMERA_MOVING}, Issue.CAMERA_MOVING),
        ({"any_vehicle": False}, Reason.NO_VEHICLE_SEEN),
    ],
)
def test_missing_conditions_are_named(changes, reason):
    found = Watch().see(JAM, **changes)
    assert (found.level, found.reason, found.score) == (Level.INSUFFICIENT_DATA, reason, None)


def test_too_little_observation_gives_no_level():
    found = Watch().see(measured(observed=14_999))
    assert found.reason is Reason.NOT_ENOUGH_OBSERVED
    assert Watch().see(measured(observed=15_000)).level is not Level.INSUFFICIENT_DATA


def test_a_new_level_must_last():
    watch = Watch()
    watch.see(FREE)
    assert watch.see(JAM, 4.5).level is Level.FREE_FLOW
    assert watch.see(JAM, 1).level is Level.SEVERE


def test_a_short_peak_changes_nothing_but_the_score():
    watch = Watch()
    watch.see(FREE)
    found = watch.see(JAM, 3)
    assert (found.level, found.score) == (Level.FREE_FLOW, pytest.approx(100))
    watch.see(FREE, 1)
    assert watch.see(JAM, 4.5).level is Level.FREE_FLOW  # the wait starts again


def test_a_score_near_a_threshold_does_not_flicker():
    settings = CongestionSettings(occupancy_weight=1, stopped_weight=0, slow_weight=0)

    def scoring(score):
        return measured(0.05 + 0.45 * score / 100)

    watch = Watch(settings)
    assert watch.see(scoring(41)).level is Level.MODERATE
    for _ in range(20):
        assert watch.see(scoring(38), 5).level is Level.MODERATE
        assert watch.see(scoring(42), 5).level is Level.MODERATE
    assert watch.see(scoring(36), 6).level is Level.LIGHT
    assert watch.see(scoring(42), 6).level is Level.LIGHT
    assert watch.see(scoring(44), 6).level is Level.MODERATE


def test_since_is_when_the_level_began():
    watch = Watch()
    watch.see(FREE, 10)
    assert watch.estimator.current.since_ms == 500
    watch.see(JAM, 10)
    assert watch.estimator.current.since_ms == 15_500


def test_a_problem_withdraws_the_level_at_once_and_old_samples_are_not_used():
    watch = Watch()
    watch.see(JAM, 5)
    assert watch.see(JAM, problem=Issue.CAMERA_MOVED).level is Level.INSUFFICIENT_DATA
    assert watch.estimator.usable_since == watch.now


def test_minor_problems_do_not_block():
    estimator = CongestionEstimator(S)
    assert estimator.blocked(1000, [Issue.LOW_FPS, Issue.CAMERA_DRIFTED]) is None
    assert estimator.usable_since < 0


def test_a_gap_restarts_the_wait_for_a_new_level():
    watch = Watch()
    watch.see(FREE)
    watch.see(JAM, 4)
    watch.now += 60_000
    assert watch.see(JAM, 3).level is Level.FREE_FLOW
