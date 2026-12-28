"""Compare CPU thread counts for detect() at 640 px, in randomised blocks. SYNTHETIC input."""

import argparse
import json
import random
import time
from datetime import UTC, datetime
from pathlib import Path

import cv2
import numpy as np
import torch
from benchmark import panned_jpegs

from roadlens.config import get_settings
from roadlens.vision.detector import VehicleDetector


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    settings = get_settings()
    detector = VehicleDetector(settings.weights_path, settings.weights_sha256, "cpu", 640)
    frames = [cv2.imdecode(np.frombuffer(j, np.uint8), cv2.IMREAD_COLOR) for j in panned_jpegs(40)]
    blocks: dict[int, list[list[float]]] = {n: [] for n in (1, 2, 4, 8, 16, 24)}
    rng = random.Random(0)  # noqa: S311
    for _ in range(5):
        for threads in rng.sample(list(blocks), len(blocks)):
            torch.set_num_threads(threads)  # after loading, because ultralytics resets it
            for frame in frames[:5]:
                detector.detect(frame)
            times = []
            for frame in frames:
                start = time.perf_counter()
                detector.detect(frame)
                times.append((time.perf_counter() - start) * 1e3)
            blocks[threads].append(times)
    results = [
        {
            "torch_threads": threads,
            "p50_ms": round(float(np.median(np.concatenate(runs))), 1),
            "p95_ms": round(float(np.percentile(np.concatenate(runs), 95)), 1),
            "block_medians_ms": [round(float(np.median(r)), 1) for r in runs],
        }
        for threads, runs in blocks.items()
    ]
    report = {
        "measured_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "input": "SYNTHETIC pan over one real photo; detect() only, 5 randomised blocks x 40",
        "results": results,
    }
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    for row in results:
        print(row)


if __name__ == "__main__":
    main()
