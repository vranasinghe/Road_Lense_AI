"""Decide from recorded evidence whether a trained model may be used, and record the decision.

    python ml/evaluation/promote.py roadlens7n --evaluation docs/evidence/phase-08-test.json
    python ml/evaluation/promote.py ... --sri-lanka docs/evidence/my-detection.json
    python ml/evaluation/promote.py ... --owner "name, date, and where it was agreed"

Adds the model to backend/app/vision/models.json with approved true or false. The rules are in
promotion.json and were written before any result existed; its amendments, about where rules are
measured and with how many places, were made before any Sri Lankan result. Passing every rule is
not enough: the project owner must agree too, and without --owner nothing is approved. Earlier
decisions are kept. A model that fails can still be tried with
ROADLENS_ALLOW_UNAPPROVED_MODEL=true, and ROADLENS_MODEL chooses the version, so going back to the
baseline means changing one setting.
"""

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]

from app.vision.models import RECORDS_FILE, ModelRecord, read_records  # noqa: E402
from ml.datasets.taxonomy import CLASSES, SHARED  # noqa: E402

RULES = Path(__file__).with_name("promotion.json")
EXPERIMENTS = ROOT / "ml" / "experiments"
MANIFESTS = ROOT / "ml" / "datasets" / "manifests"


def compare(
    rules: dict[str, Any], places: int, gain: dict[str, Any] | None, drops: dict[str, float | None]
) -> dict[str, dict[str, Any]]:
    """The two rules that compare a model with the baseline, on the Sri Lankan test set."""
    better, worse = rules["better_on_shared_classes"], rules["no_shared_class_much_worse"]
    known = {c: d for c, d in drops.items() if d is not None}
    result: dict[str, dict[str, Any]] = {}
    if gain is None:
        result["better_on_shared_classes"] = {
            "passed": False,
            "measured": "no comparison with the baseline in Sri Lanka",
            "evidence": False,
        }
    else:
        enough = places >= better["min_places"]
        low, high = gain["interval_95"]
        result["better_on_shared_classes"] = {
            "passed": enough and low > better["min_gain_lower_bound"],
            "measured": f"gain {gain['map50_gain']:+.3f}, 95% interval {low:+.3f} to {high:+.3f}"
            + ("" if enough else pilot_only(places, better["min_places"])),
            "evidence": enough,
        }
    if not known:
        result["no_shared_class_much_worse"] = {
            "passed": False,
            "measured": "no comparison with the baseline in Sri Lanka",
            "evidence": False,
        }
        return result
    enough = places >= worse["min_places"]
    worst = max(known, key=lambda c: known[c])
    unknown = [c for c in drops if c not in known]
    too_much = known[worst] > worse["max_drop_ap50"]
    result["no_shared_class_much_worse"] = {
        "passed": enough and not unknown and not too_much,
        "measured": f"least improved: {worst}, {-known[worst]:+.3f} AP50"
        + (f"; no examples of {', '.join(unknown)}" if unknown else "")
        + ("" if enough else pilot_only(places, worse["min_places"])),
        "evidence": enough and (too_much or not unknown),
    }
    return result


def pilot_only(places: int, needed: int) -> str:
    return f"; pilot only, {places} of {needed} places"


def decide(
    name: str, baseline: str, report: dict[str, Any], rules: dict[str, Any]
) -> dict[str, dict[str, Any]]:
    """Each rule with what was measured. A missing measurement counts as not passed, and
    'evidence' then says that it is missing, which is not the same as a bad result."""
    cpu = report["models"][name]["speed"]["cpu"]["p95_ms"]
    local, asked = report.get("sri_lanka", {}).get(name), rules["shown_in_sri_lanka"]
    # Accuracy is judged on the Sri Lankan test set only: see "amendments" in promotion.json.
    against = ((local or {}).get("comparison") or {}).get(baseline) or {}
    drops: dict[str, float | None] = {c: (against.get("drops") or {}).get(c) for c in SHARED}
    usable = rules["every_class_usable"]
    nothing = {"vehicles": 0, "ap50": None}
    seven = {c: ((local or {}).get("per_class") or {}).get(c, nothing) for c in CLASSES}
    weak = [
        c
        for c in CLASSES
        if seven[c]["vehicles"] < usable["min_vehicles"]
        or (seven[c]["ap50"] or 0.0) < usable["min_ap50"]
    ]
    too_low = [
        c
        for c in weak
        if local
        and seven[c]["vehicles"] >= usable["min_vehicles"]
        and (seven[c]["ap50"] or 0.0) < usable["min_ap50"]
    ]
    enough_local = bool(
        local
        and local["vehicles"] >= asked["min_vehicles"]
        and local["places"] >= asked["min_places"]
    )
    return {
        **compare(rules, local["places"] if local else 0, against.get("gain"), drops),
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
            "evidence": not weak or bool(too_low),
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
            "evidence": enough_local,
        },
    }


