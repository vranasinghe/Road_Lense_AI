"""Calibrated speed on SYNTHETIC vehicles with a known speed. It proves the arithmetic only."""

import pytest

from app.analytics.counting.counter import Crossing, Direction, LineCounter, Observation
from app.analytics.counting.geometry import Line, Point
from app.analytics.quality import Issue
from app.analytics.speed import (
    MAX_WAITING,
    MIN_VEHICLES,
    Calibration,
    Rejection,
    SpeedEstimator,
    SpeedReason,
    measure,
)
from app.vision.types import VehicleClass

TOP = Line(Point(0.1, 0.3), Point(0.9, 0.3), "Top")
BOTTOM = Line(Point(0.1, 0.7), Point(0.9, 0.7), "Bottom")
CALIBRATION = Calibration(0, 1, 20)


def crossing(track_id, line, at_ms, within_ms=33, confirmed_ms=None):
    return Crossing(
        1, confirmed_ms or at_ms, line, Direction.FORWARD, VehicleClass.CAR, 1.0,
        at_ms, within_ms, track_id,
    )  # fmt: skip


class Watch:
    def __init__(self, calibration=CALIBRATION):
        self.estimator, self.now = SpeedEstimator(calibration), 0

    def drive(self, count=1, travel_ms=1000, within_ms=33, first=0, second=1):
        for _ in range(count):
            self.now += 10_000
            vehicle = self.now
            start = [crossing(vehicle, first, self.now, within_ms)]
            self.estimator.update(self.now, start, [])
            end = [crossing(vehicle, second, self.now + travel_ms, within_ms)]
            result = self.estimator.update(self.now + travel_ms, end, [])
        return result


# Formula


def test_distance_over_time():
    assert measure(20, 1000, 0) == pytest.approx(72)  # 20 m in 1 s
    assert measure(100, 7200, 33) == pytest.approx(50)


@pytest.mark.parametrize(
    ("distance", "travel", "unknown", "why"),
    [
        (20, 0, 0, Rejection.TIMING),
        (20, -5, 0, Rejection.TIMING),
        (20, 300, 33, Rejection.TIMING),  # 11% unknown
        (20, 200_000, 33, Rejection.IMPLAUSIBLE),  # 0.4 km/h
        (500, 2000, 33, Rejection.IMPLAUSIBLE),  # 900 km/h
    ],
)
def test_untrustworthy_measurements_are_refused(distance, travel, unknown, why):
    assert measure(distance, travel, unknown) is why


def test_the_plausible_limits_are_inclusive():
    assert measure(200, 3600, 0) == pytest.approx(200)
    assert measure(5, 6000, 0) == pytest.approx(3)


# Calibration


@pytest.mark.parametrize(
    "bad", [(0, 0, 20), (0, 1, 4.9), (0, 1, 501), (-1, 1, 20), (0, 1, float("nan"))]
)
def test_an_impossible_calibration_is_refused(bad):
    with pytest.raises(ValueError):
        Calibration(*bad)


@pytest.mark.parametrize(
    "other",
    [
        Line(Point(0.1, 0.2), Point(0.9, 0.8)),  # crosses
        Line(Point(0.1, 0.32), Point(0.9, 0.32)),  # nearly the same place
        Line(Point(0.5, 0.35), Point(0.5, 0.9)),  # would cross if extended
    ],
)
def test_lines_that_cannot_be_two_places_on_a_road_are_refused(other):
    with pytest.raises(ValueError, match="apart"):
        CALIBRATION.check([TOP, other])


def test_a_missing_line_is_refused():
    with pytest.raises(ValueError, match="no such line"):
        CALIBRATION.check([TOP])
    CALIBRATION.check([TOP, BOTTOM])


# Estimate


def test_without_calibration_there_is_never_a_speed():
    found = Watch(None).drive(50)
    assert (found.average_kmh, found.reason) == (None, SpeedReason.NOT_CALIBRATED)
    assert found.vehicles == 0


