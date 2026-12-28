"""Counting lines, regions, and the geometry of crossing them.

Coordinates run from 0 to 1 from the top left. A picture is wider than it is tall, so distances are
measured after multiplying x by the picture's aspect ratio (width / height). One unit is then one
picture height in every direction.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

MIN_LINE_LENGTH = 0.05
MIN_REGION_POINTS, MAX_REGION_POINTS = 3, 12
MIN_REGION_AREA = 0.002  # part of the picture
_EDGE = 1e-9


@dataclass(frozen=True, slots=True)
class Point:
    x: float
    y: float

    def __post_init__(self) -> None:
        if not (0 <= self.x <= 1 and 0 <= self.y <= 1):  # also false for NaN
            raise ValueError("coordinates must be between 0 and 1")


@dataclass(frozen=True, slots=True)
class Line:
    """A finite line. Forward is from the left of a->b to its right, as seen on screen."""

    a: Point
    b: Point
    name: str = "Line 1"
    forward_name: str = "Direction A"
    reverse_name: str = "Direction B"

    def __post_init__(self) -> None:
        if math.hypot(self.b.x - self.a.x, self.b.y - self.a.y) < MIN_LINE_LENGTH:
            raise ValueError("the line is too short")
        if self.forward_name == self.reverse_name:
            raise ValueError("the two directions need different names")


def signed_distance(line: Line, p: Point, aspect: float) -> float:
    """Distance from the infinite line, positive on the right of a->b (y points down)."""
    dx, dy = (line.b.x - line.a.x) * aspect, line.b.y - line.a.y
    px, py = (p.x - line.a.x) * aspect, p.y - line.a.y
    return (dx * py - dy * px) / math.hypot(dx, dy)


def crossing_point(line: Line, start: Point, end: Point, aspect: float) -> Point | None:
    """Where start->end, whose ends are on different sides, passes between a and b, if it does."""
    before = signed_distance(line, start, aspect)
    after = signed_distance(line, end, aspect)
    if before == after:  # parallel to the line
        return None
    part = before / (before - after)
    x = start.x + part * (end.x - start.x)
    y = start.y + part * (end.y - start.y)
    dx, dy = (line.b.x - line.a.x) * aspect, line.b.y - line.a.y
    along = ((x - line.a.x) * aspect * dx + (y - line.a.y) * dy) / (dx * dx + dy * dy)
    if not -_EDGE <= along <= 1 + _EDGE:
        return None
    return Point(min(max(x, 0.0), 1.0), min(max(y, 0.0), 1.0))


@dataclass(frozen=True, slots=True)
class Region:
    """A simple polygon. Its edge belongs to it. Stretching the picture changes nothing."""

    points: tuple[Point, ...]
    name: str = "Region 1"

    def __post_init__(self) -> None:
        if not MIN_REGION_POINTS <= len(self.points) <= MAX_REGION_POINTS:
            raise ValueError(f"a region needs {MIN_REGION_POINTS} to {MAX_REGION_POINTS} points")
        edges = self._edges()
        for i, (a, b) in enumerate(edges):
            if a == b:
                raise ValueError("two neighbouring points of the region are the same")
            for j in range(i + 1, len(edges)):
                if j == i + 1 or (i == 0 and j == len(edges) - 1):
                    # Neighbours share a point. They may not also fold back over each other.
                    first, shared, last = (a, b, edges[j][1]) if j == i + 1 else (b, a, edges[j][0])
                    if _on_segment(last, shared, first) or _on_segment(first, shared, last):
                        raise ValueError("the edges of the region overlap")
                elif _segments_touch(a, b, *edges[j]):
                    raise ValueError("the edges of the region cross or touch each other")
        if abs(sum(a.x * b.y - b.x * a.y for a, b in edges)) / 2 < MIN_REGION_AREA:
            raise ValueError("the region is too small")

    def contains(self, p: Point) -> bool:
        inside = False
        for a, b in self._edges():
            if _on_segment(p, a, b):
                return True
            if (a.y > p.y) != (b.y > p.y) and p.x < a.x + (p.y - a.y) * (b.x - a.x) / (b.y - a.y):
                inside = not inside
        return inside

    def touches(self, line: Line) -> bool:
        """Whether any part of the line is in the region."""
        return self.contains(line.a) or any(
            _segments_touch(line.a, line.b, a, b) for a, b in self._edges()
        )

    def _edges(self) -> list[tuple[Point, Point]]:
        return list(zip(self.points, (*self.points[1:], self.points[0]), strict=True))


def in_regions(regions: Sequence[Region], p: Point) -> bool:
    """Whether p is in any region. Without regions, the whole picture counts."""
    return not regions or any(region.contains(p) for region in regions)


def check_setup(lines: Sequence[Line], regions: Sequence[Region]) -> None:
    """A line outside every region could never count anything."""
    for line in lines:
        if regions and not any(region.touches(line) for region in regions):
            raise ValueError(f"{line.name} is outside every region")


def _turn(a: Point, b: Point, c: Point) -> float:
    return (b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x)


def _on_segment(p: Point, a: Point, b: Point) -> bool:
    length = math.hypot(b.x - a.x, b.y - a.y)
    return (
        abs(_turn(a, b, p)) <= _EDGE * length
        and min(a.x, b.x) - _EDGE <= p.x <= max(a.x, b.x) + _EDGE
        and min(a.y, b.y) - _EDGE <= p.y <= max(a.y, b.y) + _EDGE
    )


def _segments_touch(a: Point, b: Point, c: Point, d: Point) -> bool:
    if _turn(a, b, c) * _turn(a, b, d) < 0 and _turn(c, d, a) * _turn(c, d, b) < 0:
        return True
    return (
        _on_segment(c, a, b) or _on_segment(d, a, b) or _on_segment(a, c, d) or _on_segment(b, c, d)
    )
