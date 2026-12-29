"""Decide from recorded evidence whether a trained model may be used, and record the decision.

    python ml/evaluation/promote.py roadlens7n --evaluation docs/evidence/phase-08-test.json
    python ml/evaluation/promote.py ... --sri-lanka docs/evidence/my-detection.json

Adds the model to backend/app/vision/models.json with approved true or false. The rules are in
promotion.json and were written before any result existed; its one amendment, about where a rule is
measured, was made before any Sri Lankan result. A model that fails can still be tried
with ROADLENS_ALLOW_UNAPPROVED_MODEL=true, and ROADLENS_MODEL chooses the version, so going back to
the baseline means changing one setting.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]

from app.vision.models import RECORDS_FILE, ModelRecord, read_records  # noqa: E402
from ml.datasets.taxonomy import CLASSES, SHARED  # noqa: E402

RULES = Path(__file__).with_name("promotion.json")
EXPERIMENTS = ROOT / "ml" / "experiments"
MANIFESTS = ROOT / "ml" / "datasets" / "manifests"


def decide(
    name: str, baseline: str, report: dict[str, Any], rules: dict[str, Any]
) -> dict[str, dict[str, Any]]:
    """Each rule with what was measured. A missing measurement counts as not passed."""
    new, old = report["models"][name], report["models"][baseline]
    gain = report[f"gain_over_{baseline}"][name]
    drops = {
        c: old["shared_classes"]["per_class"][c]["ap50"]
        - new["shared_classes"]["per_class"][c]["ap50"]
        for c in SHARED
    }
    worst = max(drops, key=lambda c: drops[c])
    cpu = new["speed"]["cpu"]["p95_ms"]
    local, asked = report.get("sri_lanka", {}).get(name), rules["shown_in_sri_lanka"]
    # Judged on the Sri Lankan test set only: see "amendments" in promotion.json.
    usable = rules["every_class_usable"]
    nothing = {"vehicles": 0, "ap50": None}
    seven = {c: ((local or {}).get("per_class") or {}).get(c, nothing) for c in CLASSES}
    weak = [
        c
        for c in CLASSES
        if seven[c]["vehicles"] < usable["min_vehicles"]
        or (seven[c]["ap50"] or 0.0) < usable["min_ap50"]
    ]
    return {
        "better_on_shared_classes": {
            "passed": gain["interval_95"][0]
            > rules["better_on_shared_classes"]["min_gain_lower_bound"],
            "measured": f"gain {gain['map50_gain']:+.3f}, 95% interval "
            f"{gain['interval_95'][0]:+.3f} to {gain['interval_95'][1]:+.3f}",
        },
        "no_shared_class_much_worse": {
            "passed": drops[worst] <= rules["no_shared_class_much_worse"]["max_drop_ap50"],
            "measured": f"least improved: {worst}, {-drops[worst]:+.3f} AP50",
        },
        "every_class_usable": {
            "passed": not weak,
            "measured": "no Sri Lankan pictures"
            if not local
            else "too few examples or too low: "
            + ", ".join(
                f"{c} (AP50 {seven[c]['ap50'] or 0.0:.3f}, {seven[c]['vehicles']} vehicles)"
                for c in weak
            )
            if weak
            else "all seven",
        },
        "fast_enough": {
            "passed": cpu <= rules["fast_enough"]["max_cpu_p95_ms"],
            "measured": f"{cpu} ms on the CPU, 95th percentile",
        },
        "shown_in_sri_lanka": {
            "passed": bool(
                local
                and local["vehicles"] >= asked["min_vehicles"]
                and local["places"] >= asked["min_places"]
                and local["map50"] >= asked["min_ap50"]
            ),
            "measured": f"{local['vehicles']} vehicles, {local['places']} places, "
            f"mAP50 {local['map50']:.3f}"
            if local
            else "no Sri Lankan pictures",
        },
    }


def local_result(name: str, sha256: str, local: dict[str, Any], manifests: Path) -> dict[str, Any]:
    """The Sri Lankan part of the evidence, after checking that it is about this model and a
    frozen test set. A score that the model could not get counts as 0."""
    path = manifests / f"{local['dataset']}.json"
    if not path.is_file():
        raise SystemExit("The Sri Lankan test set has no manifest")
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if local["split"] != "test" or manifest["digest"] != local["dataset_digest"]:
        raise SystemExit("Promotion needs the frozen Sri Lankan test set")
    if any(not p.startswith("lk-") for p in manifest["places"]["test"]):
        raise SystemExit("Some places of this test set are not in Sri Lanka")
    if local["checkpoints"].get(name) != sha256:
        raise SystemExit("The Sri Lankan evaluation was made with another checkpoint")
    found: dict[str, Any] = local["local"][name]
    return {**found, "map50": found["map50"] or 0.0}


def record_of(
    name: str, experiment: dict[str, Any], report: dict[str, Any], source: str, approved: bool
) -> dict[str, Any]:
    checkpoint, measured = experiment["checkpoint"], report["models"][name]
    if checkpoint["sha256"] != measured["sha256"]:
        raise SystemExit("The evaluation was made with another checkpoint")
    if report["split"] != "test" or report["dataset_digest"] != experiment["dataset"]["digest"]:
        raise SystemExit("Promotion needs the test set of the dataset the model was trained on")
    scores = measured["all_seven_classes"]
    return {
        "name": name,
        "version": f"{name}-1.0",
        "file": checkpoint["file"],
        "url": None,
        "sha256": checkpoint["sha256"],
        "training_dataset": "UVH-26 (CC BY 4.0, Indian Institute of Science), "
        f"part {experiment['dataset']['version']}; first COCO",
        "license": "AGPL-3.0",
        "approved": approved,
        "classes": {c: c for c in CLASSES},
        "evaluation": {
            "dataset": "daytime traffic cameras in Bengaluru, India",
            "date": report["date"],
            **{k: scores[k] for k in ("pictures", "places", "vehicles")},
            "classes": list(CLASSES),
            **{k: round(scores[k], 4) for k in ("map50", "map50_95", "precision", "recall")},
            "confidence": report["confidence"],
            "limits": "Not measured in Sri Lanka or in rain. Labels were made by students "
            "correcting a model, and cameras were told apart by software.",
            "report": source,
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("--evaluation", type=Path, required=True)
    parser.add_argument("--sri-lanka", type=Path, help="detection report of a frozen test set")
    parser.add_argument("--baseline", default="yolo26n-v8.4.0")
    args = parser.parse_args()
    report = json.loads(args.evaluation.read_text(encoding="utf-8"))
    path = EXPERIMENTS / f"{args.name}.json"
    experiment = json.loads(path.read_text(encoding="utf-8"))
    if args.sri_lanka:
        local = json.loads(args.sri_lanka.read_text(encoding="utf-8"))
        sha256 = experiment["checkpoint"]["sha256"]
        report["sri_lanka"] = {args.name: local_result(args.name, sha256, local, MANIFESTS)}
    rules = json.loads(RULES.read_text(encoding="utf-8"))["rules"]
    decision = decide(args.name, args.baseline, report, rules)
    approved = all(d["passed"] for d in decision.values())
    entry = record_of(args.name, experiment, report, args.evaluation.as_posix(), approved)

    catalogue = json.loads(RECORDS_FILE.read_text(encoding="utf-8"))
    kept = [m for m in catalogue["models"] if m["version"] != entry["version"]]
    catalogue["models"] = [*kept, ModelRecord.model_validate(entry).model_dump(mode="json")]
    partial = RECORDS_FILE.with_suffix(".part")
    partial.write_text(json.dumps(catalogue, indent=2) + "\n", encoding="utf-8", newline="\n")
    read_records(partial)  # never leave a file that the server cannot read
    partial.replace(RECORDS_FILE)
    experiment["promotion"] = {"approved": approved, "rules": decision}
    path.write_text(json.dumps(experiment, indent=2) + "\n", encoding="utf-8", newline="\n")
    for rule, outcome in decision.items():
        print(f"{'pass' if outcome['passed'] else 'FAIL'}  {rule}: {outcome['measured']}")
    print("Approved" if approved else "Not approved: stays available only with the override")


if __name__ == "__main__":
    main()
