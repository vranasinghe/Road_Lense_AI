"""Counting lines and the geometry of crossing them.

Coordinates run from 0 to 1 from the top left. A picture is wider than it is tall, so distances are
measured after multiplying x by the picture's aspect ratio (width / height). One unit is then one
picture height in every direction.
"""

import math
from dataclasses import dataclass

MIN_LINE_LENGTH = 0.05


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


def meets_segment(line: Line, start: Point, end: Point, aspect: float) -> bool:
    """Whether start->end, whose ends are on different sides, passes between a and b."""
    before = signed_distance(line, start, aspect)
    after = signed_distance(line, end, aspect)
    if before == after:  # parallel to the line
        return False
    part = before / (before - after)
    x = start.x + part * (end.x - start.x)
    y = start.y + part * (end.y - start.y)
    dx, dy = (line.b.x - line.a.x) * aspect, line.b.y - line.a.y
    along = ((x - line.a.x) * aspect * dx + (y - line.a.y) * dy) / (dx * dx + dy * dy)
    return -1e-9 <= along <= 1 + 1e-9
