"""Compare automated counts with hand-labelled crossings in real road clips.

Run from backend/, after `scripts/fetch_samples.py --clips`:
    uv run python ../ml/evaluation/evaluate_clips.py --output ../docs/evidence/my-clips.json

Frames go through the same detector, tracker and counter as live video, scaled to 1280 px like the
browser does. A lower frame rate is made by leaving frames out. The five clips are far too few to
state an accuracy for RoadLens; see docs/COUNTING.md.
"""

import argparse
import json
import platform
import sys
import time
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT)]

from app.analytics.counting.counter import Direction, LineCounter, observe  # noqa: E402
from app.analytics.counting.geometry import Line, Point, Region  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.tracking.tracker import SessionTracker  # noqa: E402
from app.vision.detector import VehicleDetector  # noqa: E402
from app.vision.types import Detection, VehicleClass  # noqa: E402
from ml.evaluation.matching import Event, match, score  # noqa: E402

CLIPS = ROOT / "data" / "clips"
LABELS = ROOT / "ml" / "evaluation" / "labels.json"
WIDTH = 1280
# The carriageway nearer to the camera in lysaker.ogv: only traffic going away should count.
NEAR_SIDE = Region(tuple(Point(*p) for p in [(0.1, 1), (0.56, 0.63), (1, 0.34), (1, 1)]))


@dataclass(frozen=True)
class SeenFrame:
    captured_ms: float
    detections: list[Detection]


@dataclass(frozen=True)
class Clip:
    file: str
    size: tuple[int, int]  # width, height
    fps: float
    frames: list[SeenFrame]


