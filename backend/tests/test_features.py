"""Traffic features on SYNTHETIC scripted vehicles, where the right answer is known exactly."""

import math

import pytest

from app.analytics.counting.counter import Observation
from app.analytics.counting.geometry import Point, Region
from app.analytics.features import (
    CoverageGrid,
    TrafficFeatures,
    longest_queue,
    median,
)
from app.vision.types import MAX_GAP_MS, VehicleClass

LEFT_HALF = Region((Point(0, 0), Point(0.5, 0), Point(0.5, 1), Point(0, 1)))


def vehicle(track_id, x, y, size=0.1):
    """A square box, size picture heights wide and high, in a square picture."""
    box = (x - size / 2, y - size, x + size / 2, y)
    return Observation(track_id, VehicleClass.CAR, 0.9, Point(x, y), box)


class Road:
    def __init__(self, regions=(), step_ms=100):
        self.features = TrafficFeatures(regions)
        self.now, self.step = 0, step_ms

    def frame(self, *seen, after=None, aspect=1.0):
        self.now += after or self.step
        return self.features.update(self.now, seen, aspect)

    def run(self, seconds, place):
        """place(t) gives the vehicles t seconds after the start of this run."""
        for i in range(round(seconds * 1000 / self.step)):
            self.frame(*place(i * self.step / 1000))
        return self.features


# Covered area


def test_overlapping_boxes_cover_their_area_once():
    grid = CoverageGrid(())
    box = (0.25, 0.25, 0.75, 0.75)
    assert grid.covered([box]) == pytest.approx(0.25)
    assert grid.covered([box] * 5) == pytest.approx(0.25)
    assert grid.covered([box, (0.5, 0.25, 1, 0.75)]) == pytest.approx(0.375)


def test_covered_area_is_a_share_of_the_region_only():
    grid = CoverageGrid([LEFT_HALF])
    assert grid.covered([(0, 0, 1, 0.5)]) == pytest.approx(0.5)
    assert grid.covered([(0.5, 0, 1, 1)]) == 0
    assert grid.covered([(0, 0, 1, 1)]) == 1


@pytest.mark.parametrize("box", [(0.5, 0.5, 0.5, 0.9), (0.9, 0.9, 0.1, 0.1), (0.2, 0.3, 0.2, 0.3)])
def test_an_empty_or_reversed_box_covers_nothing(box):
    assert CoverageGrid(()).covered([box]) == 0


def test_no_boxes_cover_nothing():
    assert CoverageGrid(()).covered([]) == 0


# Motion


@pytest.mark.parametrize("step_ms", [33, 100, 200])
def test_motion_is_in_vehicle_sizes_per_second_whatever_the_frame_rate(step_ms):
    road = Road(step_ms=step_ms)
    features = road.run(3, lambda t: [vehicle(1, 0.5, 0.2 + 0.2 * t)])
    assert features.averages(1000).motion == pytest.approx(2.0, rel=0.02)


def test_a_near_and_a_far_vehicle_at_the_same_speed_measure_the_same():
    """The far one is a quarter of the size and moves a quarter as far on screen."""
    features = Road().run(
        3, lambda t: [vehicle(1, 0.3, 0.2 + 0.2 * t, 0.2), vehicle(2, 0.7, 0.2 + 0.05 * t, 0.05)]
    )
    latest = features.latest
    assert latest.measured == 2
    assert latest.motion_sum == pytest.approx(2 * 1.0, rel=0.02)


def test_a_wide_picture_does_not_change_sideways_motion():
    """Distances are in picture heights, so x counts for more in a wide picture."""
    features = TrafficFeatures(())
    for i in range(30):
        x = 0.2 + 0.01 * i
        box = (x - 0.025, 0.4, x + 0.025, 0.5)  # 0.1 by 0.1 picture heights at aspect 2
        seen = Observation(1, VehicleClass.CAR, 0.9, Point(x, 0.5), box)
        features.update(i * 100 + 1, [seen], 2.0)
    assert features.averages(1000).motion == pytest.approx(2.0, rel=0.02)


def test_motion_is_unknown_until_a_vehicle_has_been_followed_long_enough():
    road = Road()
    for _ in range(3):
        road.frame(vehicle(1, 0.5, 0.5))
    averages = road.features.averages(10_000)
    assert (averages.motion, averages.stopped_ratio) == (None, None)
    assert averages.vehicle_samples > 0


def test_a_vehicle_cut_off_by_the_edge_is_not_called_stopped():
    """Its box ends at the border, so the visible part barely moves while it drives on."""
    features = Road().run(5, lambda t: [vehicle(1, 0.5, 1.0)])
    assert features.latest.vehicles == 1
    assert features.latest.measured == features.latest.stopped == 0


# Stopped


def test_a_vehicle_is_stopped_after_two_still_seconds():
    road = Road()
    road.run(1.5, lambda t: [vehicle(1, 0.5, 0.5)])
    assert road.features.latest.stopped == 0
    road.run(1.5, lambda t: [vehicle(1, 0.5, 0.5)])
    assert road.features.latest.stopped == 1


def test_a_shaking_box_is_still_stopped():
    shake = [0, 0.004, -0.003, 0.002, -0.004]
    features = Road().run(6, lambda t: [vehicle(1, 0.5, 0.5 + shake[round(t * 10) % 5])])
    assert features.latest.stopped == 1