def verdict(decision: dict[str, dict[str, Any]], owner: str | None) -> str:
    failed = [d for d in decision.values() if not d["passed"]]
    if any(d.get("evidence", True) for d in failed):
        return "NOT APPROVED"
    return "APPROVED" if not failed and owner and owner.strip() else "BLOCKED"


def remember(experiment: dict[str, Any], promotion: dict[str, Any]) -> None:
    """Record a decision without losing the ones before it."""
    if "promotion" in experiment:
        experiment.setdefault("earlier_promotions", []).append(experiment["promotion"])
    experiment["promotion"] = promotion


def comparison(name: str, baseline: str, report: dict[str, Any]) -> dict[str, Any] | None:
    """The gain over the baseline and the fall of each shared class, from any detection report."""
    if baseline not in report.get("models", {}) or name not in report["models"]:
        return None
    new, old = (report["models"][n]["shared_classes"]["per_class"] for n in (name, baseline))
    return {
        "gain": report.get(f"gain_over_{baseline}", {}).get(name),
        "drops": {
            c: None
            if old[c]["ap50"] is None or new[c]["ap50"] is None
            else old[c]["ap50"] - new[c]["ap50"]
            for c in SHARED
        },
    }


def local_result(
    name: str, baseline: str, checksums: dict[str, str], local: dict[str, Any], manifests: Path
) -> dict[str, Any]:
    """The Sri Lankan part of the evidence, after checking that it is about these two models and a
    frozen test set. A score that the model could not get counts as 0."""
    path = manifests / f"{local['dataset']}.json"
    if not path.is_file():
        raise SystemExit("The Sri Lankan test set has no manifest")
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if local["split"] != "test" or manifest["digest"] != local["dataset_digest"]:
        raise SystemExit("Promotion needs the frozen Sri Lankan test set")
    if any(not p.startswith("lk-") for p in manifest["places"]["test"]):
        raise SystemExit("Some places of this test set are not in Sri Lanka")
    against = comparison(name, baseline, local)
    needed = [name, baseline] if against else [name]
    if any(local["checkpoints"].get(n) != checksums[n] for n in needed):
        raise SystemExit("The Sri Lankan evaluation was made with another checkpoint")
    found: dict[str, Any] = local["local"][name]
    return {**found, "map50": found["map50"] or 0.0, "comparison": {baseline: against}}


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
    parser.add_argument("--owner", help="who approved, when and where, once every rule passes")
    parser.add_argument("--baseline", default="yolo26n-v8.4.0")
    args = parser.parse_args()
    report = json.loads(args.evaluation.read_text(encoding="utf-8"))
    path = EXPERIMENTS / f"{args.name}.json"
    experiment = json.loads(path.read_text(encoding="utf-8"))
    if args.sri_lanka:
        local = json.loads(args.sri_lanka.read_text(encoding="utf-8"))
        checksums = {
            args.name: experiment["checkpoint"]["sha256"],
            args.baseline: report["models"][args.baseline]["sha256"],
        }
        found = local_result(args.name, args.baseline, checksums, local, MANIFESTS)
        report["sri_lanka"] = {args.name: found}
    rules = json.loads(RULES.read_text(encoding="utf-8"))["rules"]
    decision = decide(args.name, args.baseline, report, rules)
    status = verdict(decision, args.owner)
    approved = status == "APPROVED"
    entry = record_of(args.name, experiment, report, args.evaluation.as_posix(), approved)

    catalogue = json.loads(RECORDS_FILE.read_text(encoding="utf-8"))
    kept = [m for m in catalogue["models"] if m["version"] != entry["version"]]
    catalogue["models"] = [*kept, ModelRecord.model_validate(entry).model_dump(mode="json")]
    partial = RECORDS_FILE.with_suffix(".part")
    partial.write_text(json.dumps(catalogue, indent=2) + "\n", encoding="utf-8", newline="\n")
    read_records(partial)  # never leave a file that the server cannot read
    partial.replace(RECORDS_FILE)
    remember(
        experiment,
        {
            "approved": approved,
            "status": status,
            "decided_on": datetime.now(UTC).date().isoformat(),
            "owner": args.owner if approved else None,
            "rules": decision,
            # Reported next to the decision. It decides nothing.
            "comparison_outside_sri_lanka": comparison(args.name, args.baseline, report),
        },
    )
    path.write_text(json.dumps(experiment, indent=2) + "\n", encoding="utf-8", newline="\n")
    for rule, outcome in decision.items():
        print(f"{'pass' if outcome['passed'] else 'FAIL'}  {rule}: {outcome['measured']}")
    if status == "BLOCKED" and all(d["passed"] for d in decision.values()):
        print("Every rule passes. The project owner must still decide: see --owner")
    print(status if approved else f"{status}: stays available only with the override")


if __name__ == "__main__":
    main()
