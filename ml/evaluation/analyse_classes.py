"""Why vans are missed, and whether three-wheelers are known by their colour. VALIDATION data only.

    python ml/evaluation/analyse_classes.py roadlens7n roadlens7s --output my-analysis.json

Vans are divided by the source's own finer types, size, hiding and brightness. For three-wheelers
the boxes are recoloured, which is SYNTHETIC: it asks how much a model relies on the green and
yellow of Bengaluru, and says nothing about real Sri Lankan vehicles. Number plates are also
hidden artificially, to see whether blurring them for privacy would change the scores.
"""

import argparse
import json
import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]

from app.vision.detector import VehicleDetector  # noqa: E402
from ml.datasets import prepare  # noqa: E402
from ml.datasets.frames import blur  # noqa: E402
from ml.datasets.records import Box, overlap  # noqa: E402
from ml.datasets.taxonomy import CLASSES, UVH_26  # noqa: E402
from ml.evaluation import detection_metrics as metrics  # noqa: E402
from ml.evaluation.detection_metrics import Found, Scene  # noqa: E402
from ml.evaluation.evaluate_detector import CONFIDENCE, find_model, look, read_scenes  # noqa: E402

Image = np.ndarray[Any, np.dtype[Any]]
VERSION = "uvh26-7c-v1"
COLOURS = {"red": 0, "yellow": 28, "green": 60, "blue": 112}  # OpenCV hue, 0 to 179


def answer(box: Box, found: Sequence[Found]) -> str:
    """What the model called the vehicle in this place."""
    near = [f for f in found if f.confidence >= CONFIDENCE and overlap(f.box, box) >= 0.5]
    return max(near, key=lambda f: f.confidence).box.label if near else "not found"


def part(image: Image, box: Box) -> Image:
    height, width = image.shape[:2]
    return image[
        int(box.top * height) : int(np.ceil(box.bottom * height)),
        int(box.left * width) : int(np.ceil(box.right * width)),
    ]


def recolour(image: Image, boxes: Sequence[Box], hue: int) -> Image:
    """Give the painted parts of each box one hue. Grey parts, glass and shadow stay."""
    result = image.copy()
    for box in boxes:
        piece = part(result, box)
        hsv = cv2.cvtColor(piece, cv2.COLOR_BGR2HSV)
        hsv[..., 0] = np.where(hsv[..., 1] > 60, hue, hsv[..., 0])
        piece[...] = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
    return result


def paint(hue: int) -> Callable[[Image, Scene], Image]:
    """Recolour the three-wheelers of a picture."""

    def change(image: Image, scene: Scene) -> Image:
        return recolour(image, [b for b in scene.truth if b.label == "three_wheeler"], hue)

    return change


def grey(image: Image, _: Scene) -> Image:
    return np.asarray(cv2.cvtColor(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR))


def plate(box: Box) -> Box:
    """Where a number plate would be: low in the middle, a third of the width."""
    width, height = box.right - box.left, box.bottom - box.top
    return Box(
        "private",
        box.left + width * 0.33,
        box.top + height * 0.68,
        box.left + width * 0.67,
        box.top + height * 0.82,
    )


def fine_types() -> dict[tuple[str, int, int], str]:
    """The source's own class of each box, found again by picture and place."""
    result = {}
    for name in ("Train", "Val"):
        file = prepare.FOLDER / f"UVH-26-MV-{name}.json"
        document = json.loads(file.read_text(encoding="utf-8"))
        kinds = {c["id"]: c["name"] for c in document["categories"]}
        images = {i["id"]: i for i in document["images"]}
        for a in document["annotations"]:
            image, kind = images[a["image_id"]], kinds[a["category_id"]]
            x, y = max(a["bbox"][0], 0) / image["width"], max(a["bbox"][1], 0) / image["height"]
            if UVH_26[kind] == "van":
                result[image["file_name"], round(x * 1e4), round(y * 1e4)] = kind
    return result