def test_a_stopped_vehicle_that_drives_off_is_moving_again():
    road = Road()
    road.run(5, lambda t: [vehicle(1, 0.5, 0.3)])
    assert road.features.latest.stopped == 1
    road.run(2, lambda t: [vehicle(1, 0.5, 0.3 + 0.1 * t)])
    assert road.features.latest.stopped == 0


def test_creeping_traffic_is_not_stopped_but_a_stopped_one_that_creeps_stays_stopped():
    """0.18 sizes per second is between the two limits, so the state does not flicker."""
    creep = 0.018
    assert Road().run(5, lambda t: [vehicle(1, 0.5, 0.3 + creep * t)]).latest.stopped == 0
    road = Road()
    road.run(5, lambda t: [vehicle(1, 0.5, 0.3)])
    road.run(5, lambda t: [vehicle(1, 0.5, 0.3 + creep * t)])
    assert road.features.latest.stopped == 1


def test_the_stopped_ratio_weighs_vehicles_by_time_present():
    features = Road().run(10, lambda t: [vehicle(1, 0.3, 0.5), vehicle(2, 0.7, 0.1 + 0.08 * t)])
    assert features.averages(4000).stopped_ratio == pytest.approx(0.5)


# Regions, averages, gaps


def test_only_vehicles_in_a_region_are_measured():
    features = Road([LEFT_HALF]).run(
        5, lambda t: [vehicle(1, 0.25, 0.5), vehicle(2, 0.75, 0.5), vehicle(3, 0.8, 0.5)]
    )
    assert features.latest.vehicles == features.latest.stopped == 1


def test_ratios_without_vehicles_are_unknown_not_zero():
    averages = Road().run(5, lambda t: []).averages(10_000)
    assert (averages.stopped_ratio, averages.motion) == (None, None)
    assert (averages.covered, averages.vehicles) == (0, 0)


def test_nothing_is_known_before_the_first_frame():
    features = TrafficFeatures(())
    assert features.latest is None
    assert features.averages(10_000).covered is None


def test_a_gap_is_not_observed_time():
    road = Road()
    road.run(5, lambda t: [])
    road.frame(after=MAX_GAP_MS + 1)
    road.run(5, lambda t: [])
    assert road.features.averages(60_000).observed_ms == pytest.approx(9900, abs=600)


def test_averages_can_leave_out_what_came_before():
    road = Road()
    road.run(5, lambda t: [vehicle(1, 0.5, 0.5)])
    since = road.now
    road.run(5, lambda t: [])
    assert road.features.averages(60_000).vehicles > 0.4
    assert road.features.averages(60_000, since).vehicles == 0


def test_a_turned_picture_forgets_old_positions():
    road = Road()
    road.run(5, lambda t: [vehicle(1, 0.5, 0.5)])
    for _ in range(5):
        road.frame(vehicle(1, 0.5, 0.5), aspect=0.5)
    assert road.features.latest.stopped == 0


# Dwell


def test_dwell_time_runs_from_entry_to_exit():
    road = Road([LEFT_HALF])
    road.run(1, lambda t: [vehicle(1, 0.7, 0.5)])
    road.run(4, lambda t: [vehicle(1, 0.3, 0.5)])
    assert road.features.dwell.current_longest_ms == pytest.approx(3900, abs=500)
    road.run(1, lambda t: [vehicle(1, 0.7, 0.5)])
    dwell = road.features.dwell
    assert dwell.current_longest_ms is None
    assert (dwell.completed, dwell.completed_median_ms) == (1, 4000)


def test_a_vehicle_that_vanishes_ends_its_stay_when_last_seen():
    road = Road()
    road.run(3, lambda t: [vehicle(1, 0.5, 0.5)])
    road.run(4, lambda t: [])
    assert road.features.dwell.completed_median_ms == 2900
    assert road.features.track_count == 0


def test_missed_sightings_are_reported():
    road = Road()
    road.frame(vehicle(1, 0.5, 0.5))
    road.frame()
    road.frame()
    assert road.frame(vehicle(1, 0.5, 0.5))[2] == 2
    assert road.frame(vehicle(1, 0.5, 0.5))[2] == 0


# Queues


def test_a_queue_is_the_largest_group_of_close_stopped_vehicles():
    row = [(0.5, 0.2 + 0.15 * i, 0.1) for i in range(4)]
    queue = longest_queue([*row, (0.05, 0.9, 0.1), (0.05, 0.05, 0.1), (0.1, 0.05, 0.1)])
    assert queue.vehicles == 4
    assert queue.extent == pytest.approx(0.45)


@pytest.mark.parametrize("places", [[], [(0.5, 0.5, 0.1)], [(0.1, 0.1, 0.05), (0.9, 0.9, 0.05)]])
def test_single_vehicles_are_not_a_queue(places):
    assert longest_queue(places).vehicles == 0


def test_moving_vehicles_are_not_in_a_queue():
    features = Road().run(4, lambda t: [vehicle(i, 0.2 * i, 0.1 + 0.1 * t) for i in range(1, 5)])
    assert features.queue.vehicles == 0


@pytest.mark.parametrize(("values", "middle"), [([], None), ([3], 3), ([5, 1], 3), ([9, 1, 2], 2)])
def test_median(values, middle):
    assert median(values) == middle


def test_memory_stays_bounded_over_hours():
    road = Road(step_ms=500)
    for i in range(3 * 3600 * 2):
        road.frame(vehicle(i // 4, 0.5, 0.5), vehicle(-1, 0.2, 0.5))
    features = road.features
    assert features.track_count <= 4
    assert len(features._samples) <= 601
    assert len(features._completed) <= 200
    assert math.isfinite(features.averages(30_000).covered)
