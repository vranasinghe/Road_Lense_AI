"""How often would the comparison rule approve a model that is not better at all?

    python ml/evaluation/simulate_gate.py --output docs/evidence/my-gate.json

The rule 'better_on_shared_classes' asks that the 95% interval of the gain lies above 0. The
interval comes from drawing places again, as in detection_metrics.gain(). With few places it is too
narrow. Here the true gain is 0 and each place differs from it by chance. INVENTED, normally
distributed differences: the size of the effect is real, the exact figures depend on that choice.
"""

import argparse
import json
from pathlib import Path

import numpy as np

PLACES = (3, 4, 5, 6, 8, 10, 15, 20, 30)
TRIALS, ROUNDS = 4000, 1000


def false_pass(places: int, trials: int = TRIALS, rounds: int = ROUNDS, seed: int = 0) -> float:
    """Share of trials in which the interval lies above 0 although nothing was gained."""
    random = np.random.default_rng(seed)
    passed = 0
    for _ in range(trials // 50):  # new draws for each group, so that one odd set changes little
        gains = random.normal(0, 1, (50, places))
        drawn = random.integers(places, size=(rounds, places))
        passed += int((np.percentile(gains[:, drawn].mean(axis=2), 2.5, axis=1) > 0).sum())
    return passed / (trials // 50 * 50)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = {
        "note": "SIMULATED. No model and no recording was used",
        "true_gain": 0,
        "trials": TRIALS,
        "rounds": ROUNDS,
        "intended": 0.025,
        "wrongly_better": {str(n): round(false_pass(n), 3) for n in PLACES},
    }
    print(json.dumps(report, indent=1))
    args.output.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
