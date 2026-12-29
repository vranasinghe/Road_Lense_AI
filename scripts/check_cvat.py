"""Check that files exported by a real CVAT are read correctly by ml/datasets/annotations.py.

    docker compose -f ../ml/tools/cvat-check.yml up -d
    uv run --with cvat-sdk==2.87.0 python ../scripts/check_cvat.py --output my.json
    docker compose -f ../ml/tools/cvat-check.yml down --volumes

Run it in backend/. It makes tasks with the project's own CC0 sample clip, puts boxes at places that
are known, exports them, and compares what our readers return. THE BOXES ARE PLACED BY THIS SCRIPT.
They mark no real vehicle, and nothing here is ground truth or says anything about accuracy.
"""

import argparse
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
import zipfile
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from cvat_sdk import make_client
from cvat_sdk.api_client import models
from cvat_sdk.core.client import Client
from cvat_sdk.core.proxies.tasks import Task

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT)]

from ml.datasets import annotations, frames  # noqa: E402
from ml.datasets.taxonomy import CLASSES, IGNORE  # noqa: E402

COMPOSE = ROOT / "ml/tools/cvat-check.yml"
CLIP = ROOT / "frontend/public/demo/road.webm"
PORT = 8970
LAST = 59  # the clip's first 60 pictures are enough
START, STEP = 10, 2  # of the task that leaves pictures out
NAMES = (*CLASSES, IGNORE, annotations.PRIVATE)
IMAGES, VIDEO, IMPORT = "CVAT for images 1.1", "CVAT for video 1.1", "CVAT 1.1"
CLOSE = 0.02  # pixels: CVAT writes two decimals


def sign_in() -> Client:
    """A user with a password that nobody sees, in a CVAT that is thrown away."""
    name, password = f"check-{secrets.token_hex(4)}", secrets.token_urlsafe(24)
    command = ["docker", "compose", "-f", str(COMPOSE), "exec", "-T"]
    command += ["-e", "DJANGO_SUPERUSER_PASSWORD", "cvat_server", "python", "manage.py"]
    command += ["createsuperuser", "--noinput", "--username", name, "--email", "a@example.invalid"]
    subprocess.run(  # noqa: S603
        command,
        check=True,
        capture_output=True,
        env={**os.environ, "DJANGO_SUPERUSER_PASSWORD": password},
    )
    for _ in range(30):  # its rules for permissions are loaded a little later
        try:
            return make_client(f"http://localhost:{PORT}", credentials=(name, password))
        except Exception:  # the kind of error depends on what is not ready
            time.sleep(2)
    raise SystemExit("CVAT does not answer")


def labels() -> list[dict[str, Any]]:
    """The set-up that docs/ANNOTATION.md asks for."""
    cut = {"name": "truncated", "mutable": True, "input_type": "checkbox"}
    cut |= {"default_value": "false", "values": ["false"]}
    return [{"name": n, "attributes": [cut] if n in CLASSES else []} for n in NAMES]


def corners(n: int, frame: int) -> list[float]:
    """Vehicle n moves right by one pixel and a quarter in each picture."""
    left, top = 20.25 + 55 * n + 1.25 * frame, 30.5 + 30 * n
    return [left, top, left + 50.5, top + 25.25]


def ids(task: Task) -> tuple[dict[str, int], dict[str, int]]:
    found = task.get_labels()
    return {x.name: x.id for x in found}, {
        x.name: x.attributes[0].id for x in found if x.attributes
    }


def put(task: Task, **content: Any) -> None:
    task.set_annotations(models.LabeledDataRequest(**content))


def tracks(task: Task, count: int) -> list[Any]:
    """One vehicle for each name: hidden from 20 to 29, then back, cut by the edge from 40."""
    label, cut = ids(task)

    def shape(n: int, name: str, frame: int, outside: bool) -> Any:
        marks = (
            [] if name not in cut else [{"spec_id": cut[name], "value": str(frame >= 40).lower()}]
        )
        return models.TrackedShapeRequest(
            type="rectangle",
            frame=frame,
            points=corners(n, frame),
            outside=outside,
            occluded=10 <= frame < 40,
            attributes=[models.AttributeValRequest(**m) for m in marks],
        )

    keys = [(0, False), (10, False), (20, True), (30, False), (40, False), (count - 1, False)]
    return [
        models.LabeledTrackRequest(
            frame=0, label_id=label[name], shapes=[shape(n, name, f, o) for f, o in keys]
        )
        for n, name in enumerate(NAMES)
    ]


