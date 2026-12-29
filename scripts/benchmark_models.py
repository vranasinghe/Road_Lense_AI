"""Compare the speed and memory of the recorded models under the same conditions.

    python scripts/benchmark_models.py --device cpu --output docs/evidence/my-models-cpu.json

Speed only, never accuracy. Every model gets a new process each time, so that its start and its
memory are its own, and the models take turns, so that other work on the computer affects all alike.
The pictures are Indian VALIDATION pictures, chosen by how many vehicles are labelled in them.
"""

import argparse
import json
import platform
import subprocess
import sys
import time
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import psutil
from benchmark import summary

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]

from app.analytics.counting.geometry import Line, Point  # noqa: E402
from app.vision.detector import VehicleDetector  # noqa: E402
from ml.evaluation.evaluate_clips import CLIPS, SeenFrame, count_crossings  # noqa: E402
from ml.evaluation.evaluate_clips import read as read_video  # noqa: E402
from ml.evaluation.evaluate_detector import find_model, read_scenes  # noqa: E402

SIZE = 640
MODELS = ("yolo26n-v8.4.0", "roadlens7n", "roadlens7s")
DENSITIES = {"sparse: 1 to 9": (1, 9), "medium: 10 to 19": (10, 19), "dense: 20 or more": (20, 999)}
EACH = 25  # pictures of each density
FRAMES = 150  # of a clip, for the whole path from decoding to counting
STAGES = ("preprocess", "inference", "postprocess", "total")
LIMIT_MS = 90  # fast_enough in ml/evaluation/promotion.json


def choose() -> dict[str, list[str]]:
    scenes = read_scenes("uvh26-7c-v1", "val")
    result = {}
    for density, (low, high) in DENSITIES.items():
        chosen = [str(p) for p, s in scenes if low <= len(s.truth) <= high]
        result[density] = chosen[:: len(chosen) // EACH][:EACH]
    return result


def once(name: str, device: Any, pictures: dict[str, list[str]]) -> dict[str, Any]:
    process = psutil.Process()
    before = process.memory_info().rss
    path, sha256, classes = find_model(name)
    begun = time.perf_counter()
    detector = VehicleDetector(path, sha256, device, SIZE, classes)
    start_ms = (time.perf_counter() - begun) * 1e3
    times: dict[str, dict[str, list[float]]] = {}
    for density, chosen in pictures.items():
        images = [cv2.imread(p) for p in chosen]
        for image in images[:5]:
            detector.infer(image, SIZE)  # the first ones are slow
        rows: dict[str, list[float]] = {s: [] for s in STAGES}
        for image in images:
            begun = time.perf_counter()
            stages = detector.infer(image, SIZE).times
            rows["total"].append((time.perf_counter() - begun) * 1e3)
            for stage in STAGES[:-1]:
                rows[stage].append(getattr(stages, stage))
        times[density] = rows

    frames, size = [], (0, 0)
    begun = time.perf_counter()
    for captured_ms, image in read_video(CLIPS / "berlin-1.webm"):
        size = image.shape[1], image.shape[0]
        frames.append(SeenFrame(captured_ms, detector.detect(image, SIZE)))
        if len(frames) == FRAMES:
            break
    count_crossings(frames, size, [Line(Point(0.1, 0.5), Point(0.9, 0.5))])
    path_ms = (time.perf_counter() - begun) * 1e3 / FRAMES
    gpu = None
    if device == "cuda":
        import torch

        gpu = round(torch.cuda.max_memory_reserved() / 2**20)
    return {
        "start_ms": start_ms,
        "times": times,
        "path_ms": path_ms,
        "memory_mb": round((process.memory_info().rss - before) / 2**20),
        "gpu_memory_mb": gpu,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--one", help=argparse.SUPPRESS)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.one:
        print("RESULT" + json.dumps(once(args.one, args.device, json.load(sys.stdin))))
        return
    if args.output is None:
        raise SystemExit("Give --output")
    runs: dict[str, list[dict[str, Any]]] = {name: [] for name in MODELS}
    pictures = json.dumps(choose())
    load = [psutil.cpu_percent(1)]
    for _ in range(args.rounds):
        for name in MODELS:
            command = [sys.executable, __file__, "--device", args.device, "--one", name]
            done = subprocess.run(  # noqa: S603
                command, input=pictures, capture_output=True, text=True, check=True
            )
            line = next(x for x in done.stdout.splitlines() if x.startswith("RESULT"))
            runs[name].append(json.loads(line.removeprefix("RESULT")))
        load.append(psutil.cpu_percent(1))
    battery = psutil.sensors_battery()
    report: dict[str, Any] = {
        "note": "Speed on a development laptop. Not accuracy, and not a cloud server",
        "date": datetime.now(UTC).date().isoformat(),
        "device": args.device,
        "processor": platform.processor(),
        "torch": version("torch"),
        "ultralytics": version("ultralytics"),
        "on_mains_power": battery.power_plugged if battery else None,
        "other_load_percent_between_rounds": load,
        "input_size": SIZE,
        "rounds": args.rounds,
        "pictures_a_round": EACH * len(DENSITIES),
        "limit_p95_ms": LIMIT_MS if args.device == "cpu" else None,
        "models": {},
    }
    for name, found in runs.items():
        every = {s: [t for r in found for d in DENSITIES for t in r["times"][d][s]] for s in STAGES}
        round_p95 = [
            round(
                float(np.percentile([t for d in DENSITIES for t in r["times"][d]["total"]], 95)), 1
            )
            for r in found
        ]
        path, sha256, _ = find_model(name)
        report["models"][name] = {
            "sha256": sha256,
            "file_mb": round(path.stat().st_size / 1e6, 1),
            "start_ms": [round(r["start_ms"]) for r in found],
            **{s: summary(every[s]) for s in STAGES},
            "p95_ms_of_each_round": round_p95,
            "within_limit": max(round_p95) <= LIMIT_MS if args.device == "cpu" else None,
            "by_density": {
                d: summary([t for r in found for t in r["times"][d]["total"]]) for d in DENSITIES
            },
            "decode_detect_track_count_fps": [round(1000 / r["path_ms"], 1) for r in found],
            "memory_added_mb": [r["memory_mb"] for r in found],
            "gpu_memory_reserved_mb": [r["gpu_memory_mb"] for r in found],
        }
    args.output.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(report["models"], indent=1))


if __name__ == "__main__":
    main()
