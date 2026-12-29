"""Detection scores: average precision, precision, recall, confusion, and their uncertainty.

Average precision follows COCO: 101 recall points and greedy matching from the most confident
detection down. Two rules matter here. A detection on an ignored vehicle (one whose class is
not being scored) is neither right nor wrong. And intervals come from resampling whole places, not
pictures, because pictures of one place are not independent.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from ml.datasets.records import Box
from ml.datasets.taxonomy import IGNORE

Array = np.ndarray[Any, np.dtype[Any]]
THRESHOLDS = np.arange(50, 100, 5) / 100
RECALL_POINTS = np.linspace(0, 1, 101)
ON_IGNORED = 0.5  # share of a detection lying on an ignored vehicle
BACKGROUND = "background"


@dataclass(frozen=True)
class Found:
    box: Box
    confidence: float


@dataclass(frozen=True)
class Scene:
    """One picture: what is there, and what the model found."""

    name: str
    place: str
    truth: tuple[Box, ...]
    found: tuple[Found, ...]


def _array(boxes: Sequence[Box]) -> Array:
    return np.array([(b.left, b.top, b.right, b.bottom) for b in boxes]).reshape(-1, 4)


def _shared(a: Array, b: Array) -> Array:
    low = np.maximum(a[:, None, :2], b[None, :, :2])
    high = np.minimum(a[:, None, 2:], b[None, :, 2:])
    return np.asarray(np.prod(np.clip(high - low, 0, None), axis=2))


def _area(a: Array) -> Array:
    return np.asarray((a[:, 2] - a[:, 0]) * (a[:, 3] - a[:, 1]))


def overlaps(a: Array, b: Array) -> Array:
    """Intersection over union, for every pair."""
    shared = _shared(a, b)
    return np.asarray(shared / np.maximum(_area(a)[:, None] + _area(b)[None] - shared, 1e-12))


def match(found: Array, truth: Array, ignored: Array, thresholds: Array) -> tuple[Array, Array]:
    """For detections sorted by confidence: the matched truth (-1 for none), and what to leave out.

    Both have one row per threshold and one column per detection.
    """
    matched = np.full((len(thresholds), len(found)), -1)
    if len(truth) and len(found):
        iou = overlaps(found, truth)
        for row, threshold in enumerate(thresholds):
            free = np.ones(len(truth), bool)
            for i in np.flatnonzero(iou.max(axis=1) >= threshold):
                best = int(np.argmax(np.where(free, iou[i], -1)))
                if free[best] and iou[i, best] >= threshold:
                    matched[row, i], free[best] = best, False
    skip = np.zeros_like(matched, bool)
    if len(ignored) and len(found):
        on = _shared(found, ignored).max(axis=1) / np.maximum(_area(found), 1e-12)
        skip = (matched < 0) & (on >= ON_IGNORED)
    return matched, skip


@dataclass(frozen=True)
class ClassResult:
    """Every detection of one class in all pictures, from the most confident down."""

    confidence: Array
    picture: Array  # index of the picture
    right: Array  # threshold x detection
    counts: Array  # threshold x detection; False where it lies on an ignored vehicle
    truths: Array  # labelled vehicles in each picture

    def curve(self, weights: Array) -> Array:
        """Precision at each of the 101 recall points, one row per threshold."""
        total = float((self.truths * weights).sum())
        if not total:
            return np.full((len(self.right), len(RECALL_POINTS)), np.nan)
        w = weights[self.picture]
        good = np.cumsum(self.right * w, axis=1)
        seen = np.cumsum(self.counts * w, axis=1)
        recall, precision = good / total, good / np.maximum(seen, 1e-12)
        result = np.zeros((len(self.right), len(RECALL_POINTS)))
        for row in range(len(self.right)):
            if not recall.shape[1]:
                continue
            best = np.maximum.accumulate(precision[row][::-1])[::-1]
            at = np.searchsorted(recall[row], RECALL_POINTS, side="left")
            result[row] = np.where(at < len(best), best[np.minimum(at, len(best) - 1)], 0.0)
        return result

    def average_precision(self, weights: Array) -> Array:
        """For each threshold. weights says how often each picture counts."""
        return np.asarray(self.curve(weights).mean(axis=1))

    def at(self, confidence: float, weights: Array) -> dict[str, float | int | None]:
        """Precision and recall at IoU 0.5."""
        use = (self.confidence >= confidence) * weights[self.picture]
        right, seen = float((self.right[0] * use).sum()), float((self.counts[0] * use).sum())
        total = float((self.truths * weights).sum())
        return {
            "precision": right / seen if seen else None,
            "recall": right / total if total else None,
            "vehicles": int(total),
            "detections": int(seen),
        }


def collect(scenes: Sequence[Scene], label: str) -> ClassResult:
    confidence, picture, right, counts, truths = [], [], [], [], []
    for index, scene in enumerate(scenes):
        found = sorted(
            (f for f in scene.found if f.box.label == label), key=lambda f: -f.confidence
        )
        truth = [b for b in scene.truth if b.label == label]
        ignored = [b for b in scene.truth if b.label == IGNORE]
        matched, skip = match(
            _array([f.box for f in found]), _array(truth), _array(ignored), THRESHOLDS
        )
        confidence += [f.confidence for f in found]
        picture += [index] * len(found)
        right.append(matched >= 0)
        counts.append(~skip)
        truths.append(len(truth))
    order = np.argsort(-np.array(confidence), kind="stable") if confidence else np.array([], int)
    empty = np.zeros((len(THRESHOLDS), 0), bool)
    return ClassResult(
        np.array(confidence, float)[order],
        np.array(picture, int)[order],
        np.hstack(right or [empty])[:, order],
        np.hstack(counts or [empty])[:, order],
        np.array(truths, int),
    )


def summary(results: Mapping[str, ClassResult], weights: Array) -> dict[str, float | None]:
    """Means over the classes that have at least one labelled vehicle."""
    each = np.array([r.average_precision(weights) for r in results.values()])
    present = ~np.isnan(each[:, 0]) if len(each) else np.zeros(0, bool)
    if not present.any():
        return {"map50": None, "map50_95": None}
    return {"map50": float(each[present, 0].mean()), "map50_95": float(each[present].mean())}


def intervals(
    results: Mapping[str, ClassResult], places: Sequence[str], rounds: int = 200, seed: int = 0
) -> dict[str, list[float]]:
    """95% intervals from resampling places with replacement."""
    names, of = np.unique(np.array(places), return_inverse=True)
    random = np.random.default_rng(seed)
    drawn = []
    for _ in range(rounds):
        times = np.bincount(random.integers(len(names), size=len(names)), minlength=len(names))
        drawn.append(summary(results, times[of]))
    return {
        key: [float(v) for v in np.percentile([d[key] or 0.0 for d in drawn], [2.5, 97.5])]
        for key in ("map50", "map50_95")
    }


def gain(
    before: Mapping[str, ClassResult],
    after: Mapping[str, ClassResult],
    places: Sequence[str],
    rounds: int = 1000,
    seed: int = 0,
) -> dict[str, Any]:
    """Change in mAP50 with its 95% interval, drawing the same places for both models."""
    names, of = np.unique(np.array(places), return_inverse=True)
    random = np.random.default_rng(seed)

    def change(weights: Array) -> float:
        return (summary(after, weights)["map50"] or 0) - (summary(before, weights)["map50"] or 0)

    drawn = [
        change(np.bincount(random.integers(len(names), size=len(names)), minlength=len(names))[of])
        for _ in range(rounds)
    ]
    return {
        "map50_gain": change(np.ones(len(places))),
        "interval_95": [float(v) for v in np.percentile(drawn, [2.5, 97.5])],
        "rounds": rounds,
    }


def evaluate(
    scenes: Sequence[Scene], classes: Sequence[str], confidence: float, rounds: int = 200
) -> dict[str, Any]:
    results = {c: collect(scenes, c) for c in classes}
    every = np.ones(len(scenes))
    per_class = {}
    for label, result in results.items():
        ap = result.average_precision(every)
        missing = bool(np.isnan(ap[0]))
        per_class[label] = {
            "ap50": None if missing else float(ap[0]),
            "ap50_95": None if missing else float(ap.mean()),
            **result.at(confidence, every),
        }
    present = [v for v in per_class.values() if v["vehicles"]]
    return {
        "pictures": len(scenes),
        "places": len({s.place for s in scenes}),
        "vehicles": sum(v["vehicles"] for v in per_class.values()),
        **summary(results, every),
        "intervals_95": intervals(results, [s.place for s in scenes], rounds) if rounds else None,
        "precision": float(np.mean([v["precision"] or 0 for v in present])) if present else None,
        "recall": float(np.mean([v["recall"] for v in present])) if present else None,
        "per_class": per_class,
    }


def confusion(
    scenes: Sequence[Scene], classes: Sequence[str], confidence: float
) -> dict[str, dict[str, int]]:
    """Rows are the labelled class, columns the reported one, matched by position alone."""
    names = [*classes, BACKGROUND]
    table = {t: dict.fromkeys(names, 0) for t in names}
    for scene in scenes:
        found = sorted(
            (f for f in scene.found if f.confidence >= confidence and f.box.label in classes),
            key=lambda f: -f.confidence,
        )
        truth = [b for b in scene.truth if b.label in classes]
        ignored = [b for b in scene.truth if b.label == IGNORE]
        matched, skip = match(
            _array([f.box for f in found]), _array(truth), _array(ignored), THRESHOLDS[:1]
        )
        for f, t, left_out in zip(found, matched[0], skip[0], strict=True):
            if not left_out:
                table[truth[t].label if t >= 0 else BACKGROUND][f.box.label] += 1
        for t in set(range(len(truth))) - set(matched[0].tolist()):
            table[truth[t].label][BACKGROUND] += 1
    return table


def recall_of(
    scenes: Sequence[Scene],
    classes: Sequence[str],
    confidence: float,
    wanted: Callable[[Box, Sequence[Box]], bool],
) -> dict[str, float | int | None]:
    """Share found, with the right class, of the labelled vehicles that wanted() accepts."""
    total = right = 0
    for scene in scenes:
        for label in classes:
            truth = [b for b in scene.truth if b.label == label]
            found = sorted(
                (f for f in scene.found if f.box.label == label and f.confidence >= confidence),
                key=lambda f: -f.confidence,
            )
            matched, _ = match(
                _array([f.box for f in found]), _array(truth), _array([]), THRESHOLDS[:1]
            )
            hits = set(matched[0].tolist())
            for index, box in enumerate(truth):
                if wanted(box, scene.truth):
                    total += 1
                    right += index in hits
    return {"recall": right / total if total else None, "vehicles": total}


def hidden_share(box: Box, others: Sequence[Box]) -> float:
    """Largest part of a box covered by one box that is nearer to the camera (lower in the picture).

    A stand-in for occlusion, which UVH-26 does not label.
    """
    share = 0.0
    for other in others:
        if other is not box and other.bottom > box.bottom:
            width = min(box.right, other.right) - max(box.left, other.left)
            height = min(box.bottom, other.bottom) - max(box.top, other.top)
            if width > 0 and height > 0:
                share = max(share, width * height / box.area)
    return share
