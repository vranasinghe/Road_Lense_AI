"""Score detectors on the prepared pictures, through the same code that the server uses.

    python ml/evaluation/evaluate_detector.py yolo26n-v8.4.0 roadlens7n --split val
    python ml/evaluation/evaluate_detector.py ... --split test --final "why this run is needed"

A model is a version in vision/models.json or an experiment in ml/experiments/. The first one is
the baseline of the comparison. The test set is for one final measurement, not for choosing
anything, so each use of it is written to ml/experiments/test_runs.json.
"""

import argparse
import json
import platform
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]

from app.core.config import MODELS  # noqa: E402
from app.vision.detector import VehicleDetector  # noqa: E402
from app.vision.models import RECORDS  # noqa: E402
from app.vision.types import VehicleClass  # noqa: E402
from ml.datasets import prepare  # noqa: E402
from ml.datasets.records import Box, Picture, read_coco  # noqa: E402
from ml.datasets.taxonomy import CLASSES, IGNORE, SHARED, UVH_26  # noqa: E402
from ml.evaluation import detection_metrics as metrics  # noqa: E402
from ml.evaluation.detection_metrics import Found, Scene  # noqa: E402

EXPERIMENTS = ROOT / "ml" / "experiments"
FLOOR = 0.001  # average precision needs the unlikely detections too
CONFIDENCE = 0.25  # the server's own default, chosen before any test
SIZE = 640
HIDDEN = 0.3
TIMED = 100


def find_model(name: str) -> tuple[Path, str, dict[str, VehicleClass]]:
    if name in RECORDS:
        record = RECORDS[name]
        return MODELS / record.file, record.sha256, dict(record.classes)
    path = EXPERIMENTS / f"{name}.json"
    if not path.is_file():
        raise SystemExit(f"{name} is neither a recorded version nor an experiment")
    checkpoint = json.loads(path.read_text(encoding="utf-8"))["checkpoint"]
    return MODELS / checkpoint["file"], checkpoint["sha256"], {c: VehicleClass(c) for c in CLASSES}


def look(detector: VehicleDetector, image: Any) -> tuple[Found, ...]:
    height, width = image.shape[:2]
    return tuple(
        Found(
            Box(
                d.vehicle_class.value,
                d.box[0] / width,
                d.box[1] / height,
                d.box[2] / width,
                d.box[3] / height,
            ),
            d.confidence,
        )
        for d in detector.infer(image, SIZE, FLOOR).detections
    )


def read_scenes(version: str, split: str) -> list[tuple[Path, Scene]]:
    """Truth comes from the source's labels, because YOLO files cannot say which to ignore."""
    truth: dict[str, Picture] = {}
    for part in ("Train", "Val"):
        text = (prepare.FOLDER / f"UVH-26-MV-{part}.json").read_text(encoding="utf-8")
        truth |= {p.name: p for p in read_coco(json.loads(text), UVH_26)[0]}
    rows = (prepare.MANIFESTS / f"{version}.tsv").read_text(encoding="utf-8").splitlines()[1:]
    group = {name: place for name, _, place, _ in (row.split("\t") for row in rows)}
    return [
        (
            path,
            Scene(
                f"{path.stem}.png", group[f"{path.stem}.png"], truth[f"{path.stem}.png"].boxes, ()
            ),
        )
        for path in prepare.pictures_of(version, split)
    ]


def relabel(scenes: Sequence[Scene], change: Callable[[str], str | None]) -> list[Scene]:
    """Rename classes; None drops a detection and turns a labelled vehicle into an ignored one."""
    return [
        replace(
            s,
            truth=tuple(replace(b, label=change(b.label) or IGNORE) for b in s.truth),
            found=tuple(
                Found(replace(f.box, label=new), f.confidence)
                for f in s.found
                if (new := change(f.box.label)) is not None
            ),
        )
        for s in scenes
    ]


def light_of(image: Any) -> tuple[float, bool]:
    """Brightness, and whether the camera had switched to its colourless infrared mode."""
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    return float(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY).mean()), float(hsv[..., 1].mean()) < 5


