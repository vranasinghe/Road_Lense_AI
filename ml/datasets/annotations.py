"""Labels made by people: read them, and find mistakes before anything is measured with them.

Boxes and tracks come from CVAT ("CVAT for images 1.1" and "CVAT for video 1.1"). Crossings are a
table with tabs, written by ml/tools/crossings.html. The rules for labelling are in
docs/ANNOTATION.md. A name that is not in the rules stops the reading; nothing is guessed.
"""

import csv
import math
import xml.etree.ElementTree as ET  # noqa: S405  (files made by the project's own labellers)
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from ml.datasets.records import SAME_BOX, Box, overlap
from ml.datasets.taxonomy import CLASSES, IGNORE

PRIVATE = "private"  # a face or number plate, to be blurred; never a vehicle
NAMES = (*CLASSES, IGNORE)
MIN_HEIGHT = 12  # pixels; smaller vehicles are 'ignore'
DIRECTIONS = ("forward", "reverse")
COLUMNS = ["time_ms", "line", "direction", "class"]


@dataclass(frozen=True)
class Labelled:
    box: Box
    occluded: bool = False  # more than 30% hidden
    truncated: bool = False  # cut by the picture's edge


@dataclass(frozen=True)
class Sheet:
    """One labelled picture."""

    name: str
    width: int
    height: int
    vehicles: tuple[Labelled, ...]
    private: tuple[Box, ...] = ()


@dataclass(frozen=True)
class Crossing:
    time_ms: float
    line: int
    direction: str
    label: str


@dataclass(frozen=True)
class Tracks:
    """Vehicles with the same number through a clip, for each labelled frame."""

    width: int
    height: int
    frames: dict[int, tuple[tuple[int, Labelled], ...]]


def _root(path: Path) -> ET.Element:
    text = path.read_bytes()
    if b"<!DOCTYPE" in text or b"<!ENTITY" in text:
        raise ValueError(f"{path.name}: not a CVAT file")
    root = ET.fromstring(text)  # noqa: S314  (declarations were refused above)
    if root.tag != "annotations" or root.findtext("version") != "1.1":
        raise ValueError(f"{path.name}: not a CVAT 1.1 file")
    return root


def _only_boxes(parent: ET.Element, name: str) -> None:
    """A shape that is not read would be a vehicle that silently goes missing."""
    for shape in parent:
        if shape.tag not in ("box", "attribute"):
            raise ValueError(f"{name}: a {shape.tag} was drawn, but only boxes are used")


def _label(name: str | None) -> str:
    if name not in (*NAMES, PRIVATE):
        raise ValueError(f"No rule for the class {name}")
    return name


def _labelled(shape: ET.Element, label: str, width: int, height: int) -> Labelled:
    left, top, right, bottom = (float(shape.attrib[k]) for k in ("xtl", "ytl", "xbr", "ybr"))
    if float(shape.get("rotation", 0)) != 0:
        raise ValueError(f"A {label} box is turned; draw it upright")
    if not (right > left and bottom > top):
        raise ValueError(f"An empty {label} box")
    if left < -1 or top < -1 or right > width + 1 or bottom > height + 1:
        raise ValueError(f"A {label} box lies outside the picture")
    marks = {a.get("name"): (a.text or "").strip().lower() for a in shape.iter("attribute")}
    return Labelled(
        Box(
            label,
            max(left, 0) / width,
            max(top, 0) / height,
            min(right, width) / width,
            min(bottom, height) / height,
        ),
        shape.get("occluded") == "1",
        marks.get("truncated") == "true",
    )


def read_sheets(path: Path) -> dict[str, Sheet]:
    sheets: dict[str, Sheet] = {}
    root = _root(path)
    if root.find("track") is not None:
        raise ValueError(f"{path.name}: it has tracks; export as CVAT for images")
    for image in root.iter("image"):
        name = Path(image.attrib["name"]).name
        _only_boxes(image, name)
        width, height = int(image.attrib["width"]), int(image.attrib["height"])
        found = [_labelled(b, _label(b.get("label")), width, height) for b in image.iter("box")]
        if name in sheets:
            raise ValueError(f"{name} is in the file twice")
        sheets[name] = Sheet(
            name,
            width,
            height,
            tuple(f for f in found if f.box.label != PRIVATE),
            tuple(f.box for f in found if f.box.label == PRIVATE),
        )
    return sheets


