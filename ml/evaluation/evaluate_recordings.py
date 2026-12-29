"""Measure detectors, counting and tracking on frozen recordings of our own.

    python ml/evaluation/evaluate_recordings.py detection lk-pilot-v1 yolo26n-v8.4.0 \\
        --split test --final "why this run is needed" --output docs/evidence/my-detection.json
    python ml/evaluation/evaluate_recordings.py counting ...
    python ml/evaluation/evaluate_recordings.py tracking ...

The first model is the baseline. Nothing is measured unless every file is what was frozen, and each
use of the test set is written to ml/experiments/test_runs.json. The limits for counting are those
of docs/SRS.md. Intervals are always shown, as it asks. Below ENOUGH places or clips they carry a
warning, because resampling three places gives a range that looks exact and is not.
"""

import argparse
import json
import platform
import sys
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]

from app.analytics.counting.counter import Direction  # noqa: E402
from app.analytics.counting.geometry import Line, Point, Region  # noqa: E402
from app.tracking.tracker import SessionTracker  # noqa: E402
from app.vision.detector import VehicleDetector  # noqa: E402
from app.vision.types import VehicleClass  # noqa: E402
from ml.datasets.annotations import (  # noqa: E402
    Crossing,
    Labelled,
    read_crossings,
    read_sheets,
    read_tracks,
)
from ml.datasets.recordings import FOLDER, Recording, read, verify  # noqa: E402
from ml.datasets.records import Box  # noqa: E402
from ml.datasets.taxonomy import CLASSES, IGNORE, SHARED  # noqa: E402
from ml.evaluation import detection_metrics as metrics  # noqa: E402
from ml.evaluation import tracking_metrics  # noqa: E402
from ml.evaluation.detection_metrics import Scene  # noqa: E402
from ml.evaluation.evaluate_clips import SeenFrame, count_crossings, thin  # noqa: E402
from ml.evaluation.evaluate_clips import read as read_video  # noqa: E402
from ml.evaluation.evaluate_detector import (  # noqa: E402
    CONFIDENCE,
    EXPERIMENTS,
    SIZE,
    find_model,
    look,
    relabel,
)
from ml.evaluation.matching import TOLERANCE_MS, Event, match, score  # noqa: E402

ENOUGH = 10  # places or clips, for an interval that can be trusted
MIN_EACH = 100  # labelled vehicles, before anything is said about a class
# From section 6 of docs/SRS.md
MIN_CROSSINGS = 300
MIN_CLIPS = 6
MIN_TYPED = 30  # matched crossings, before a type enters the mean
TYPE_LIMIT = 0.75
COUNTING_LIMIT = 0.90  # precision and recall
COUNT_ERROR_LIMIT = 0.10
LIVE_FPS = 15.0  # what a visitor's session reaches on the reference CPU


# --- Detection ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class View:
    """One labelled picture with the facts that results are divided by."""

    scene: Scene
    vehicles: tuple[Labelled, ...]
    light: str
    weather: str
    height: int


def few(count: int, what: str) -> str | None:
    if count >= ENOUGH:
        return None
    return f"Only {count} {what}: the true uncertainty is larger than any interval shown"


def errors(result: Mapping[str, Any]) -> dict[str, Any]:
    """Wrong and missed detections, and F1, from precision and recall of one class."""
    right = round((result["recall"] or 0) * result["vehicles"])
    precision, recall = result["precision"], result["recall"]
    both = (precision or 0) + (recall or 0)
    return {
        "false_positives": result["detections"] - right,
        "false_negatives": result["vehicles"] - right,
        "f1": 2 * precision * recall / both if precision and recall else (0.0 if both else None),
    }


def score_scenes(
    scenes: Sequence[Scene], classes: Sequence[str], curves: bool = False
) -> dict[str, Any]:
    places = len({s.place for s in scenes})
    found = metrics.evaluate(scenes, classes, CONFIDENCE, 200 if places > 1 else 0)
    for result in found["per_class"].values():
        result |= errors(result)
    found["interval_note"] = few(places, "places")
    if curves:
        every = np.ones(len(scenes))
        found["precision_at_recall_0_to_1"] = {
            c: [round(float(v), 4) for v in metrics.collect(scenes, c).curve(every)[0]]
            for c in classes
            if found["per_class"][c]["vehicles"]
        }
    return found