def table(rows: Sequence[dict[str, Any]], key: str) -> dict[str, dict[str, Any]]:
    groups: dict[str, Counter[str]] = defaultdict(Counter)
    places: dict[str, set[str]] = defaultdict(set)
    for row in rows:
        groups[str(row[key])][row["called"]] += 1
        places[str(row[key])].add(row["place"])
    return {
        name: {
            "vehicles": counts.total(),
            "places": len(places[name]),
            "recall": round(counts["van"] / counts.total(), 3),
            "called": dict(counts.most_common()),
        }
        for name, counts in sorted(groups.items())
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("models", nargs="+")
    parser.add_argument("--device", choices=["cpu", "cuda"], default="cuda")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--crops", type=Path, help="folder for pictures of missed vans")
    args = parser.parse_args()
    kinds = fine_types()
    pictures = [(p, s, cv2.imread(str(p))) for p, s in read_scenes(VERSION, "val")]
    dark = float(np.median([i.mean() for _, _, i in pictures]))
    report: dict[str, Any] = {
        "date": datetime.now(UTC).date().isoformat(),
        "dataset": VERSION,
        "split": "val",
        "models": {},
    }
    for name in args.models:
        path, sha256, classes = find_model(name)
        detector = VehicleDetector(path, sha256, args.device, 640, classes)

        def run(
            change: Callable[[Image, Scene], Image],
            chosen: Sequence[tuple[Path, Scene, Any]],
            with_: VehicleDetector = detector,
        ) -> list[Scene]:
            return [replace(s, found=look(with_, change(i, s))) for _, s, i in chosen]

        plain = run(lambda i, s: i, pictures)
        rows, false_vans = [], Counter[str]()
        for scene, (_, _, image) in zip(plain, pictures, strict=True):
            for number, box in enumerate(scene.truth):
                if box.label != "van":
                    continue
                height = (box.bottom - box.top) * 360
                called = answer(box, scene.found)
                corner = scene.name, round(box.left * 1e4), round(box.top * 1e4)
                rows.append(
                    {
                        "place": scene.place,
                        "called": called,
                        "source type": kinds.get(corner, "unknown"),
                        "height at 640": "under 32 px"
                        if height < 32
                        else "32 to 96 px"
                        if height < 96
                        else "over 96 px",
                        "hidden": "30% or more"
                        if metrics.hidden_share(box, scene.truth) >= 0.3
                        else "less",
                        "picture": "darker half" if image.mean() < dark else "brighter half",
                    }
                )
                if args.crops and called != "van":
                    args.crops.mkdir(parents=True, exist_ok=True)
                    crop = cv2.resize(part(image, box), (200, 200))
                    file = args.crops / f"{name}_{called}_{Path(scene.name).stem}_{number}.png"
                    cv2.imwrite(str(file), crop)
            for f in scene.found:
                if f.box.label == "van" and f.confidence >= CONFIDENCE:
                    fits = [b for b in scene.truth if overlap(b, f.box) >= 0.5]
                    best = max(fits, key=lambda b: overlap(b, f.box), default=None)
                    false_vans[best.label if best else "no label"] += 1

        threes = [p for p in pictures if any(b.label == "three_wheeler" for b in p[1].truth)]

        def recall(scenes: Sequence[Scene]) -> dict[str, Any]:
            boxes = [(b, s.found) for s in scenes for b in s.truth if b.label == "three_wheeler"]
            called = Counter(answer(b, f) for b, f in boxes)
            return {
                "vehicles": len(boxes),
                "recall": round(called["three_wheeler"] / len(boxes), 3),
                "called": dict(called.most_common()),
            }

        names = {s.name for _, s, _ in threes}
        blurred = run(lambda i, s: blur(i, [plate(b) for b in s.truth]), pictures)
        before = metrics.evaluate(plain, CLASSES, CONFIDENCE, 0)
        after = metrics.evaluate(blurred, CLASSES, CONFIDENCE, 0)
        report["models"][name] = {
            "sha256": sha256,
            "vans": {
                "all": table([{**r, "all": "all"} for r in rows], "all")["all"],
                **{
                    k: table(rows, k) for k in ("source type", "height at 640", "hidden", "picture")
                },
                "reported_vans_that_are": dict(false_vans.most_common()),
            },
            "three_wheelers": {
                "as photographed": recall([s for s in plain if s.name in names]),
                **{
                    f"SYNTHETIC: painted {c}": recall(run(paint(h), threes))
                    for c, h in COLOURS.items()
                },
                "SYNTHETIC: whole picture grey": recall(run(grey, threes)),
            },
            "SYNTHETIC: number plates hidden": {
                "map50_before": before["map50"],
                "map50_after": after["map50"],
                "ap50_change": {
                    c: round(after["per_class"][c]["ap50"] - before["per_class"][c]["ap50"], 4)
                    for c in CLASSES
                },
            },
        }
        print(f"{name} done", flush=True)
    rows_, splits = [], defaultdict(Counter[str])
    lines = (prepare.MANIFESTS / f"{VERSION}.tsv").read_text(encoding="utf-8").splitlines()[1:]
    split_of = {line.split("\t")[0]: line.split("\t")[1] for line in lines}
    for (picture, _, _), kind in kinds.items():
        if picture in split_of and split_of[picture] != "test":
            splits[split_of[picture]][kind] += 1
        rows_.append(kind)
    report["van_source_types"] = {
        "in the whole source": dict(Counter(rows_).most_common()),
        **{k: dict(v.most_common()) for k, v in sorted(splits.items())},
    }
    args.output.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
