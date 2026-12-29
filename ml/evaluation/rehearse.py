"""Try the whole evaluation of our own recordings on material whose results are already known.

    python ml/evaluation/rehearse.py --output docs/evidence/phase-11-rehearsal.json

This is a REHEARSAL of the tools, not a measurement of Sri Lankan roads. The five European clips of
docs/COUNTING.md stand in for videos, and Indian validation pictures for pictures. Counting must
give the numbers recorded in Phase 04, detection those of evaluate_detector.py, and a tracker that
is compared with itself must get a perfect score. Everything is written to a temporary folder.
"""

import argparse
import json
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest import mock
from xml.sax.saxutils import quoteattr

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]

from app.tracking.tracker import SessionTracker  # noqa: E402
from app.vision.detector import VehicleDetector  # noqa: E402
from ml.datasets import recordings  # noqa: E402
from ml.datasets.records import Box  # noqa: E402
from ml.datasets.taxonomy import CLASSES  # noqa: E402
from ml.evaluation import detection_metrics as metrics  # noqa: E402
from ml.evaluation import evaluate_recordings as evaluation  # noqa: E402
from ml.evaluation.evaluate_clips import CLIPS, LABELS  # noqa: E402
from ml.evaluation.evaluate_detector import CONFIDENCE, find_model, look, read_scenes  # noqa: E402

BASELINE, MODEL = "yolo26n-v8.4.0", "roadlens7n"
PICTURES = 40  # for each of three stand-in places
TRACKED = 250  # frames


def box_xml(label: str, box: Box, width: int, height: int, extra: str = "") -> str:
    sides = (box.left * width, box.top * height, box.right * width, box.bottom * height)
    names = zip(("xtl", "ytl", "xbr", "ybr"), sides, strict=True)
    place = " ".join(f'{k}="{v:.6f}"' for k, v in names)
    return f'<box label="{label}" occluded="0" {place} {extra}/>'