def subgroups(
    scenes: Sequence[Scene], light: Sequence[tuple[float, bool]], classes: Sequence[str]
) -> dict[str, Any]:
    count = [len(s.truth) for s in scenes]
    dark = float(np.percentile([b for b, _ in light], 25))
    choices: dict[str, Callable[[int], bool]] = {
        "sparse: 1 to 9 vehicles": lambda i: count[i] < 10,
        "medium: 10 to 19 vehicles": lambda i: 10 <= count[i] < 20,
        "dense: 20 or more vehicles": lambda i: count[i] >= 20,
        "darkest quarter of the pictures": lambda i: light[i][0] <= dark,
        "other three quarters": lambda i: light[i][0] > dark,
        "infrared mode, in low light": lambda i: light[i][1],
        "colour": lambda i: not light[i][1],
    }
    result: dict[str, Any] = {"pictures": {}, "vehicles": {}}
    for name, belongs in choices.items():
        chosen = [s for i, s in enumerate(scenes) if belongs(i)]
        if chosen:
            found = metrics.evaluate(chosen, classes, CONFIDENCE)
            result["pictures"][name] = {
                k: found[k]
                for k in (
                    "pictures",
                    "places",
                    "vehicles",
                    "map50",
                    "map50_95",
                    "intervals_95",
                    "recall",
                )
            }
    sizes: dict[str, Callable[[Box, Sequence[Box]], bool]] = {
        f"at least {HIDDEN:.0%} hidden by a nearer vehicle": lambda b, o: (
            metrics.hidden_share(b, o) >= HIDDEN
        ),
        "less hidden": lambda b, o: metrics.hidden_share(b, o) < HIDDEN,
        "small: under 32 px high at 640": lambda b, _: (b.bottom - b.top) * SIZE * 9 / 16 < 32,
        "32 to 96 px high": lambda b, _: 32 <= (b.bottom - b.top) * SIZE * 9 / 16 < 96,
        "over 96 px high": lambda b, _: (b.bottom - b.top) * SIZE * 9 / 16 >= 96,
    }
    for name, wanted in sizes.items():
        result["vehicles"][name] = metrics.recall_of(scenes, classes, CONFIDENCE, wanted)
    return result


def speed(
    path: Path, sha256: str, classes: Any, device: Any, images: Sequence[Any]
) -> dict[str, Any]:
    detector = VehicleDetector(path, sha256, device, SIZE, classes)
    for image in images[:5]:
        detector.infer(image, SIZE)
    totals, inference = [], []
    for image in images:
        begun = time.perf_counter()
        inference.append(detector.infer(image, SIZE).times.inference)
        totals.append((time.perf_counter() - begun) * 1e3)
    return {
        "pictures": len(images),
        "median_ms": round(float(np.median(totals)), 1),
        "p95_ms": round(float(np.percentile(totals, 95)), 1),
        "inference_median_ms": round(float(np.median(inference)), 1),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("models", nargs="+")
    parser.add_argument("--dataset", default="uvh26-7c-v1")
    parser.add_argument("--split", choices=["val", "test"], default="val")
    parser.add_argument("--final", metavar="REASON", help="required for the test set")
    parser.add_argument("--device", choices=["cpu", "cuda"], default="cuda")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.split == "test" and not args.final:
        raise SystemExit("The test set is for a final measurement. Say why with --final")
    specs = {name: find_model(name) for name in args.models}
    pictures = read_scenes(args.dataset, args.split)
    if args.split == "test":
        log = EXPERIMENTS / "test_runs.json"
        runs = json.loads(log.read_text(encoding="utf-8")) if log.exists() else []
        runs.append(
            {
                "at": datetime.now(UTC).isoformat(timespec="seconds"),
                "dataset": args.dataset,
                "models": {name: spec[1] for name, spec in specs.items()},
                "reason": args.final,
            }
        )
        log.write_text(json.dumps(runs, indent=2) + "\n", encoding="utf-8", newline="\n")

    manifest = json.loads((prepare.MANIFESTS / f"{args.dataset}.json").read_text())
    report: dict[str, Any] = {
        "date": datetime.now(UTC).date().isoformat(),
        "dataset": args.dataset,
        "dataset_digest": manifest["digest"],
        "split": args.split,
        "input_size": SIZE,
        "confidence": CONFIDENCE,
        "machine": platform.processor(),
        "models": {},
    }
    shared: dict[str, dict[str, metrics.ClassResult]] = {}
    images = [cv2.imread(str(path)) for path, _ in pictures[:TIMED]]
    for name, (path, sha256, classes) in specs.items():
        detector = VehicleDetector(path, sha256, args.device, SIZE, classes)
        scenes, light = [], []
        for file, scene in pictures:
            image = cv2.imread(str(file))
            light.append(light_of(image))
            scenes.append(replace(scene, found=look(detector, image)))
        both = relabel(scenes, lambda c: c if c in SHARED else None)
        anything = relabel(scenes, lambda c: "vehicle" if c != IGNORE else None)
        shared[name] = {c: metrics.collect(both, c) for c in SHARED}
        own = [c for c in CLASSES if c in {v.value for v in classes.values()}]
        full = set(own) == set(CLASSES)
        report["models"][name] = {
            "sha256": sha256,
            "bytes": path.stat().st_size,
            "all_seven_classes": metrics.evaluate(scenes, CLASSES, CONFIDENCE) if full else None,
            "shared_classes": metrics.evaluate(both, SHARED, CONFIDENCE),
            "any_vehicle": metrics.evaluate(anything, ["vehicle"], CONFIDENCE),
            "confusion": metrics.confusion(scenes, CLASSES, CONFIDENCE),
            "conditions": subgroups(both, light, SHARED)
            | {"seven_classes": subgroups(scenes, light, CLASSES) if full else None},
            "speed": {
                "cpu": speed(path, sha256, classes, "cpu", images),
                "gpu": speed(path, sha256, classes, "cuda", images)
                if args.device == "cuda"
                else None,
            },
        }
        print(f"{name} done", flush=True)
    first, *others = args.models
    places = [s.place for _, s in pictures]
    report["gain_over_" + first] = {
        name: metrics.gain(shared[first], shared[name], places) for name in others
    }
    args.output.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
