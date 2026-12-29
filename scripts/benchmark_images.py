"""Time each stage of single-image detection on real photos, and save the evidence as JSON.

Speed only. The number of vehicles found is recorded to show that real detections were made; it
is not accuracy, because the photos have no complete labels.
"""

import argparse
import json
import platform
import time
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

import cv2
import numpy as np
from benchmark import summary

from app.core.config import get_settings
from app.vision.detector import VehicleDetector
from app.vision.preprocessing import decode_image

ROOT = Path(__file__).resolve().parents[1]
STAGES = ("decode", "preprocess", "inference", "postprocess", "total")


def photos() -> dict[str, bytes]:
    names = json.loads((ROOT / "backend/tests/samples.json").read_text("utf-8"))["samples"]
    result = {}
    for name in (sample["name"] for sample in names):
        frame = cv2.imread(str(ROOT / "data/samples" / f"{name}.jpg"))
        if frame is None:
            raise SystemExit("Run scripts/fetch_samples.py first")
        scale = 1280 / max(frame.shape[:2])
        small = cv2.resize(frame, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        result[name] = cv2.imencode(".jpg", small)[1].tobytes()
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    parser.add_argument("--rounds", type=int, default=10)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    settings = get_settings()
    files = photos()

    started = time.perf_counter()
    detector = VehicleDetector(settings.weights_path, settings.weights_sha256, args.device, 640)
    load_ms = round((time.perf_counter() - started) * 1e3)
    sizes = (320, 480, 640, 960, 1280)
    times: dict[int, dict[str, list[float]]] = {s: {k: [] for k in STAGES} for s in sizes}
    found: dict[int, dict[str, int]] = {s: {} for s in sizes}
    first_ms: dict[int, float] = {}
    for size in sizes:  # each size and shape is slow once
        for data in files.values():
            frame = decode_image(data)
            began = time.perf_counter()
            detector.infer(frame, size)
            first_ms.setdefault(size, round((time.perf_counter() - began) * 1e3, 1))
    for _ in range(args.rounds):  # interleaved, so background load affects all sizes alike
        for size in sizes:
            for name, data in files.items():
                t0 = time.perf_counter()
                frame = decode_image(data)
                t1 = time.perf_counter()
                result = detector.infer(frame, size, confidence=settings.image_confidence)
                t2 = time.perf_counter()
                row = times[size]
                row["decode"].append((t1 - t0) * 1e3)
                row["preprocess"].append(result.times.preprocess)
                row["inference"].append(result.times.inference)
                row["postprocess"].append(result.times.postprocess)
                row["total"].append((t2 - t0) * 1e3)
                found[size][name] = len(result.detections)
    results = [
        {
            "image_size": size,
            "images": len(times[size]["total"]),
            "first_call_ms": first_ms[size],
            **{stage: summary(times[size][stage]) for stage in STAGES},
            "mean_total_ms": round(float(np.mean(times[size]["total"])), 2),
            "vehicles_found_at_0.25": found[size],
        }
        for size in sizes
    ]
    report = {
        "measured_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "input": f"{len(files)} real photos as JPEG, 1280 px longest side; speed only",
        "device": detector.device,
        "model": detector.details.version,
        "load_and_warmup_ms": load_ms,
        "environment": {
            "os": platform.platform(),
            "cpu": platform.processor(),
            "python": platform.python_version(),
            **{p: version(p) for p in ("torch", "ultralytics", "opencv-python-headless", "pillow")},
        },
        "results": results,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    for row in results:
        print(json.dumps(row))


if __name__ == "__main__":
    main()