def test_the_average_needs_enough_vehicles():
    watch = Watch()
    found = watch.drive(MIN_VEHICLES - 1)
    assert (found.average_kmh, found.reason) == (None, SpeedReason.NOT_ENOUGH_VEHICLES)
    found = watch.drive()
    assert (found.average_kmh, found.reason) == (pytest.approx(72), None)


def test_both_ways_are_measured():
    watch = Watch()
    watch.drive(3)
    found = watch.drive(3, travel_ms=2000, first=1, second=0)
    assert found.average_kmh == pytest.approx((72 * 3 + 36 * 3) / 6)


def test_vehicles_that_cross_one_line_only_give_nothing():
    watch = Watch()
    for i in range(20):
        found = watch.estimator.update(i * 100, [crossing(i, 0, i * 100)], [])
    assert found.vehicles == 0


def test_a_third_line_is_ignored():
    estimator = SpeedEstimator(CALIBRATION)
    estimator.update(0, [crossing(1, 2, 0)], [])
    assert estimator.waiting == 0


def test_too_few_frames_withhold_the_average_instead_of_leaving_out_the_fastest():
    """At 5 FPS, fast vehicles cannot be timed. Averaging the slow ones would mislead."""
    watch = Watch()
    watch.drive(5, travel_ms=4000, within_ms=200)
    found = watch.drive(4, travel_ms=800, within_ms=200)
    assert (found.vehicles, found.rejected_timing) == (5, 4)
    assert (found.average_kmh, found.reason) == (None, SpeedReason.FRAME_RATE_TOO_LOW)


def test_mostly_impossible_speeds_mean_the_distance_is_wrong():
    watch = Watch(Calibration(0, 1, 200))
    found = watch.drive(6)  # 720 km/h
    assert (found.reason, found.rejected_implausible) == (SpeedReason.CALIBRATION_SUSPECT, 6)


@pytest.mark.parametrize(
    "issue", [Issue.CAMERA_MOVING, Issue.CAMERA_DRIFTED, Issue.CAMERA_UNCHECKED]
)
def test_a_moved_or_unchecked_camera_makes_speed_unavailable(issue):
    watch = Watch()
    watch.drive(10)
    watch.estimator.update(watch.now, [crossing(-1, 0, watch.now)], [])
    found = watch.estimator.update(watch.now + 1000, [], [issue])
    assert (found.average_kmh, found.reason) == (None, issue)
    assert watch.estimator.waiting == 0


def test_old_measurements_leave_the_average():
    watch = Watch()
    watch.drive(10)
    watch.now += 300_000
    found = watch.drive(5, travel_ms=2000)
    assert found.average_kmh == pytest.approx(36)


def test_vehicles_waiting_for_the_second_line_are_bounded():
    estimator = SpeedEstimator(CALIBRATION)
    for i in range(MAX_WAITING + 500):
        estimator.update(i, [crossing(i, 0, i)], [])
    assert estimator.waiting == MAX_WAITING
    estimator.update(1_000_000, [], [])
    assert estimator.waiting == 0


@pytest.mark.parametrize("fps", [10, 15, 30])
def test_through_the_counter_the_known_speed_comes_back(fps):
    """0.4 of the picture is 20 m here, and each vehicle does so in 1.44 s: 50 km/h."""
    counter, estimator = LineCounter([TOP, BOTTOM], 0.01), SpeedEstimator(CALIBRATION)
    now = 0.0
    for vehicle in range(6):
        for i in range(round(3 * fps)):
            now += 1000 / fps
            y = 0.1 + 0.013 * vehicle + 0.4 / 1.44 * i / fps
            seen = [Observation(vehicle, VehicleClass.CAR, 0.9, Point(0.5, min(y, 1)))]
            found = estimator.update(now, counter.update(now, seen, 16 / 9), [])
    assert found.vehicles == 6
    assert found.average_kmh == pytest.approx(50, rel=0.001)
