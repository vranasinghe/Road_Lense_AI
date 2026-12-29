"""Counting rules on SYNTHETIC scripted paths, where the right answer is known exactly."""

import random

import pytest

from app.analytics.counting.counter import (
    MAX_TRACKS,
    TRACK_MEMORY_MS,
    Crossing,
    Direction,
    LineCounter,
    Observation,
    observe,
)
from app.analytics.counting.geometry import Line, Point, Region
from app.vision.types import Detection, TrackedVehicle, VehicleClass

CAR, TRUCK, BUS = VehicleClass.CAR, VehicleClass.TRUCK, VehicleClass.BUS
FORWARD, REVERSE = Direction.FORWARD, Direction.REVERSE
LINE = Line(Point(0.2, 0.5), Point(0.8, 0.5))
BAND = 0.01
STEP_MS = 100


def see(track_id, x, y, kind=CAR, confidence=0.9):
    return Observation(track_id, kind, confidence, Point(x, y))


class Scene:
    def __init__(self, *lines, band=BAND, aspect=16 / 9, regions=()):
        self.counter = LineCounter(lines or (LINE,), band, regions)
        self.aspect = aspect
        self.now = 0
        self.crossings = []

    def frame(self, *seen, after=STEP_MS):
        self.now += after
        found = self.counter.update(self.now, seen, self.aspect)
        self.crossings += found
        return found

    def drive(self, ys, track_id=1, x=0.5, **kwargs):
        for y in ys:
            self.frame(see(track_id, x, y, **kwargs))
        return self

    @property
    def directions(self):
        return [c.direction for c in self.crossings]


def test_one_vehicle_in_each_direction():
    scene = Scene().drive([0.3, 0.4, 0.48, 0.52, 0.6], track_id=1)
    scene.drive([0.7, 0.6, 0.52, 0.48, 0.4], track_id=2)
    assert scene.crossings == [
        Crossing(1, 400, 0, FORWARD, CAR, 1.0, pytest.approx(350), 100, 1),
        Crossing(2, 900, 0, REVERSE, CAR, 1.0, pytest.approx(850), 100, 2),
    ]


def test_the_crossing_time_is_estimated_between_frames():
    """A quarter of the way from 0.49 to 0.53 is the line, whenever the count is confirmed."""
    scene = Scene().drive([0.4, 0.49])
    scene.frame(see(1, 0.5, 0.53), after=200)
    assert scene.crossings[0].crossed_ms == pytest.approx(200 + 50)
    assert scene.crossings[0].within_ms == 200


def test_the_crossing_time_is_when_it_met_the_line_not_when_it_was_confirmed():
    scene = Scene().drive([0.4, 0.499, 0.501, 0.502, 0.6])
    assert scene.crossings[0].captured_ms == 500
    assert scene.crossings[0].crossed_ms == pytest.approx(250)


def test_swapping_the_ends_swaps_the_direction():
    path = [0.3, 0.45, 0.55, 0.7]
    assert Scene(Line(LINE.b, LINE.a)).drive(path).directions == [REVERSE]
    assert Scene(LINE).drive(path).directions == [FORWARD]


@pytest.mark.parametrize(
    "path",
    [
        [0.3, 0.35, 0.4, 0.45],  # approaches, never crosses
        [0.3, 0.5, 0.3],  # touches the line and goes back
        [0.3, 0.4, 0.505, 0.4],  # just over the line, inside the dead band, and back
        [0.45] * 20,  # stationary near the line
        [0.5] * 20,  # stationary on the line
        [0.5, 0.55, 0.7],  # first seen on the line: nobody saw where it came from
        [0.505, 0.6, 0.8],
    ],
)
def test_no_crossing(path):
    assert Scene().drive(path).crossings == []


def test_parallel_movement_is_not_a_crossing():
    scene = Scene()
    for i in range(20):
        scene.frame(see(1, 0.1 + i * 0.04, 0.48), see(2, 0.1 + i * 0.04, 0.5))
    assert scene.crossings == []


def test_passing_beyond_the_end_is_not_a_crossing():
    assert Scene().drive([0.3, 0.45, 0.55, 0.7], x=0.9).crossings == []


def test_going_round_the_end_and_back_through_counts_the_return_only():
    scene = Scene()
    for x, y in [(0.9, 0.4), (0.9, 0.6), (0.5, 0.6), (0.5, 0.4)]:
        scene.frame(see(1, x, y))
    assert scene.directions == [REVERSE]


def test_the_place_of_crossing_is_followed_inside_the_dead_band():
    """Creeps over the line inside the segment, then drifts past its end while still close."""
    scene = Scene()
    for x, y in [(0.7, 0.45), (0.75, 0.497), (0.78, 0.503), (0.85, 0.505), (0.9, 0.55)]:
        scene.frame(see(1, x, y))
    assert scene.directions == [FORWARD]