def export(task: Task, form: str, folder: Path) -> Path:
    archive = folder / f"{secrets.token_hex(4)}.zip"
    task.export_dataset(form, archive, include_images=False)
    with zipfile.ZipFile(archive) as file:
        archive.with_suffix(".xml").write_bytes(file.read("annotations.xml"))
    return archive.with_suffix(".xml")


def distance(box: Any, wanted: list[float], width: int, height: int) -> float:
    have = (box.left * width, box.top * height, box.right * width, box.bottom * height)
    return max(abs(a - b) for a, b in zip(have, wanted, strict=True))


def compare_tracks(found: annotations.Tracks, places: list[int]) -> dict[str, Any]:
    """places: the number of the video's picture for each picture of the task."""
    wanted = {places[f]: f for f in range(len(places)) if not 20 <= f < 30}
    worst, names = 0.0, dict[int, set[str]]()
    marks = True
    for number, frame in wanted.items():
        for track, item in found.frames.get(number, ()):
            n = NAMES.index(item.box.label)
            names.setdefault(track, set()).add(item.box.label)
            worst = max(worst, distance(item.box, corners(n, frame), found.width, found.height))
            marks &= item.occluded is (10 <= frame < 40)
            marks &= item.truncated is (frame >= 40 and item.box.label in CLASSES)
    return {
        "frame numbers are those of the video": sorted(found.frames) == sorted(wanted),
        "every vehicle in every picture": all(
            len(found.frames.get(n, ())) == len(NAMES) for n in wanted
        ),
        "one number for one vehicle, also after it was hidden": len(names) == len(NAMES)
        and all(len(v) == 1 for v in names.values()),
        "hidden and cut marks": marks,
        "corners": worst < CLOSE,
        "largest difference in pixels": round(worst, 4),
    }