def read_tracks(path: Path) -> Tracks:
    root = _root(path)
    if root.find("image") is not None:
        raise ValueError(f"{path.name}: it has single pictures; export as CVAT for video")
    if any((f.text or "").strip() for f in root.iter("frame_filter")):
        # A picture without labels would look like one without vehicles.
        raise ValueError(f"{path.name}: pictures were left out; tracks need every picture")
    size = root.find("./meta/task/original_size")
    if size is None:
        size = root.find("./meta/job/original_size")
    if size is None:
        raise ValueError(f"{path.name}: the picture size is missing; export as CVAT for video")
    width, height = int(size.findtext("width") or 0), int(size.findtext("height") or 0)
    if width < 1 or height < 1:
        raise ValueError(f"{path.name}: the picture size is missing")
    frames: dict[int, list[tuple[int, Labelled]]] = defaultdict(list)
    seen: set[int] = set()
    for track in root.iter("track"):
        number, label = int(track.attrib["id"]), _label(track.get("label"))
        if number in seen:
            raise ValueError(f"Two tracks have the number {number}")
        seen.add(number)
        _only_boxes(track, f"track {number}")
        used: set[int] = set()
        for shape in track.iter("box"):
            frame = int(shape.attrib["frame"])
            if frame < 0:
                raise ValueError(f"Track {number} has a box in frame {frame}")
            if frame in used:
                raise ValueError(f"Track {number} is twice in frame {frame}")
            used.add(frame)
            if shape.get("outside") != "1":
                item = _labelled(shape, label, width, height)
                frames[frame].append((number, item))
    return Tracks(width, height, {f: tuple(v) for f, v in sorted(frames.items())})


def read_crossings(path: Path) -> list[Crossing]:
    with path.open(encoding="utf-8-sig", newline="") as file:
        rows = csv.DictReader(file, delimiter="\t")
        if rows.fieldnames is None or list(rows.fieldnames[:4]) != COLUMNS:
            raise ValueError(f"{path.name}: the first line must be {' '.join(COLUMNS)}")
        found = []
        for row in rows:
            if row["direction"] not in DIRECTIONS or row["class"] not in NAMES:
                raise ValueError(f"{path.name}: {row['direction']} {row['class']} is not allowed")
            time = float(row["time_ms"])
            if not math.isfinite(time) or time < 0:
                raise ValueError(f"{path.name}: {row['time_ms']} is not a time")
            found.append(Crossing(time, int(row["line"]), row["direction"], row["class"]))
    return sorted(found, key=lambda c: (c.time_ms, c.line))


def sheet_problems(sheet: Sheet) -> list[str]:
    """What a person should look at again. These are doubts, not proof of a mistake."""
    problems = []
    for i, item in enumerate(sheet.vehicles):
        box = item.box
        if (box.bottom - box.top) * sheet.height < MIN_HEIGHT and box.label != IGNORE:
            problems.append(f"{sheet.name}: a {box.label} is under {MIN_HEIGHT} pixels high")
        at_edge = min(box.left, box.top) < 0.002 or max(box.right, box.bottom) > 0.998
        if item.truncated and not at_edge:
            problems.append(f"{sheet.name}: a {box.label} is marked as cut, but not at an edge")
        for other in sheet.vehicles[i + 1 :]:
            if overlap(box, other.box) >= SAME_BOX:
                names = f"{box.label} and {other.box.label}"
                problems.append(f"{sheet.name}: one vehicle drawn twice, as {names}")
    return problems


def crossing_problems(crossings: Sequence[Crossing], seconds: float, lines: int) -> list[str]:
    problems = []
    for c in crossings:
        if not 0 <= c.time_ms <= seconds * 1000:
            problems.append(f"{c.time_ms:.0f} ms is outside the video")
        if not 0 <= c.line < lines:
            problems.append(f"{c.time_ms:.0f} ms: there is no line {c.line}")
    for a, b in zip(crossings, crossings[1:], strict=False):
        same = (a.line, a.direction, a.label) == (b.line, b.direction, b.label)
        if same and b.time_ms - a.time_ms < 100:
            problems.append(f"{b.time_ms:.0f} ms: perhaps the same crossing entered twice")
    return problems


def track_problems(tracks: Tracks) -> list[str]:
    problems = []
    last: dict[int, tuple[int, Box]] = {}
    for frame, items in tracks.frames.items():
        for number, item in items:
            if number in last:
                before, box = last[number]
                moved = abs(item.box.left - box.left) + abs(item.box.top - box.top)
                if frame - before == 1 and moved > 0.15:
                    problems.append(f"frame {frame}: vehicle {number} jumps across the picture")
            last[number] = frame, item.box
    return problems


def statistics(sheets: Sequence[tuple[str, Sheet]]) -> dict[str, dict[str, int]]:
    """Vehicles of each class, in all and by place. Pairs are (place, sheet)."""
    result: dict[str, Counter[str]] = defaultdict(Counter)
    for place, sheet in sheets:
        for item in sheet.vehicles:
            for name in ("all", place):
                result[name][item.box.label] += 1
    return {name: {c: counts[c] for c in NAMES} for name, counts in sorted(result.items())}