def tracked_xml(path: Path, detector: VehicleDetector) -> str:
    """What the tracker itself found, written as if a person had labelled it."""
    frames, (width, height) = evaluation.watch(path, detector)
    tracker = SessionTracker()
    tracks: dict[int, list[str]] = {}
    for n, frame in enumerate(frames[:TRACKED]):
        for v in tracker.update(frame.detections, (height, width), frame.captured_ms):
            b = v.detection.box
            box = Box("car", b[0] / width, b[1] / height, b[2] / width, b[3] / height)
            line = box_xml("car", box, width, height, f'frame="{n}" outside="0"')
            tracks.setdefault(v.track_id, []).append(line)
    body = "".join(f'<track id="{n}" label="car">{"".join(b)}</track>' for n, b in tracks.items())
    size = f"<original_size><width>{width}</width><height>{height}</height></original_size>"
    meta = f"<version>1.1</version><meta><task>{size}</task></meta>"
    return f"<annotations>{meta}{body}</annotations>"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", choices=["cpu", "cuda"], default="cuda")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    path, sha256, classes = find_model(BASELINE)
    pretrained = VehicleDetector(path, sha256, args.device, 640, classes)
    path, sha256, classes = find_model(MODEL)
    trained = VehicleDetector(path, sha256, args.device, 640, classes)
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name) / "recordings"
        made = []
        scenes = read_scenes("uvh26-7c-v1", "val")
        views = scenes[:: len(scenes) // (3 * PICTURES)][: 3 * PICTURES]
        for n, label in enumerate(json.loads(LABELS.read_text(encoding="utf-8"))["clips"]):
            code = f"xx-p{n + 1:02d}"
            for kind in ("raw", "private", f"pictures/{code}", f"labels/{code}"):
                (folder / kind).mkdir(parents=True, exist_ok=True)
            video, labels = folder / "raw" / label["file"], folder / "labels" / code
            video.write_bytes((CLIPS / label["file"]).read_bytes())
            rows = "".join(f"{t}\t0\t{d}\t{k}\n" for t, d, k in label["crossings"])
            header = "time_ms\tline\tdirection\tclass\n"
            (labels / "crossings-final.tsv").write_text(header + rows, encoding="utf-8")
            done = {"crossings": "final"}
            if n < 3:
                images = []
                for path, scene in views[n * PICTURES : (n + 1) * PICTURES]:
                    (folder / "pictures" / code / path.name).write_bytes(path.read_bytes())
                    boxes = "".join(box_xml(b.label, b, 1280, 720) for b in scene.truth)
                    head = f'<image name={quoteattr(path.name)} width="1280" height="720">'
                    images.append(f"{head}{boxes}</image>")
                body = f"<version>1.1</version>{''.join(images)}"
                (labels / "boxes-final.xml").write_text(f"<annotations>{body}</annotations>")
                done["boxes"] = "final"
            if n == 0:
                (labels / "tracks-final.xml").write_text(tracked_xml(video, pretrained))
                done["tracks"] = "final"
            (folder / "private" / "REHEARSAL.txt").write_text("stand-in")
            facts, problems = recordings.probe(video)
            print(code, label["file"], problems, flush=True)
            made.append(
                recordings.Recording.model_validate(
                    {
                        "id": code,
                        "file": label["file"],
                        "place": code,
                        "place_type": "stand-in",
                        "source": "European clip and Indian pictures",
                        "licence": "see clips.json",
                        "permission": "open licence",
                        "permission_code": "REHEARSAL",
                        "recorded_on": "2026-01-01",
                        "light": "day",
                        "weather": "dry",
                        "camera": "stand-in",
                        "privacy": "nothing to blur",
                        "delete_raw_by": "2099-01-01",
                        "lines": [label["line"]],
                        "crossings_marked": [label["from_ms"] / 1000, label["to_ms"] / 1000],
                        "labels": done,
                        **facts,
                    }
                )
            )
        register, manifests = Path(name) / "recordings.json", Path(name) / "manifests"
        recordings.write([r.model_copy(update={"split": "test"}) for r in made], register)
        made = recordings.read(register)
        recordings.freeze("rehearsal", made, folder, manifests)
        results: dict[str, Any] = {}
        for kind, model in (("detection", MODEL), ("counting", BASELINE), ("tracking", BASELINE)):
            output = Path(name) / f"{kind}.json"
            command = ["", kind, "rehearsal", model, "--split", "test", "--final", "rehearsal"]
            command += ["--device", args.device, "--output", str(output)]
            with (
                mock.patch.object(sys, "argv", command),
                mock.patch.object(evaluation, "FOLDER", folder),
                mock.patch.object(evaluation, "note_test_run"),  # no real test set was used
                mock.patch.object(evaluation, "read", lambda: made),
                mock.patch.object(
                    evaluation,
                    "verify",
                    lambda v, r: recordings.verify(v, r, folder, manifests),
                ),
            ):
                evaluation.main()
            results[kind] = json.loads(output.read_text(encoding="utf-8"))["models"][model]
        import cv2

        seen = [
            metrics.Scene(s.name, s.place, s.truth, look(trained, cv2.imread(str(p))))
            for p, s in views
        ]
        direct = metrics.evaluate(seen, CLASSES, CONFIDENCE, 0)
    filmed, slow = results["counting"]["as filmed"], results["counting"]["at 15 a second"]
    track = results["tracking"]["as filmed"]["xx-p01"]
    old = json.loads((ROOT / "docs/evidence/phase-04-clips-gpu.json").read_text(encoding="utf-8"))
    known = {r["fps"]: r["all"] for r in old["runs"] if r["image_size"] == 640 and "fps" in r}

    def pair(found: dict[str, Any], before: dict[str, Any]) -> dict[str, Any]:
        keys = ("labelled", "counted", "matched")
        return {"now": {k: found[k] for k in keys}, "phase 04": {k: before[k] for k in keys}}

    report = {
        "note": "REHEARSAL of the tools with stand-ins. It says nothing about Sri Lankan roads",
        "date": datetime.now(UTC).date().isoformat(),
        "counting as filmed": pair(filmed["all"], known["as filmed (25 to 30)"]),
        "counting at 15 a second": pair(slow["all"], known[15]),
        "requirement": filmed["requirement"],
        "detection map50": {
            "now": results["detection"]["all_seven_classes"]["map50"],
            "evaluate_detector.py": direct["map50"],
        },
        "tracker against itself": {
            k: track[k] for k in ("frames", "hota", "idf1", "identity_switches")
        },
    }
    checks = [v for k, v in report.items() if k.startswith("counting")]
    same = all(v["now"] == v["phase 04"] for v in checks)
    gap = abs(results["detection"]["all_seven_classes"]["map50"] - direct["map50"])
    report["passed"] = same and gap < 1e-6 and track["hota"] > 0.999
    print(json.dumps(report, indent=1))
    args.output.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n")
    sys.exit(not report["passed"])


if __name__ == "__main__":
    main()