def by_place(scenes: Sequence[Scene], classes: Sequence[str]) -> dict[str, Any]:
    """Each place alone, and what the mean would be without it."""
    result = {}
    for place in sorted({s.place for s in scenes}):
        alone = metrics.evaluate([s for s in scenes if s.place == place], classes, CONFIDENCE, 0)
        rest = [s for s in scenes if s.place != place]
        result[place] = {
            **{k: alone[k] for k in ("pictures", "vehicles", "map50", "map50_95", "recall")},
            "map50_without_it": metrics.evaluate(rest, classes, CONFIDENCE, 0)["map50"],
        }
    return result


def conditions(views: Sequence[View], classes: Sequence[str]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for kind in ("light", "weather"):
        for value in sorted({getattr(v, kind) for v in views}):
            chosen = [v.scene for v in views if getattr(v, kind) == value]
            found = metrics.evaluate(chosen, classes, CONFIDENCE, 0)
            result[f"{kind}: {value}"] = {
                k: found[k] for k in ("pictures", "places", "vehicles", "map50", "recall")
            }
    densities: dict[str, Callable[[int], bool]] = {  # as in evaluate_detector.py
        "sparse, 0 to 9 vehicles": lambda n: n < 10,
        "medium, 10 to 19 vehicles": lambda n: 10 <= n < 20,
        "dense, 20 or more vehicles": lambda n: n >= 20,
    }
    for name, belongs in densities.items():
        if chosen := [v.scene for v in views if belongs(len(v.scene.truth))]:
            found = metrics.evaluate(chosen, classes, CONFIDENCE, 0)
            result[f"density: {name}"] = {
                k: found[k] for k in ("pictures", "places", "vehicles", "map50", "recall")
            }
    # Equal boxes in one picture cannot be told apart, so the marks are looked up by position.
    marks = {(v.scene.name, item.box): item for v in views for item in v.vehicles}

    def recall(wanted: Callable[[Labelled, float], bool]) -> dict[str, Any]:
        total: dict[str, int] = defaultdict(int)
        right = 0.0
        for v in views:

            def chosen(box: Box, _: Any, view: View = v) -> bool:
                item = marks[view.scene.name, box]
                return wanted(item, (box.bottom - box.top) * SIZE * 9 / 16)

            found = metrics.recall_of([v.scene], classes, CONFIDENCE, chosen)
            total["vehicles"] += int(found["vehicles"] or 0)
            right += (found["recall"] or 0) * (found["vehicles"] or 0)
        return {**total, "recall": right / total["vehicles"] if total["vehicles"] else None}

    result["recall"] = {
        "mostly visible": recall(lambda i, _: not i.occluded),
        "more than 30% hidden": recall(lambda i, _: i.occluded),
        "cut by the edge": recall(lambda i, _: i.truncated),
        "small: under 32 px high at 640": recall(lambda _, h: h < 32),
        "32 to 96 px high": recall(lambda _, h: 32 <= h < 96),
        "over 96 px high": recall(lambda _, h: h >= 96),
    }
    return result


def detection(
    found: Mapping[str, Sequence[View]], able: Mapping[str, Sequence[str]]
) -> dict[str, Any]:
    """Scores for each model. able names the classes that each model can report at all."""
    report: dict[str, Any] = {"models": {}}
    shared = {}
    for name, views in found.items():
        scenes = [v.scene for v in views]
        both = relabel(scenes, lambda c: c if c in SHARED else None)
        shared_views = [
            replace(
                v,
                scene=s,
                vehicles=tuple(replace(i, box=b) for i, b in zip(v.vehicles, s.truth, strict=True)),
            )
            for v, s in zip(views, both, strict=True)
        ]
        shared[name] = {c: metrics.collect(both, c) for c in SHARED}
        missing = [c for c in CLASSES if c not in able[name]]
        full = not missing
        report["models"][name] = {
            "cannot_report": missing,
            "shared_classes": score_scenes(both, SHARED, curves=True),
            "all_seven_classes": score_scenes(scenes, CLASSES, curves=True) if full else None,
            "any_vehicle": score_scenes(
                relabel(scenes, lambda c: "vehicle" if c != IGNORE else None), ["vehicle"]
            ),
            "confusion": metrics.confusion(scenes, CLASSES, CONFIDENCE),
            "places": by_place(scenes if full else both, CLASSES if full else SHARED),
            "conditions": conditions(views if full else shared_views, CLASSES if full else SHARED),
        }
    first, *others = found
    places = [v.scene.place for v in found[first]]
    if len(set(places)) > 1:
        report["gain_over_" + first] = {
            n: metrics.gain(shared[first], shared[n], places) for n in others
        }
    vehicles = {c: sum(i.box.label == c for v in found[first] for i in v.vehicles) for c in CLASSES}
    report["vehicles"] = vehicles
    report["too_few_to_judge"] = [c for c, n in vehicles.items() if n < MIN_EACH]
    # What promote.py reads, together with the gain over the baseline and the shared classes.
    report["local"] = {
        name: {
            "vehicles": sum(vehicles.values()),
            "places": len(set(places)),
            "map50": m["all_seven_classes"]["map50"] if m["all_seven_classes"] else None,
            "per_class": {
                c: {k: scores[k] for k in ("ap50", "vehicles")}
                for c, scores in m["all_seven_classes"]["per_class"].items()
            }
            if m["all_seven_classes"]
            else None,
        }
        for name, m in report["models"].items()
    }
    return report


def views_of(
    recordings: Sequence[Recording], detector: VehicleDetector, folder: Path
) -> list[View]:
    views = []
    for r in recordings:
        for name, sheet in sorted(
            read_sheets(folder / "labels" / r.id / "boxes-final.xml").items()
        ):
            image = cv2.imdecode(
                np.frombuffer((folder / "pictures" / r.id / name).read_bytes(), np.uint8), 1
            )
            scene = Scene(
                name, r.place, tuple(i.box for i in sheet.vehicles), look(detector, image)
            )
            views.append(View(scene, sheet.vehicles, r.light, r.weather, sheet.height))
    return views


# --- Counting ----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Counted:
    recording: str
    place: str
    events: list[Event]
    truth: list[Crossing]
    light: str = "day"


def _event(c: Crossing) -> Event:
    # The class of an ignored crossing is never compared; any class can stand in for it.
    label = "car" if c.label == IGNORE else c.label
    return Event(c.time_ms, c.line, Direction(c.direction), VehicleClass(label))


def without_ignored(events: Sequence[Event], truth: Sequence[Crossing]) -> list[Event]:
    """Counts that fit no real crossing but an ignored one are neither right nor wrong."""
    real = [_event(c) for c in truth if c.label != IGNORE]
    used = {id(e) for e, _ in match(events, real)}
    left = [e for e in events if id(e) not in used]
    excused = {id(e) for e, _ in match(left, [_event(c) for c in truth if c.label == IGNORE])}
    return [e for e in events if id(e) not in excused]


def marked_part(
    events: Sequence[Event], truth: Sequence[Crossing], part: tuple[float, float] | None
) -> tuple[list[Event], list[Crossing]]:
    """Only what happened while a person was marking."""
    if part is None:
        return list(events), list(truth)
    start, end = part[0] * 1000, part[1] * 1000
    return (
        [e for e in events if start <= e.time_ms <= end],
        [c for c in truth if start <= c.time_ms <= end],
    )


def count_scores(clips: Sequence[Counted], able: Sequence[str]) -> dict[str, Any]:
    """Pooled over clips, but events are only ever paired within one clip."""
    labelled = counted = matched = loose = same_way = named = nameable = twice = 0
    per_class = {c: {"labelled": 0, "counted": 0, "matched_and_named": 0} for c in CLASSES}
    for clip in clips:
        truth = [_event(c) for c in clip.truth if c.label != IGNORE]
        events = without_ignored(clip.events, clip.truth)
        result = score(events, truth)
        labelled += result.labelled
        counted += result.counted
        matched += result.matched
        loose += result.matched_any_direction
        same_way += result.same_direction
        pairs = match(events, truth)
        used = {id(e) for e, _ in pairs}
        for event in events:
            per_class[event.vehicle_class.value]["counted"] += 1
            # An extra count right beside a vehicle that was already counted.
            twice += id(event) not in used and any(
                t.line == event.line and abs(t.time_ms - event.time_ms) <= TOLERANCE_MS
                for _, t in pairs
            )
        for t in truth:
            per_class[t.vehicle_class.value]["labelled"] += 1
        for e, t in pairs:
            if t.vehicle_class.value in able:
                nameable += 1
                named += e.vehicle_class is t.vehicle_class
            per_class[t.vehicle_class.value]["matched_and_named"] += (
                e.vehicle_class is t.vehicle_class
            )

    def ratio(part: float, whole: float) -> float | None:
        return part / whole if whole else None

    return {
        "clips": len(clips),
        "labelled": labelled,
        "counted": counted,
        "matched": matched,
        "precision": ratio(matched, counted),
        "recall": ratio(matched, labelled),
        "f1": ratio(2 * matched, counted + labelled),
        "count_error": abs(counted - labelled),
        "relative_count_error": ratio(abs(counted - labelled), labelled),
        "direction_accuracy": ratio(same_way, loose),
        "class_accuracy_of_classes_it_knows": ratio(named, nameable),
        "counted_twice_rate": ratio(twice, counted),
        "missed_rate": ratio(labelled - matched, labelled),
        "per_class": {
            c: {
                **n,
                "error": n["counted"] - n["labelled"],
                "relative_error": ratio(n["counted"] - n["labelled"], n["labelled"]),
                "can_be_reported": c in able,
            }
            for c, n in per_class.items()
        },
    }


def types_at_crossing(clips: Sequence[Counted]) -> dict[str, Any]:
    """Confusion and F1 of the type, for matched crossings only."""
    table = {t: dict.fromkeys(CLASSES, 0) for t in CLASSES}
    for clip in clips:
        truth = [_event(c) for c in clip.truth if c.label != IGNORE]
        for e, t in match(without_ignored(clip.events, clip.truth), truth):
            table[t.vehicle_class.value][e.vehicle_class.value] += 1
    f1 = {}
    for c in CLASSES:
        examples, said = sum(table[c].values()), sum(row[c] for row in table.values())
        if examples >= MIN_TYPED:
            f1[c] = 2 * table[c][c] / (examples + said)
    return {
        "confusion": table,
        "f1": f1,
        "macro_f1": float(np.mean(list(f1.values()))) if f1 else None,
    }


def clip_intervals(clips: Sequence[Counted], able: Sequence[str]) -> dict[str, list[float]] | None:
    """95% intervals from resampling clips, as docs/SRS.md asks."""
    if len(clips) < 2:
        return None
    random = np.random.default_rng(0)
    keys = ("precision", "recall", "relative_count_error")
    drawn = [
        count_scores([clips[i] for i in random.integers(len(clips), size=len(clips))], able)
        for _ in range(500)
    ]
    return {
        k: [float(v) for v in np.percentile([d[k] or 0.0 for d in drawn], [2.5, 97.5])]
        for k in keys
    }


def counting(clips: Sequence[Counted], able: Sequence[str]) -> dict[str, Any]:
    total, types = count_scores(clips, able), types_at_crossing(clips)
    places = sorted({c.place for c in clips})
    target = {
        "crossings": total["labelled"] >= MIN_CROSSINGS,
        "places": len(places) >= 3,
        "clips": len(clips) >= MIN_CLIPS,
        "lighting_conditions": len({c.light for c in clips}) >= 2,
        "precision": (total["precision"] or 0) >= COUNTING_LIMIT,
        "recall": (total["recall"] or 0) >= COUNTING_LIMIT,
        "count_error": total["labelled"] > 0 and total["relative_count_error"] <= COUNT_ERROR_LIMIT,
        "type_at_crossing": (types["macro_f1"] or 0) >= TYPE_LIMIT,
    }
    return {
        "all": total,
        "intervals_95": clip_intervals(clips, able),
        "interval_note": few(len(clips), "clips"),
        "types": types,
        "places": {p: count_scores([c for c in clips if c.place == p], able) for p in places},
        "lights": {
            light: count_scores([c for c in clips if c.light == light], able)
            for light in sorted({c.light for c in clips})
        },
        "recordings": {c.recording: count_scores([c], able) for c in clips},
        "requirement": target,
        "met": all(target.values()),
    }


# --- Tracking ----------------------------------------------------------------------------------


def track_frames(
    frames: Sequence[tuple[int, SeenFrame]],
    truth: Mapping[int, tuple[tuple[int, Labelled], ...]],
    size: tuple[int, int],
) -> list[tracking_metrics.Frame]:
    """Follow the detections with the server's tracker, and compare the frames people labelled."""
    tracker = SessionTracker()
    width, height = size
    labelled = range(min(truth), max(truth) + 1)
    result = []
    for number, frame in frames:
        tracked = tracker.update(frame.detections, (height, width), frame.captured_ms)
        if number in labelled:
            found = [
                (
                    v.track_id,
                    Box(
                        v.detection.vehicle_class.value,
                        v.detection.box[0] / width,
                        v.detection.box[1] / height,
                        v.detection.box[2] / width,
                        v.detection.box[3] / height,
                    ),
                )
                for v in tracked
            ]
            real = [(n, i.box) for n, i in truth.get(number, ())]
            result.append(tracking_metrics.frame_of(real, found))
    return result


# --- Running -----------------------------------------------------------------------------------


def watch(path: Path, detector: VehicleDetector) -> tuple[list[SeenFrame], tuple[int, int]]:
    frames, size = [], (0, 0)
    for captured_ms, image in read_video(path):
        size = image.shape[1], image.shape[0]
        frames.append(SeenFrame(captured_ms, detector.detect(image, SIZE)))
    return frames, size


def note_test_run(version: str, models: dict[str, str], reason: str, kind: str) -> None:
    log = EXPERIMENTS / "test_runs.json"
    runs = json.loads(log.read_text(encoding="utf-8")) if log.exists() else []
    runs.append(
        {
            "at": datetime.now(UTC).isoformat(timespec="seconds"),
            "dataset": version,
            "models": models,
            "reason": f"{kind}: {reason}",
        }
    )
    log.write_text(json.dumps(runs, indent=2) + "\n", encoding="utf-8", newline="\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=["detection", "counting", "tracking"])
    parser.add_argument("version")
    parser.add_argument("models", nargs="+")
    parser.add_argument("--split", choices=["val", "test"], default="val")
    parser.add_argument("--final", metavar="REASON", help="required for the test set")
    parser.add_argument("--device", choices=["cpu", "cuda"], default="cuda")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.split == "test" and not args.final:
        raise SystemExit("The test set is for a final measurement. Say why with --final")
    register = read()
    manifest = verify(args.version, register)
    frozen = {row["id"] for row in manifest["recordings"]}
    needs = {"detection": "boxes", "counting": "crossings", "tracking": "tracks"}[args.kind]
    recordings = [
        r
        for r in register
        if r.id in frozen and r.split == args.split and getattr(r.labels, needs) == "final"
    ]
    if not recordings:
        raise SystemExit(f"No {args.split} recording of {args.version} has final {needs}")
    specs = {name: find_model(name) for name in args.models}
    if args.split == "test":
        hashes = {name: spec[1] for name, spec in specs.items()}
        note_test_run(args.version, hashes, args.final, args.kind)

    report: dict[str, Any] = {
        "date": datetime.now(UTC).date().isoformat(),
        "dataset": args.version,
        "dataset_digest": manifest["digest"],
        "split": args.split,
        "input_size": SIZE,
        "confidence": CONFIDENCE,
        "machine": platform.processor(),
        "checkpoints": {name: spec[1] for name, spec in specs.items()},
    }
    able = {name: [c.value for c in spec[2].values()] for name, spec in specs.items()}
    detectors = {
        name: VehicleDetector(path, sha256, args.device, SIZE, classes)
        for name, (path, sha256, classes) in specs.items()
    }
    if args.kind == "detection":
        report |= detection(
            {name: views_of(recordings, d, FOLDER) for name, d in detectors.items()}, able
        )
    else:
        report["models"] = {}
        for name, detector in detectors.items():
            runs: dict[str, Any] = {"as filmed": [], f"at {LIVE_FPS:g} a second": []}
            for r in recordings:
                frames, size = watch(FOLDER / "raw" / r.file, detector)
                numbers = {id(f): n for n, f in enumerate(frames)}
                labels = FOLDER / "labels" / r.id
                for speed, fps in zip(runs, (None, LIVE_FPS), strict=True):
                    kept = thin(frames, fps)
                    if args.kind == "counting":
                        region = (Region(tuple(Point(*p) for p in r.region)),) if r.region else ()
                        lines = [Line(Point(*a), Point(*b)) for a, b in r.lines]
                        events, _ = count_crossings(kept, size, lines, region)
                        truth = read_crossings(labels / "crossings-final.tsv")
                        events, truth = marked_part(events, truth, r.crossings_marked)
                        runs[speed].append(Counted(r.id, r.place, events, truth, r.light))
                    else:
                        tracks = read_tracks(labels / "tracks-final.xml")
                        numbered = [(numbers[id(f)], f) for f in kept]
                        runs[speed].append((r.id, track_frames(numbered, tracks.frames, size)))
            report["models"][name] = {
                speed: counting(found, able[name])
                if args.kind == "counting"
                else tracking_metrics.evaluate(dict(found))
                for speed, found in runs.items()
            }
            print(f"{name} done", flush=True)
    args.output.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