@pytest.mark.parametrize("path", [[0.3, 0.9], [0.05, 0.95], [0.49 - 0.001, 0.51 + 0.001]])
def test_a_large_step_between_frames_counts_once(path):
    assert Scene().drive(path).directions == [FORWARD]


def test_jitter_on_the_line_counts_once():
    rng = random.Random(1)  # noqa: S311
    waiting = [0.5 + rng.uniform(-0.009, 0.009) for _ in range(300)]
    assert Scene().drive([0.4, *waiting]).crossings == []
    assert Scene().drive([0.4, *waiting, 0.6]).directions == [FORWARD]
    assert Scene().drive([0.4, *waiting, 0.4]).crossings == []


def test_one_track_counts_once_per_line_even_if_it_returns():
    """SRS FR-CNT-03. A vehicle that leaves and comes back gets a new ID, which does count."""
    scene = Scene().drive([0.4, 0.6, 0.4, 0.6, 0.4])
    assert scene.directions == [FORWARD]
    scene.drive([0.4, 0.6], track_id=2)
    assert scene.directions == [FORWARD, FORWARD]


def test_many_vehicles_at_the_same_time():
    scene = Scene()
    for i in range(11):
        scene.frame(
            *[see(n, 0.25 + n * 0.05, 0.3 + i * 0.04) for n in range(5)],
            *[see(n, 0.25 + n * 0.05, 0.7 - i * 0.04, TRUCK) for n in range(5, 10)],
        )
    assert scene.directions.count(FORWARD) == scene.directions.count(REVERSE) == 5
    assert {c.vehicle_class for c in scene.crossings if c.direction is REVERSE} == {TRUCK}


def test_repeated_and_older_frames_change_nothing():
    scene = Scene().drive([0.4, 0.45])
    counter, now = scene.counter, scene.now
    after = see(1, 0.5, 0.6)
    assert counter.update(now, [after], scene.aspect) == []  # same time as the last frame
    assert counter.update(now - 50, [after], scene.aspect) == []
    assert len(counter.update(now + 100, [after], scene.aspect)) == 1
    assert counter.update(now + 100, [after], scene.aspect) == []


def test_short_occlusion_while_crossing_still_counts():
    scene = Scene().drive([0.4, 0.45])
    for _ in range(9):
        scene.frame()
    assert scene.drive([0.6]).directions == [FORWARD]


def test_a_long_gap_gives_no_unsupported_crossing():
    scene = Scene().drive([0.4, 0.45])
    scene.frame(see(1, 0.5, 0.6), after=2001)
    assert scene.crossings == []
    assert scene.drive([0.55, 0.45]).directions == [REVERSE]  # this one was seen


def test_a_counted_track_is_still_known_after_a_gap():
    scene = Scene().drive([0.4, 0.6])
    scene.frame(see(1, 0.5, 0.4), after=5000)
    assert scene.drive([0.6]).directions == [FORWARD]


def test_tracks_expire():
    scene = Scene().drive([0.4, 0.45])
    scene.frame(see(2, 0.5, 0.1), after=TRACK_MEMORY_MS)
    assert scene.counter.track_count == 2
    scene.frame(see(2, 0.5, 0.1))
    assert scene.counter.track_count == 1


def test_memory_is_bounded_whatever_arrives():
    scene = Scene()
    for i in range(60):
        scene.frame(*[see(i * 100 + n, 0.5, 0.5) for n in range(100)], after=1)
    assert scene.counter.track_count == MAX_TRACKS


def test_a_new_picture_shape_forgets_positions_but_not_counts():
    scene = Scene().drive([0.4, 0.45])
    scene.aspect = 9 / 16  # the phone was turned
    assert scene.drive([0.6]).crossings == []
    assert scene.drive([0.4, 0.6]).directions == [REVERSE]


def test_type_is_the_confidence_weighted_majority():
    scene = Scene()
    for y, kind, confidence in [
        (0.3, TRUCK, 0.3),
        (0.35, TRUCK, 0.3),
        (0.4, TRUCK, 0.3),
        (0.45, BUS, 0.8),
        (0.55, BUS, 0.7),
    ]:
        scene.frame(see(1, 0.5, y, kind, confidence))
    [crossing] = scene.crossings
    assert crossing.vehicle_class is BUS  # three frames said truck, but with little confidence
    assert crossing.class_share == pytest.approx(1.5 / 2.4)


def test_a_tied_vote_is_repeatable():
    results = set()
    for order in ([TRUCK, CAR], [CAR, TRUCK]):
        scene = Scene()
        for y, kind in zip([0.4, 0.6], order, strict=True):
            scene.frame(see(1, 0.5, y, kind, 0.5))
        results.add(scene.crossings[0].vehicle_class)
    assert results == {CAR}


