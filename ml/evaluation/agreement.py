"""How well two people agree who labelled the same recording on their own.

    python ml/evaluation/agreement.py boxes a.xml b.xml --output agreement.json
    python ml/evaluation/agreement.py crossings a.tsv b.tsv --output agreement.json
    python ml/evaluation/agreement.py tracks a.xml b.xml --output agreement.json

Below 0.8 the rules in docs/ANNOTATION.md are discussed and the work is repeated. Every difference
is listed, so that a third person can decide it.
"""

import argparse
import json
import sys
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]

from ml.datasets.annotations import (  # noqa: E402
    Crossing,
    Sheet,
    Tracks,
    read_crossings,
    read_sheets,
    read_tracks,
)
from ml.datasets.taxonomy import CLASSES, IGNORE  # noqa: E402
from ml.evaluation import tracking_metrics  # noqa: E402
from ml.evaluation.detection_metrics import _array, overlaps  # noqa: E402

ENOUGH = 0.8
SAME_VEHICLE = 0.5  # overlap
SAME_CROSSING_MS = 1000.0  # as in matching.py
NAMES = (*CLASSES, IGNORE)


def kappa(
    pairs: Sequence[tuple[str, str]], names: Sequence[str], ordered: bool = False
) -> float | None:
    """Cohen's kappa. For ordered names, a difference of two steps weighs four times one step."""
    if not pairs:
        return None
    table = np.zeros((len(names), len(names)))
    for a, b in pairs:
        table[names.index(a), names.index(b)] += 1
    table /= table.sum()
    steps = np.abs(np.subtract.outer(np.arange(len(names)), np.arange(len(names))))
    cost = steps.astype(float) ** 2 if ordered else (steps > 0).astype(float)
    chance = float((np.outer(table.sum(1), table.sum(0)) * cost).sum())
    # With one class only, chance alone explains everything and kappa says nothing.
    return None if chance == 0 else 1 - float((table * cost).sum()) / chance


def _classes(pairs: Sequence[tuple[str, str]]) -> dict[str, Any]:
    both = Counter(pairs)
    return {
        "kappa": kappa(pairs, NAMES),
        "same_class": sum(a == b for a, b in pairs) / len(pairs) if pairs else None,
        "per_class": {
            c: {
                "same": both[c, c],
                "different": sum(n for (a, b), n in both.items() if (a == c) != (b == c)),
            }
            for c in NAMES
            if any(c in pair for pair in both)
        },
        "confused": {f"{a} / {b}": n for (a, b), n in sorted(both.items()) if a != b},
    }


def boxes(first: Mapping[str, Sheet], second: Mapping[str, Sheet]) -> dict[str, Any]:
    if set(first) != set(second):
        raise SystemExit("The two people did not label the same pictures")
    pairs: list[tuple[str, str]] = []
    fits: list[float] = []
    total, differences = 0, []
    for name in sorted(first):
        a, b = first[name].vehicles, second[name].vehicles
        total += len(a) + len(b)
        fit = overlaps(_array([v.box for v in a]), _array([v.box for v in b]))
        rows, columns = tracking_metrics.assign(np.where(fit >= SAME_VEHICLE, fit, 0))
        found = [
            (int(i), int(j))
            for i, j in zip(rows, columns, strict=True)
            if fit[i, j] >= SAME_VEHICLE
        ]
        for i, j in found:
            labels = a[i].box.label, b[j].box.label
            pairs.append(labels)
            fits.append(float(fit[i, j]))
            if labels[0] != labels[1]:
                differences.append({"picture": name, "first": labels[0], "second": labels[1]})
        for who, items, used in (
            ("first", a, {i for i, _ in found}),
            ("second", b, {j for _, j in found}),
        ):
            differences += [
                {"picture": name, "only": who, "class": v.box.label}
                for n, v in enumerate(items)
                if n not in used
            ]
    share = 2 * len(pairs) / total if total else None
    classes = _classes(pairs)
    return {
        "pictures": len(first),
        "drawn_by_both": share,
        "mean_overlap": float(np.mean(fits)) if fits else None,
        **classes,
        "enough": bool(share and share >= ENOUGH and (classes["kappa"] or 0) >= ENOUGH),
        "differences": differences,
    }


