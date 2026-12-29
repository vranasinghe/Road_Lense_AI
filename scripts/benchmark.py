"""Measure detector + tracker latency on this machine and save the evidence as JSON.

Input is SYNTHETIC motion: a crop window panned across one real photo (bus.jpg, shipped with
ultralytics). This measures speed and pipeline compatibility. It says nothing about accuracy.
"""

import argparse
import json
import os
import platform
import time
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

import cv2
import numpy as np
import torch

from app.core.config import get_settings
from app.tracking.tracker import SessionTracker
from app.vision.detector import VehicleDetector


def panned_jpegs(count: int) -> list[bytes]:
    from ultralytics.utils import ASSETS

    photo = cv2.imread(str(ASSETS / "bus.jpg"))
    assert photo is not None  # noqa: S101
    frames = []
    for i in range(count):
        offset = round(120 * (1 - abs(2 * i / (count - 1) - 1)))  # out and back
        crop = photo[200 + offset : 200 + offset + 388, 60:750]  # 16:9
        ok, data = cv2.imencode(".jpg", cv2.resize(crop, (1280, 720)))
        assert ok  # noqa: S101
        frames.append(data.tobytes())
    return frames


def crossing_jpegs(moving: int = 120, empty: int = 60) -> list[bytes]:
    """The bus drives left to right across an empty road, then right to left. SYNTHETIC.

    A pause without the bus follows each pass, so the tracker forgets it and gives it a new ID.
    """
    from ultralytics.utils import ASSETS

    photo = cv2.imread(str(ASSETS / "bus.jpg"))
    assert photo is not None  # noqa: S101
    bus = cv2.resize(photo[225:760, 0:810], (485, 320))
    road = np.full((720, 1280, 3), (112, 112, 112), np.uint8)
    road[:300] = (205, 190, 170)
    y, width = 230, bus.shape[1]
    frames = []
    for leftward in (False, True):
        for i in range(moving):
            x = round(-width + (1280 + width) * i / (moving - 1))
            x = 1280 - width - x if leftward else x
            left, right = max(x, 0), min(x + width, 1280)
            frame = road.copy()
            if right > left:
                frame[y : y + bus.shape[0], left:right] = bus[:, left - x : right - x]
            frames.append(frame)
        frames += [road] * empty
    return [cv2.imencode(".jpg", frame)[1].tobytes() for frame in frames]


def summary(values: list[float]) -> dict[str, float]:
    return {
        "p50_ms": round(float(np.percentile(values, 50)), 2),
        "p95_ms": round(float(np.percentile(values, 95)), 2),
        "max_ms": round(max(values), 2),
    }


def measure(detector: VehicleDetector, jpegs: list[bytes]) -> dict[str, object]:
    for data in jpegs[:5]:  # warm up at the real input shape
        detector.detect(cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR))
    tracker = SessionTracker()
    times: dict[str, list[float]] = {"decode": [], "detect": [], "track": [], "total": []}
    ids: set[int] = set()
    seen = 0
    for data in jpegs:
        t0 = time.perf_counter()
        frame = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        t1 = time.perf_counter()
        detections = detector.detect(frame)
        t2 = time.perf_counter()
        vehicles = tracker.update(detections, frame.shape[:2])
        t3 = time.perf_counter()
        for name, start, end in (
            ("decode", t0, t1),
            ("detect", t1, t2),
            ("track", t2, t3),
            ("total", t0, t3),
        ):
            times[name].append((end - start) * 1e3)
        ids |= {v.track_id for v in vehicles}
        seen += bool(vehicles)
    return {"times": times, "unique_track_ids": len(ids), "frames_with_vehicle": seen}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--frames", type=int, default=60, help="frames per round")
    parser.add_argument("--rounds", type=int, default=5)
    parser.add_argument("--device", choices=["cpu", "cuda", "auto"], default="cpu")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    settings = get_settings()
    jpegs = panned_jpegs(args.frames)
    detectors = {
        size: VehicleDetector(settings.weights_path, settings.weights_sha256, args.device, size)
        for size in (320, 480, 640)
    }
    # Interleave sizes so background load and thermal drift affect all of them alike.
    rounds: dict[int, list[dict]] = {size: [] for size in detectors}
    for _ in range(args.rounds):
        for size, detector in detectors.items():
            rounds[size].append(measure(detector, jpegs))

    results = []
    for size, runs in rounds.items():
        merged = {k: [t for r in runs for t in r["times"][k]] for k in runs[0]["times"]}
        results.append(
            {
                "image_size": size,
                "device": detectors[size].device,
                "frames": len(merged["total"]),
                **{name: summary(values) for name, values in merged.items()},
                "total_p50_ms_by_round": [
                    round(float(np.median(r["times"]["total"])), 1) for r in runs
                ],
                "mean_fps": round(1e3 * len(merged["total"]) / sum(merged["total"]), 1),
                "frames_with_vehicle_by_round": [r["frames_with_vehicle"] for r in runs],
                "unique_track_ids_by_round": [r["unique_track_ids"] for r in runs],
            }
        )
    report = {
        "measured_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "input": "SYNTHETIC pan over one real photo; speed only, not accuracy",
        "environment": {
            "os": platform.platform(),
            "cpu": platform.processor(),
            "logical_cpus": os.cpu_count(),
            # Read after loading: ultralytics overrides the thread count when it picks a device.
            "torch_threads": torch.get_num_threads(),
            "python": platform.python_version(),
            **{p: version(p) for p in ("torch", "ultralytics", "opencv-python-headless", "numpy")},
        },
        "results": results,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    for row in results:
        print(json.dumps(row))


if __name__ == "__main__":
    main()
