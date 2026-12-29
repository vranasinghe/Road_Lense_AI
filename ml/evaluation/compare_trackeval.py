"""Compare our tracking scores with TrackEval, the program of the metric's authors.

    uv run --no-project --python 3.12 --with trackeval --with lap --with opencv-python-headless \\
        python ml/evaluation/compare_trackeval.py --output docs/evidence/phase-11-trackeval.json

TrackEval is needed only for this check, so it is not a dependency. The sequences are random
numbers (SYNTHETIC): this checks the arithmetic, not RoadLens' tracker.
"""

import argparse
import json
import sys
from importlib.metadata import version
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT)]
for name, kind in (("float", float), ("int", int), ("bool", bool)):
    if name not in np.__dict__:
        setattr(np, name, kind)  # TrackEval still uses these removed names

from trackeval.metrics.clear import CLEAR  # noqa: E402
from trackeval.metrics.hota import HOTA  # noqa: E402
from trackeval.metrics.identity import Identity  # noqa: E402

from ml.evaluation import tracking_metrics as ours  # noqa: E402


def sequence(random: np.random.Generator) -> list[ours.Frame]:
    """Vehicles that come, go and change their number halfway."""
    vehicles, tracks = int(random.integers(1, 12)), int(random.integers(1, 15))
    length = int(random.integers(2, 60))
    frames = []
    for n in range(length):
        truth = np.flatnonzero(random.random(vehicles) < 0.8)
        found = np.flatnonzero(random.random(tracks) < 0.7)
        overlap = random.random((len(truth), len(found))) ** 3
        for i, vehicle in enumerate(truth):
            for j, track in enumerate(found):
                if (vehicle + (n > length // 2)) % tracks == track:
                    overlap[i, j] = 0.3 + 0.7 * random.random()
        frames.append(ours.Frame(truth, found, overlap))
    return frames


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sequences", type=int, default=200)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    random = np.random.default_rng(1)
    worst: dict[str, float] = {}
    compared = 0
    for _ in range(args.sequences):
        frames, truths, founds = ours._numbered(sequence(random))
        if not truths or not founds:
            continue
        compared += 1
        data = {
            "num_timesteps": len(frames),
            "num_gt_ids": truths,
            "num_tracker_ids": founds,
            "gt_ids": [f.truth for f in frames],
            "tracker_ids": [f.found for f in frames],
            "similarity_scores": [f.overlap for f in frames],
            "num_gt_dets": sum(len(f.truth) for f in frames),
            "num_tracker_dets": sum(len(f.found) for f in frames),
        }
        hota = HOTA().eval_sequence(data)
        clear = CLEAR({"PRINT_CONFIG": False}).eval_sequence(data)
        identity = Identity({"PRINT_CONFIG": False}).eval_sequence(data)
        theirs: dict[str, Any] = {
            "hota": hota["HOTA"].mean(),
            "detection_accuracy": hota["DetA"].mean(),
            "association_accuracy": hota["AssA"].mean(),
            "idf1": identity["IDF1"],
            "id_precision": identity["IDP"],
            "id_recall": identity["IDR"],
            "identity_switches": clear["IDSW"],
            "broken_tracks": clear["Frag"],
            "mota": clear["MOTA"],
            "precision": clear["CLR_Pr"],
            "recall": clear["CLR_Re"],
        }
        result = ours.evaluate({"clip": frames})["clip"]
        for key, value in theirs.items():
            worst[key] = max(worst.get(key, 0.0), abs(float(value) - result[key]))
    report = {
        "note": "SYNTHETIC random sequences. Checks the arithmetic, not a tracker",
        "trackeval": version("trackeval"),
        "sequences": compared,
        "largest_difference": worst,
        "passed": all(v < 1e-9 for v in worst.values()),
    }
    print(json.dumps(report, indent=1))
    args.output.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n")
    sys.exit(not report["passed"])


if __name__ == "__main__":
    main()