def read(path: Path) -> Iterator[tuple[float, np.ndarray[Any, Any]]]:
    video = cv2.VideoCapture(str(path))
    if not video.isOpened():
        raise SystemExit(f"Cannot open {path.name}. Run scripts/fetch_samples.py --clips first")
    while True:
        ok, frame = video.read()
        if not ok:
            return
        scale = WIDTH / frame.shape[1]
        if scale < 1:
            frame = cv2.resize(frame, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        yield float(video.get(cv2.CAP_PROP_POS_MSEC)), frame


def detect(detector: VehicleDetector, file: str, image_size: int) -> Clip:
    frames, size = [], (0, 0)
    for captured_ms, frame in read(CLIPS / file):
        size = frame.shape[1], frame.shape[0]
        frames.append(SeenFrame(captured_ms, detector.detect(frame, image_size)))
    fps = (len(frames) - 1) * 1000 / (frames[-1].captured_ms - frames[0].captured_ms)
    return Clip(file, size, fps, frames)


def thin(frames: list[SeenFrame], fps: float | None) -> list[SeenFrame]:
    if fps is None:
        return frames
    kept, due = [], 0.0
    for frame in frames:
        if frame.captured_ms >= due - 1:
            kept.append(frame)
            due = max(due + 1000 / fps, frame.captured_ms + 500 / fps)
    return kept


def count_crossings(
    frames: list[SeenFrame],
    size: tuple[int, int],
    lines: Sequence[Line],
    regions: tuple[Region, ...] = (),
) -> tuple[list[Event], int]:
    """Counted crossings, and how many temporary IDs were given out."""
    tracker = SessionTracker()
    counter = LineCounter(list(lines), get_settings().counting_dead_band, regions)
    width, height = size
    ids: set[int] = set()
    found = []
    for frame in frames:
        vehicles = tracker.update(frame.detections, (height, width), frame.captured_ms)
        ids.update(v.track_id for v in vehicles)
        found += counter.update(frame.captured_ms, observe(vehicles, width, height), width / height)
    return [Event(c.captured_ms, c.line, c.direction, c.vehicle_class) for c in found], len(ids)


def count(clip: Clip, line: Line, fps: float | None, regions: tuple[Region, ...] = ()) -> Any:
    return count_crossings(thin(clip.frames, fps), clip.size, [line], regions)


def compare(events: list[Event], label: dict[str, Any], only: Direction | None = None) -> Any:
    start, end = label["from_ms"], label["to_ms"]
    # Vans have no class of their own. A stand-in type lets them match, and types ignore them.
    truth = [
        (Event(t, 0, Direction(d), VehicleClass.CAR if k == "van" else VehicleClass(k)), k)
        for t, d, k in label["crossings"]
        if only is None or d == only
    ]
    kinds = {id(event): kind for event, kind in truth}
    inside = [e for e in events if start <= e.time_ms <= end]
    labelled = [event for event, _ in truth]
    pairs = match(inside, labelled)
    matched = {id(t) for _, t in pairs}
    used = {id(c) for c, _ in pairs}
    return {
        "score": score(inside, labelled),
        "types": Counter((kinds[id(t)], c.vehicle_class.value) for c, t in pairs),
        "missed": [
            [t.time_ms, t.direction, kinds[id(t)]] for t in labelled if id(t) not in matched
        ],
        "false": [
            [round(c.time_ms), c.direction, c.vehicle_class] for c in inside if id(c) not in used
        ],
    }


def summary(results: list[Any]) -> dict[str, Any]:
    labelled = sum(r["score"].labelled for r in results)
    counted = sum(r["score"].counted for r in results)
    matched = sum(r["score"].matched for r in results)
    types: Counter[tuple[str, str]] = sum((r["types"] for r in results), Counter())
    known = {pair: n for pair, n in types.items() if pair[0] != "van"}
    return {
        "labelled": labelled,
        "counted": counted,
        "matched": matched,
        "missed": labelled - matched,
        "false": counted - matched,
        "precision": round(matched / counted, 3) if counted else None,
        "recall": round(matched / labelled, 3) if labelled else None,
        "same_type": sum(n for (truth, seen), n in known.items() if truth == seen),
        "typed": sum(known.values()),
        "types": {f"{truth} as {seen}": n for (truth, seen), n in sorted(types.items())},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    parser.add_argument("--sizes", type=int, nargs="+", default=[640])
    parser.add_argument("--fps", type=float, nargs="+", default=[15, 10, 5])
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    settings = get_settings()
    detector = VehicleDetector(settings.weights_path, settings.weights_sha256, args.device, 640)
    labels = json.loads(LABELS.read_text(encoding="utf-8"))["clips"]
    report: dict[str, Any] = {
        "input": "REAL road clips, ml/evaluation/clips.json; labels not yet checked by a person",
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "model": detector.details.version,
        "device": args.device,
        "machine": platform.processor(),
        "runs": [],
    }
    for size in args.sizes:
        clips = [detect(detector, label["file"], size) for label in labels]
        for fps in [None, *args.fps]:
            results = []
            for clip, label in zip(clips, labels, strict=True):
                line = Line(Point(*label["line"][0]), Point(*label["line"][1]))
                events, ids = count(clip, line, fps)
                results.append({"file": clip.file, "ids": ids, **compare(events, label)})
            run = {
                "image_size": size,
                "fps": fps or "as filmed (25 to 30)",
                "all": summary(results),
                "clips": [
                    {
                        "file": r["file"],
                        "temporary_ids": r["ids"],
                        **summary([r]),
                        "missed_at": r["missed"],
                        "false_at": r["false"],
                    }
                    for r in results
                ],
            }
            report["runs"].append(run)
            print(size, fps or "filmed", json.dumps(run["all"]), flush=True)
        near = labels[0]
        events, _ = count(
            clips[0], Line(Point(*near["line"][0]), Point(*near["line"][1])), None, (NEAR_SIDE,)
        )
        region = summary([compare(events, near, Direction.REVERSE)])
        report["runs"].append(
            {"image_size": size, "region": "near side of lysaker.ogv", "all": region}
        )
        print(size, "region", json.dumps(region), flush=True)
    if args.output:
        args.output.write_text(json.dumps(report, indent=1), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
