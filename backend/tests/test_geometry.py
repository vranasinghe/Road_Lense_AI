"""Line geometry, checked against positions worked out by hand."""

import math

import pytest

from app.analytics.counting.geometry import Line, Point, meets_segment, signed_distance

ACROSS = Line(Point(0.25, 0.5), Point(0.75, 0.5))  # drawn left to right
WIDE = 16 / 9


@pytest.mark.parametrize("bad", [-0.01, 1.01, math.nan, math.inf])
def test_points_outside_the_picture_are_rejected(bad):
    with pytest.raises(ValueError, match="between 0 and 1"):
        Point(bad, 0.5)
    with pytest.raises(ValueError, match="between 0 and 1"):
        Point(0.5, bad)


@pytest.mark.parametrize("length", [0, 0.001, 0.049])
def test_zero_length_and_very_short_lines_are_rejected(length):
    with pytest.raises(ValueError, match="too short"):
        Line(Point(0.5, 0.5), Point(0.5 + length, 0.5))


def test_direction_names_must_differ():
    with pytest.raises(ValueError, match="different names"):
        Line(ACROSS.a, ACROSS.b, "Road", "In", "In")


def test_right_of_the_line_is_positive():
    # Drawn left to right, the right-hand side is toward the bottom of the picture.
    assert signed_distance(ACROSS, Point(0.5, 0.6), WIDE) == pytest.approx(0.1)
    assert signed_distance(ACROSS, Point(0.5, 0.3), WIDE) == pytest.approx(-0.2)
    assert signed_distance(ACROSS, Point(0.9, 0.5), WIDE) == 0  # on its extension


def test_swapping_the_ends_swaps_the_sides():
    swapped = Line(ACROSS.b, ACROSS.a)
    for p in (Point(0.1, 0.9), Point(0.6, 0.2)):
        assert signed_distance(swapped, p, WIDE) == -signed_distance(ACROSS, p, WIDE)


def test_distance_is_in_picture_heights_in_every_direction():
    upright = Line(Point(0.5, 0.2), Point(0.5, 0.8))
    # 160 of 1280 px across is 160/720 of the picture height.
    assert abs(signed_distance(upright, Point(0.625, 0.5), WIDE)) == pytest.approx(160 / 720)


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        ((0.5, 0.4), (0.5, 0.6), True),
        ((0.5, 0.6), (0.5, 0.4), True),
        ((0.1, 0.1), (0.9, 0.9), True),  # diagonal, through the middle
        ((0.25, 0.4), (0.25, 0.6), True),  # exactly through the end
        ((0.24, 0.4), (0.24, 0.6), False),  # just past the end
        ((0.9, 0.4), (0.9, 0.6), False),  # only the extension
        ((0.6, 0.1), (0.95, 0.6), False),  # starts above the line but passes the end
        ((0.3, 0.4), (0.7, 0.4), False),  # parallel
    ],
)
def test_path_meets_only_the_drawn_segment(start, end, expected):
    assert meets_segment(ACROSS, Point(*start), Point(*end), WIDE) is expected