def test_lines_are_counted_separately():
    second = Line(Point(0.2, 0.7), Point(0.8, 0.7))
    scene = Scene(LINE, second).drive([0.4, 0.6, 0.65, 0.8, 0.6])
    assert [(c.line, c.direction) for c in scene.crossings] == [(0, FORWARD), (1, FORWARD)]


def test_limits_on_configuration():
    with pytest.raises(ValueError, match="at most 4"):
        LineCounter([LINE] * 5, BAND)
    with pytest.raises(ValueError, match="dead band"):
        LineCounter([LINE], 0.2)


def test_ground_point_is_the_bottom_centre_inside_the_picture():
    def vehicle(*box):
        return TrackedVehicle(1, Detection(box, 0.8, CAR), box)

    [seen, below, *rest] = observe(
        [
            vehicle(100, 50, 300, 360),
            vehicle(-40, 600, 20, 740),
            vehicle(0, 0, float("nan"), 10),
        ],
        1280,
        720,
    )
    assert (seen.ground.x, seen.ground.y) == (200 / 1280, 0.5)
    assert (below.ground.x, below.ground.y) == (0, 1)
    assert rest == []  # invalid coordinates are ignored


def test_a_stationary_vehicle_never_counts_however_long_it_stays():
    """Two minutes at 15 FPS: beside the line, on the line, and after having crossed it."""
    rng = random.Random(4)  # noqa: S311
    scene = Scene().drive([0.4, 0.6], track_id=3)
    for _ in range(1800):
        shake = [rng.uniform(-0.004, 0.004) for _ in range(3)]
        scene.frame(
            see(1, 0.3, 0.48 + shake[0]),
            see(2, 0.5, 0.5 + shake[1]),
            see(3, 0.7, 0.515 + shake[2]),
            after=66,
        )
    assert scene.directions == [FORWARD]  # track 3, once


def test_a_u_turn_counts_the_first_crossing_only():
    scene = Scene().drive([0.3, 0.45, 0.55, 0.7, 0.55, 0.45, 0.3])
    assert scene.directions == [FORWARD]


def test_a_u_turn_before_the_line_counts_nothing():
    assert not Scene().drive([0.3, 0.45, 0.495, 0.505, 0.49, 0.45, 0.3]).crossings


def test_every_crossing_has_its_own_number_and_time():
    scene = Scene()
    scene.frame(*(see(i, 0.3 + i / 20, 0.4) for i in range(5)))
    scene.frame(*(see(i, 0.3 + i / 20, 0.6) for i in range(5)))
    scene.drive([0.4, 0.6], track_id=9)
    assert [c.number for c in scene.crossings] == [1, 2, 3, 4, 5, 6]
    assert [c.captured_ms for c in scene.crossings] == [200] * 5 + [400]


def region(*points, name="Region 1"):
    return Region(tuple(Point(x, y) for x, y in points), name)


LEFT_HALF = region((0, 0), (0.5, 0), (0.5, 1), (0, 1))


@pytest.mark.parametrize(
    ("x", "expected"),
    [(0.3, 1), (0.499, 1), (0.5, 1), (0.501, 0), (0.7, 0)],  # the edge belongs to the region
)
def test_only_crossings_inside_the_region_count(x, expected):
    scene = Scene(regions=[LEFT_HALF]).drive([0.3, 0.45, 0.55, 0.7], x=x)
    assert len(scene.crossings) == expected


def test_the_place_of_crossing_decides_not_where_the_vehicle_was_before_or_after():
    strip = region((0.2, 0.4), (0.8, 0.4), (0.8, 0.6), (0.2, 0.6))
    assert Scene(regions=[strip]).drive([0.1, 0.35, 0.65, 0.9]).directions == [FORWARD]


def test_crossing_outside_then_entering_the_region_is_not_a_count():
    scene = Scene(regions=[LEFT_HALF])
    for x, y in [(0.7, 0.3), (0.7, 0.45), (0.7, 0.55), (0.6, 0.6), (0.4, 0.6), (0.3, 0.7)]:
        scene.frame(see(1, x, y))
    assert not scene.crossings


def test_any_of_several_regions_is_enough():
    right = region((0.7, 0), (1, 0), (1, 1), (0.7, 1), name="Region 2")
    scene = Scene(regions=[LEFT_HALF, right])
    for track_id, x in enumerate([0.3, 0.6, 0.75], start=1):
        scene.drive([0.4, 0.6], track_id=track_id, x=x)
    assert len(scene.crossings) == 2


def test_a_line_outside_every_region_is_refused():
    with pytest.raises(ValueError, match="Line 1 is outside every region"):
        LineCounter([LINE], BAND, [region((0, 0.6), (1, 0.6), (1, 1), (0, 1))])
    with pytest.raises(ValueError, match="at most 4 regions"):
        LineCounter([LINE], BAND, [LEFT_HALF] * 5)
