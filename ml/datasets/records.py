"""Pictures with boxes, and the checks that need no picture."""

import json
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ml.datasets.taxonomy import CLASSES, IGNORE, mapping

MIN_SIDE = 4.0  # pixels in the source picture; smaller boxes cannot be judged
SAME_BOX = 0.95  # two boxes of one class that overlap this much are one vehicle drawn twice


@dataclass(frozen=True)
class Box:
    """Fractions of the picture: left, top, right, bottom."""

    label: str
    left: float
    top: float
    right: float
    bottom: float

    @property
    def area(self) -> float:
        return max(0.0, self.right - self.left) * max(0.0, self.bottom - self.top)


@dataclass(frozen=True)
class Picture:
    name: str  # the source's file name, unique in its dataset
    boxes: tuple[Box, ...]


def overlap(a: Box, b: Box) -> float:
    """Intersection over union."""
    width = min(a.right, b.right) - max(a.left, b.left)
    height = min(a.bottom, b.bottom) - max(a.top, b.top)
    shared = max(0.0, width) * max(0.0, height)
    return shared / (a.area + b.area - shared) if shared else 0.0


def read_coco(
    document: Mapping[str, Any], table: dict[str, str]
) -> tuple[list[Picture], Counter[str]]:
    """Read COCO boxes. Broken ones are left out and counted by reason, never repaired silently."""
    categories = {c["id"]: c["name"] for c in document["categories"]}
    labels = mapping(set(categories.values()), table)
    images = {i["id"]: i for i in document["images"]}
    found: Counter[str] = Counter()
    if len(images) != len(document["images"]):
        raise ValueError("Two pictures share an id")
    if len({i["file_name"] for i in images.values()}) != len(images):
        raise ValueError("Two pictures share a file name")
    boxes: dict[Any, list[Box]] = {i: [] for i in images}
    for a in document["annotations"]:
        image = images.get(a["image_id"])
        if image is None or a["category_id"] not in categories:
            found["unknown picture or class"] += 1
            continue
        x, y, w, h = (float(v) for v in a["bbox"])
        width, height = image["width"], image["height"]
        left, top, right, bottom = max(x, 0), max(y, 0), min(x + w, width), min(y + h, height)
        if not (right - left >= MIN_SIDE and bottom - top >= MIN_SIDE):  # also catches NaN
            found["too small or outside the picture"] += 1
            continue
        if x < -1 or y < -1 or x + w > width + 1 or y + h > height + 1:
            found["cut to the picture's edge"] += 1
        box = Box(
            labels[categories[a["category_id"]]],
            left / width,
            top / height,
            right / width,
            bottom / height,
        )
        if any(b.label == box.label and overlap(b, box) >= SAME_BOX for b in boxes[a["image_id"]]):
            found["drawn twice"] += 1
            continue
        boxes[a["image_id"]].append(box)
    return [Picture(i["file_name"], tuple(boxes[k])) for k, i in images.items()], found


def to_yolo(boxes: Iterable[Box]) -> str:
    """Label-file lines. Ignored vehicles are left out, because YOLO has no way to say 'ignore'."""
    return "".join(
        f"{CLASSES.index(b.label)} {(b.left + b.right) / 2:.6f} {(b.top + b.bottom) / 2:.6f} "
        f"{b.right - b.left:.6f} {b.bottom - b.top:.6f}\n"
        for b in boxes
        if b.label != IGNORE
    )


def read_yolo(text: str, labels: Mapping[int, str]) -> tuple[list[Box], Counter[str]]:
    boxes, found = [], Counter[str]()
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            number, x, y, w, h = line.split()
            label = labels[int(number)]
            cx, cy, bw, bh = float(x), float(y), float(w), float(h)
        except (ValueError, KeyError):
            found["unreadable line"] += 1
            continue
        box = Box(
            label,
            max(cx - bw / 2, 0),
            max(cy - bh / 2, 0),
            min(cx + bw / 2, 1),
            min(cy + bh / 2, 1),
        )
        if not (box.right > box.left and box.bottom > box.top):
            found["empty or outside the picture"] += 1
            continue
        boxes.append(box)
    return boxes, found


def distribution(pictures: Iterable[Picture]) -> dict[str, dict[str, int]]:
    boxes: Counter[str] = Counter()
    seen: Counter[str] = Counter()
    for picture in pictures:
        boxes.update(b.label for b in picture.boxes)
        seen.update({b.label for b in picture.boxes})
    return {c: {"boxes": boxes[c], "pictures": seen[c]} for c in (*CLASSES, IGNORE)}


def read_index(folder: Path) -> dict[str, dict[str, Any]]:
    """index.jsonl of fetch.py, by source name."""
    lines = (folder / "index.jsonl").read_text(encoding="utf-8").splitlines()
    return {entry["name"]: entry for entry in map(json.loads, lines)}
