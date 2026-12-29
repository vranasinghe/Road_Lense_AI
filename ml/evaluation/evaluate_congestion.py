"""Compare the rule-based congestion level with hand-labelled windows of real road clips.

How to run it: docs/DEVELOPMENT.md

It also states whether there are enough labels to train and compare supervised models. While there
are not, no such model is trained, because its score would mean nothing.
"""

import argparse
import json
import platform
import sys
import time
from collections import Counter
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT)]

from app.analytics.congestion import LEVELS, Congestion, CongestionSettings, Level  # noqa: E402
from app.analytics.counting.counter import observe  # noqa: E402
from app.analytics.counting.geometry import Point, Region  # noqa: E402
from app.analytics.intelligence import TrafficIntelligence  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.tracking.tracker import SessionTracker  # noqa: E402
from app.vision.detector import VehicleDetector  # noqa: E402
from app.vision.interface import Detector  # noqa: E402
from app.vision.stability import CameraWatch  # noqa: E402
from ml.evaluation.evaluate_clips import CLIPS, read  # noqa: E402

LABELS = Path(__file__).with_name("congestion_labels.json")

# Needed before Logistic Regression, Random Forest and XGBoost may be compared.
# docs/ANALYTICS.md explains each number and the protocol, which always holds out whole sites.
MIN_WINDOWS = 100
MIN_SITES = 5
MIN_PER_LEVEL = 15
MIN_LABELLERS = 2


def readiness(labels: Sequence[tuple[str, Level]], labellers: int) -> list[str]:
    """What is missing before supervised models can be compared. Labels are (site, level)."""
    missing = []
    if len(labels) < MIN_WINDOWS:
        missing.append(f"{len(labels)} of {MIN_WINDOWS} labelled windows")
    sites = {site for site, _ in labels}
    if len(sites) < MIN_SITES:
        missing.append(f"{len(sites)} of {MIN_SITES} sites")
    if labellers < MIN_LABELLERS:
        missing.append(f"{labellers} of {MIN_LABELLERS} independent labellers")
    for level in LEVELS:
        windows = [site for site, found in labels if found is level]
        if len(windows) < MIN_PER_LEVEL:
            missing.append(f"{len(windows)} of {MIN_PER_LEVEL} windows of {level.value}")
        elif len(set(windows)) < 2:
            missing.append(f"{level.value} at more than one site")
    return missing


def score(pairs: Sequence[tuple[Level, Level]]) -> dict[str, Any]:
    """Pairs of (label, estimate). A window without an estimate counts as wrong."""
    given = [(label, found) for label, found in pairs if found is not Level.INSUFFICIENT_DATA]
    f1 = []
    for level in {label for label, _ in pairs} | {found for _, found in given}:
        right = sum(label is found is level for label, found in pairs)
        wrong = sum((label is level) != (found is level) for label, found in pairs)
        f1.append(2 * right / (2 * right + wrong))
    order = LEVELS.index
    return {
        "windows": len(pairs),
        "without_estimate": len(pairs) - len(given),
        "same_level": sum(label is found for label, found in pairs),
        "within_one_level": sum(abs(order(label) - order(found)) <= 1 for label, found in given),
        "macro_f1": round(sum(f1) / len(f1), 3) if f1 else None,
        "confusion": [
            {"label": label, "estimate": found, "windows": count}
            for (label, found), count in sorted(Counter(pairs).items())
        ],
    }


def run_clip(device: str, windows: Sequence[dict[str, Any]]) -> list[tuple[Any, ...]]:
    """One clip in a process of its own, because decoding large clips is slow."""
    config = get_settings()
    detector = VehicleDetector(config.weights_path, config.weights_sha256, device, 640)
    return run(detector, windows, config.congestion)


def run(
    detector: Detector, windows: Sequence[dict[str, Any]], settings: CongestionSettings
) -> list[tuple[Congestion, list[str], float]]:
    """The estimate at the end of each window of one clip. Every window starts from nothing."""
    results = []
    states: list[Any] = [None] * len(windows)
    vehicles_ms = [0.0] * len(windows)
    for now, frame in read(CLIPS / windows[0]["file"]):
        height, width = frame.shape[:2]
        found = detector.detect(frame, 640)
        for i, window in enumerate(windows):
            if not window["from_ms"] <= now < window["to_ms"]:
                continue
            if states[i] is None:
                region = Region(tuple(Point(*p) for p in window["region"]))
                traffic = TrafficIntelligence([region], None, settings)
                states[i] = SessionTracker(), CameraWatch(), traffic
            tracker, camera, traffic = states[i]
            tracked = tracker.update(found, (height, width), now)
            pose = camera.check(frame, now, [d.box for d in found])
            traffic.update(now, observe(tracked, width, height), [], width / height, pose)
            vehicles_ms[i] = now
    for state, last in zip(states, vehicles_ms, strict=True):
        traffic = state[2]
        results.append((traffic.congestion.current, [str(i) for i in traffic.issues], last))
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    config = get_settings()
    windows = json.loads(LABELS.read_text(encoding="utf-8"))["windows"]
    clips = [
        [w for w in windows if w["file"] == f] for f in dict.fromkeys(w["file"] for w in windows)
    ]
    # Not "fork", the default on Linux: a copy of a process with OpenCV's threads can wait forever.
    with ProcessPoolExecutor(len(clips), mp_context=get_context("spawn")) as pool:
        outcomes = list(pool.map(run_clip, [args.device] * len(clips), clips))
    rows, pairs = [], []
    for chosen, outcome in zip(clips, outcomes, strict=True):
        for window, (found, issues, last) in zip(chosen, outcome, strict=True):
            label = Level(window["level"])
            pairs.append((label, found.level))
            rows.append(
                {
                    "file": window["file"],
                    "from_ms": window["from_ms"],
                    "to_ms": round(last),
                    "label": label,
                    "estimate": found.level,
                    "reason": found.reason,
                    "score": None if found.score is None else round(found.score, 1),
                    "support": None if found.support is None else round(found.support, 2),
                    "factors": {
                        f.name: None if f.value is None else round(f.value, 3)
                        for f in found.factors
                    },
                    "issues": issues,
                }
            )
            print(json.dumps(rows[-1]), flush=True)
    labels = [(w["site"], Level(w["level"])) for w in windows]
    missing = readiness(labels, labellers=1)
    report = {
        "input": "REAL road clips, ml/evaluation/clips.json. Labelled by one AI assistant from "
        "stills, not checked by a person",
        "claim": "None. There are far too few windows to measure accuracy",
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "model": f"yolo26n, weights sha256 {config.weights_sha256}",
        "device": args.device,
        "machine": platform.processor(),
        "result": score(pairs),
        "windows": rows,
        "supervised_models": {
            "trained": False,
            "reason": "Not enough labels" if missing else "Enough labels, comparison not written",
            "missing": missing,
        },
    }
    print(json.dumps(report["result"]))
    print("Supervised models not trained. Missing:", *missing, sep="\n  ")
    if args.output:
        args.output.write_text(json.dumps(report, indent=1), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