def refused(read: Callable[[Path], Any], path: Path) -> str | None:
    try:
        read(path)
    except ValueError as error:
        return str(error).replace(path.name, "file")
    return None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    client = sign_in()
    client.config.status_check_period = 0.5
    about = client.api_client.server_api.retrieve_about()[0]
    made: list[Task] = []

    def task(name: str, files: list[Path], **data: Any) -> Task:
        spec = models.TaskWriteRequest(name=name, labels=labels())
        data = {"image_quality": 100, **data}
        made.append(client.tasks.create_from_data(spec, files, data_params=data))
        return made[-1]

    report: dict[str, Any] = {
        "note": "Boxes placed by a script at known places. Checks file formats, not accuracy",
        "date": datetime.now(UTC).date().isoformat(),
        "cvat": about.version,
        "formats": [IMAGES, VIDEO],
        "clip": CLIP.relative_to(ROOT).as_posix(),
    }
    checks: dict[str, Any] = {}
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        whole = task("every picture", [CLIP], stop_frame=LAST)
        put(whole, tracks=tracks(whole, LAST + 1))
        first = export(whole, VIDEO, folder)
        found = annotations.read_tracks(first)
        checks["tracks"] = compare_tracks(found, list(range(LAST + 1)))

        again = task("imported", [CLIP], stop_frame=LAST)
        again.import_annotations(IMPORT, first)
        back = annotations.read_tracks(export(again, VIDEO, folder))
        checks["exported, imported and exported again"] = {"same": back == found}

        late = task("late", [CLIP], start_frame=START, stop_frame=START + LAST)
        put(late, tracks=tracks(late, late.size))
        read = annotations.read_tracks(export(late, VIDEO, folder))
        checks["tracks, late start"] = compare_tracks(read, [START + n for n in range(late.size)])
        thin = task(
            "with step",
            [CLIP],
            start_frame=START,
            stop_frame=START + STEP * LAST,
            frame_step=STEP,
        )
        put(thin, tracks=tracks(thin, thin.size))
        gaps_left = export(thin, VIDEO, folder)

        # Is CVAT's picture n the one that our evaluation calls n?
        video, ours = cv2.VideoCapture(str(CLIP)), []
        while len(ours) <= LAST + 1:
            ours.append(np.asarray(video.read()[1], np.int16))
        off = []
        for n in (0, 1, 17, 30, 45, LAST):
            data = np.frombuffer(whole.get_frame(n, quality="original").read(), np.uint8)
            theirs = np.asarray(cv2.imdecode(data, 1), np.int16)
            gaps = [float(np.abs(theirs - o).mean()) for o in ours]
            off.append(int(np.argmin(gaps)) - n)
        checks["pictures"] = {"offset of CVAT's picture numbers": off, "none": not any(off)}

        stills = folder / "road"
        frames.extract(CLIP, stills, 2.0)
        pictures = sorted(stills.glob("*.jpg"))
        still = task("stills", pictures)
        label, cut = ids(still)
        shapes = [
            models.LabeledShapeRequest(
                type="rectangle",
                frame=f,
                label_id=label[x],
                points=corners(n, f),
                occluded=n % 2 == 0,
                attributes=[
                    models.AttributeValRequest(spec_id=cut[x], value=str(n % 3 == 0).lower())
                ]
                if x in cut
                else [],
            )
            for f in range(len(pictures) - 1)  # the last one has no vehicle
            for n, x in enumerate(NAMES)
        ]
        put(still, shapes=shapes)
        boxes = export(still, IMAGES, folder)
        sheets = annotations.read_sheets(boxes)
        order = [i.name for i in still.get_frames_info()]
        worst, marks = 0.0, True
        for f, picture in enumerate(order[:-1]):
            sheet = sheets[picture]
            for item in (*sheet.vehicles, *(annotations.Labelled(b) for b in sheet.private)):
                n = NAMES.index(item.box.label)
                worst = max(worst, distance(item.box, corners(n, f), sheet.width, sheet.height))
                if item.box.label != annotations.PRIVATE:
                    marks &= item.occluded is (n % 2 == 0)
                    marks &= item.truncated is (n % 3 == 0 and item.box.label in CLASSES)
        filled = [sheets[p] for p in order[:-1]]
        checks["boxes"] = {
            "names of the pictures": set(sheets) == {p.name for p in pictures},
            "every class": all(
                [v.box.label for v in s.vehicles] == list(NAMES[:-1]) for s in filled
            ),
            "faces and plates kept apart": all(len(s.private) == 1 for s in filled),
            "a picture without vehicles": sheets[order[-1]].vehicles == (),
            "hidden and cut marks": marks,
            "corners": worst < CLOSE,
            "largest difference in pixels": round(worst, 4),
        }

        one = {"frame": 0, "label_id": label["car"]}
        wrong = {
            "turned box": {"type": "rectangle", "points": corners(0, 0), "rotation": 30.0},
            "polygon": {"type": "polygon", "points": [10.0, 10.0, 50.0, 10.0, 30.0, 40.0]},
        }
        messages = {}
        for kind, shape in wrong.items():
            put(still, shapes=[models.LabeledShapeRequest(**one, **shape)])
            messages[kind] = refused(annotations.read_sheets, export(still, IMAGES, folder))
        messages["tracks read as boxes"] = refused(annotations.read_sheets, first)
        messages["boxes read as tracks"] = refused(annotations.read_tracks, boxes)
        messages["tracks on every second picture"] = refused(annotations.read_tracks, gaps_left)
        checks["refused"] = {**messages, "all": all(messages.values())}
    for each in made:
        each.remove()
    report["checks"] = checks
    report["passed"] = all(
        v for group in checks.values() for v in group.values() if isinstance(v, bool)
    )
    print(json.dumps(report, indent=1))
    args.output.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n")
    sys.exit(not report["passed"])


if __name__ == "__main__":
    main()