def crossings(first: Sequence[Crossing], second: Sequence[Crossing]) -> dict[str, Any]:
    """Pair in time order on each line; direction and class are compared, not required."""
    pairs: list[tuple[Crossing, Crossing]] = []
    for line in {c.line for c in (*first, *second)}:
        a = sorted((c for c in first if c.line == line), key=lambda c: c.time_ms)
        b = sorted((c for c in second if c.line == line), key=lambda c: c.time_ms)
        near = np.abs(np.subtract.outer([c.time_ms for c in a], [c.time_ms for c in b])).reshape(
            len(a), len(b)
        )
        # Among possible pairs, prefer the same direction and class, then the nearer time.
        score = np.array(
            [
                [
                    0.0
                    if near[i, j] > SAME_CROSSING_MS
                    else 10.0
                    + 2 * (x.direction == y.direction)
                    + (x.label == y.label)
                    + (1 - near[i, j] / SAME_CROSSING_MS) / 2
                    for j, y in enumerate(b)
                ]
                for i, x in enumerate(a)
            ]
        ).reshape(len(a), len(b))
        rows, columns = tracking_metrics.assign(score)
        pairs += [(a[i], b[j]) for i, j in zip(rows, columns, strict=True) if score[i, j] > 0]
    total = len(first) + len(second)
    share = 2 * len(pairs) / total if total else None
    used = {id(c) for pair in pairs for c in pair}
    classes = _classes([(a.label, b.label) for a, b in pairs])
    direction = sum(a.direction == b.direction for a, b in pairs) / len(pairs) if pairs else None
    return {
        "first": len(first),
        "second": len(second),
        "seen_by_both": share,
        "same_direction": direction,
        "median_time_difference_ms": float(
            np.median([abs(a.time_ms - b.time_ms) for a, b in pairs])
        )
        if pairs
        else None,
        **classes,
        "enough": bool(
            share
            and share >= ENOUGH
            and (direction or 0) >= ENOUGH
            and (classes["kappa"] or 0) >= ENOUGH
        ),
        "differences": [
            {"at_ms": a.time_ms, "first": [a.direction, a.label], "second": [b.direction, b.label]}
            for a, b in pairs
            if (a.direction, a.label) != (b.direction, b.label)
        ]
        + [
            {"at_ms": c.time_ms, "only": who, "seen": [c.direction, c.label]}
            for who, items in (("first", first), ("second", second))
            for c in items
            if id(c) not in used
        ],
    }


def tracks(first: Tracks, second: Tracks) -> dict[str, Any]:
    """Does each vehicle keep one number for both? The first person stands in for the truth."""
    if set(first.frames) != set(second.frames):
        raise SystemExit("The two people did not label the same frames")
    frames = [
        tracking_metrics.frame_of(
            [(n, v.box) for n, v in first.frames[f]], [(n, v.box) for n, v in second.frames[f]]
        )
        for f in sorted(first.frames)
    ]
    found = tracking_metrics.evaluate({"clip": frames})["clip"]
    return {**found, "enough": (found["idf1"] or 0) >= ENOUGH}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=["boxes", "crossings", "tracks"])
    parser.add_argument("first", type=Path)
    parser.add_argument("second", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.kind == "boxes":
        report = boxes(read_sheets(args.first), read_sheets(args.second))
    elif args.kind == "crossings":
        report = crossings(read_crossings(args.first), read_crossings(args.second))
    else:
        report = tracks(read_tracks(args.first), read_tracks(args.second))
    args.output.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({k: v for k, v in report.items() if k != "differences"}, indent=1))
    print("Enough agreement" if report["enough"] else f"NOT enough: below {ENOUGH}")


if __name__ == "__main__":
    main()
