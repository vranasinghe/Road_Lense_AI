"""Take still pictures from a recording, and blur faces and number plates in them.

    python ml/datasets/frames.py extract lk-p01-a --every 4
    python ml/datasets/frames.py blur lk-p01-a --marks data/recordings/labels/lk-p01-a/private.xml

extract writes to data/recordings/frames/, which only the owner may see. blur writes to
data/recordings/pictures/, which the labellers get. The raw video is never changed.
"""

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT)]

from ml.datasets.annotations import Labelled, Sheet, read_sheets  # noqa: E402
from ml.datasets.recordings import FOLDER, read  # noqa: E402
from ml.datasets.records import Box  # noqa: E402

Array = np.ndarray[Any, np.dtype[Any]]
SAME = 0.005  # a picture in which less than this share changed shows nothing new
MAX_HIDDEN = 0.15  # of a vehicle's box; more blur than this may hide what a model needs


def _small(frame: Array) -> Array:
    return np.asarray(cv2.cvtColor(cv2.resize(frame, (320, 180)), cv2.COLOR_BGR2GRAY), np.int16)


def extract(video: Path, target: Path, every_s: float) -> dict[str, int]:
    """One picture every few seconds, without those that look like the last one kept."""
    target.mkdir(parents=True, exist_ok=True)
    if any(target.iterdir()):
        raise SystemExit(f"{target.name} already has pictures")
    source = cv2.VideoCapture(str(video))
    due, last = 0.0, None
    kept = alike = 0
    while True:
        ok, frame = source.read()
        if not ok:
            break
        now = float(source.get(cv2.CAP_PROP_POS_MSEC))
        if now < due:
            continue
        due = now + every_s * 1000
        small = _small(frame)
        if last is not None and float((np.abs(small - last) > 25).mean()) < SAME:
            alike += 1  # a standing queue, or an empty road
            continue
        last = small
        name = f"{target.name}_{round(now):08d}.jpg"
        # Not imwrite: it cannot write to every folder name on Windows.
        _, data = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 95])
        (target / name).write_bytes(data.tobytes())
        kept += 1
    return {"kept": kept, "left_out_as_alike": alike}


def blur(image: Array, marks: Sequence[Box]) -> Array:
    """Replace each marked part by a few flat squares, which cannot be turned back."""
    result = image.copy()
    height, width = image.shape[:2]
    for m in marks:
        left, right = int(m.left * width), int(np.ceil(m.right * width))
        top, bottom = int(m.top * height), int(np.ceil(m.bottom * height))
        part = result[top:bottom, left:right]
        if part.size:
            few = cv2.resize(part, (3, 2), interpolation=cv2.INTER_AREA)
            size = part.shape[1], part.shape[0]
            result[top:bottom, left:right] = cv2.resize(few, size, interpolation=cv2.INTER_NEAREST)
    return result


def hidden(vehicle: Box, marks: Sequence[Box]) -> float:
    """Share of a vehicle's box that the blur covers. Overlapping marks count twice."""
    covered = 0.0
    for m in marks:
        width = min(vehicle.right, m.right) - max(vehicle.left, m.left)
        height = min(vehicle.bottom, m.bottom) - max(vehicle.top, m.top)
        covered += max(width, 0) * max(height, 0)
    return min(covered / vehicle.area, 1.0) if vehicle.area else 0.0


def too_hidden(sheet: Sheet, marks: Sequence[Box]) -> list[Labelled]:
    return [v for v in sheet.vehicles if hidden(v.box, marks) > MAX_HIDDEN]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("extract")
    one.add_argument("--every", type=float, default=4.0, help="seconds")
    two = commands.add_parser("blur")
    two.add_argument("--marks", type=Path, required=True, help="CVAT file with 'private' boxes")
    for command in (one, two):
        command.add_argument("id")
    args = parser.parse_args()
    recording = next((r for r in read() if r.id == args.id), None)
    if recording is None:
        raise SystemExit(f"{args.id} is not registered")
    frames = FOLDER / "frames" / args.id
    if args.command == "extract":
        found = extract(FOLDER / "raw" / recording.file, frames, args.every)
        print(json.dumps(found))
        return
    sheets, target = read_sheets(args.marks), FOLDER / "pictures" / args.id
    names = {p.name for p in frames.glob("*.jpg")}
    if missing := sorted(names - set(sheets)):
        raise SystemExit(f"{len(missing)} pictures were not looked at, such as {missing[0]}")
    target.mkdir(parents=True, exist_ok=True)
    marked = 0
    for name in sorted(names):
        image = cv2.imdecode(np.frombuffer((frames / name).read_bytes(), np.uint8), 1)
        if image is None:
            raise SystemExit(f"{name} cannot be read")
        clean = blur(np.asarray(image), sheets[name].private)
        _, data = cv2.imencode(".jpg", clean, [cv2.IMWRITE_JPEG_QUALITY, 95])
        (target / name).write_bytes(data.tobytes())
        marked += len(sheets[name].private)
    print(f"{len(names)} pictures, {marked} parts blurred")


if __name__ == "__main__":
    main()
