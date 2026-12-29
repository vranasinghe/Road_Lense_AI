"""Can a model's confidence be taken at its word? Measured on VALIDATION pictures from India.

    python ml/evaluation/analyse_confidence.py --output docs/evidence/my-confidence.json

Detections are put into groups by confidence. In a well calibrated model, about 70% of those near
0.7 are right. 'Right' means the same class and an overlap of at least 0.5 with a labelled vehicle
that no better detection has taken. Some distant vehicles have no label, so the true share is a
little higher. The baseline is judged on the classes that it knows; the others count neither way.
"""

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]

from app.vision.detector import VehicleDetector  # noqa: E402
from ml.datasets.taxonomy import CLASSES, IGNORE, SHARED  # noqa: E402
from ml.evaluation import detection_metrics as metrics  # noqa: E402
from ml.evaluation.detection_metrics import Scene  # noqa: E402
from ml.evaluation.evaluate_detector import (  # noqa: E402
    CONFIDENCE,
    SIZE,
    find_model,
    look,
    read_scenes,
    relabel,
)

MODELS = ("yolo26n-v8.4.0", "roadlens7n", "roadlens7s")
EDGES = (CONFIDENCE, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.01)


def judged(scenes: Sequence[Scene], classes: Sequence[str]) -> list[tuple[float, bool]]:
    """The confidence of every detection that counts, and whether it was right."""
    result = []
    for scene in scenes:
        ignored = metrics._array([b for b in scene.truth if b.label == IGNORE])
        for label in classes:
            found = sorted(
                (f for f in scene.found if f.box.label == label and f.confidence >= CONFIDENCE),
                key=lambda f: -f.confidence,
            )
            truth = metrics._array([b for b in scene.truth if b.label == label])
            matched, skip = metrics.match(
                metrics._array([f.box for f in found]), truth, ignored, metrics.THRESHOLDS[:1]
            )
            result += [
                (f.confidence, bool(m >= 0))
                for f, m, s in zip(found, matched[0], skip[0], strict=True)
                if not s
            ]
    return result


def calibration(pairs: Sequence[tuple[float, bool]]) -> dict[str, Any]:
    confidence = np.array([c for c, _ in pairs])
    right = np.array([r for _, r in pairs], float)
    groups, error = [], 0.0
    for low, high in zip(EDGES, EDGES[1:], strict=False):
        inside = (confidence >= low) & (confidence < high)
        if n := int(inside.sum()):
            said, true = float(confidence[inside].mean()), float(right[inside].mean())
            error += n / len(pairs) * abs(said - true)
            groups.append(
                {"from": low, "detections": n, "said": round(said, 3), "right": round(true, 3)}
            )
    return {"detections": len(pairs), "calibration_error": round(error, 4), "groups": groups}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", choices=["cpu", "cuda"], default="cuda")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    pictures = read_scenes("uvh26-7c-v1", "val")
    report: dict[str, Any] = {
        "note": "Indian validation pictures. Not Sri Lanka, and not the test set",
        "date": datetime.now(UTC).date().isoformat(),
        "pictures": len(pictures),
        "models": {},
    }
    for name in MODELS:
        path, sha256, classes = find_model(name)
        detector = VehicleDetector(path, sha256, args.device, SIZE, classes)
        scenes = [replace(s, found=look(detector, cv2.imread(str(p)))) for p, s in pictures]
        able: Sequence[str] = CLASSES if len(classes) == len(CLASSES) else SHARED
        if able is SHARED:
            scenes = relabel(scenes, lambda c: c if c in SHARED else None)
        report["models"][name] = {
            "sha256": sha256,
            "all": calibration(judged(scenes, able)),
            "each_class": {
                c: {k: v for k, v in calibration(judged(scenes, [c])).items() if k != "groups"}
                | {"right": round(float(np.mean([r for _, r in judged(scenes, [c])] or [0])), 3)}
                for c in able
            },
        }
        print(name, json.dumps(report["models"][name]), flush=True)
    args.output.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
