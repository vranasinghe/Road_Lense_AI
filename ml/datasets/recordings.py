"""The register of road recordings: what each one is, where it may be used, and that it is intact.

    python ml/datasets/recordings.py add data/recordings/raw/lk-p01-a.mp4 --details details.json
    python ml/datasets/recordings.py check
    python ml/datasets/recordings.py report --output quality.json
    python ml/datasets/recordings.py assign
    python ml/datasets/recordings.py freeze lk-pilot-v1
    python ml/datasets/recordings.py verify lk-pilot-v1

recordings.json is public, so it holds codes instead of places and names. Exact locations and the
permission documents stay in data/recordings/private/, which Git ignores. Videos, pictures and
labels are under data/recordings/ too. How to collect: docs/COLLECTION_GUIDE.md
"""

import argparse
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET  # noqa: S405  (only for its error)
from collections import defaultdict
from collections.abc import Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Literal

import cv2
import numpy as np
from pydantic import BaseModel, ConfigDict, Field, model_validator

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT)]

from ml.datasets import annotations, scenes  # noqa: E402

REGISTER = Path(__file__).with_name("recordings.json")
MANIFESTS = Path(__file__).with_name("manifests")
FOLDER = ROOT / "data" / "recordings"

SPLITS = ("train", "val", "test")
SHARES = {"train": 0.5, "val": 0.2, "test": 0.3}
MIN_TEST_PLACES = 3  # for the pilot, and for 'shown_in_sri_lanka' in promotion.json
FIRST_TEST_PLACES = 10  # what comparing two models needs there: 'min_places' of both comparisons
SEED = 20261229

MIN_SIZE = (1280, 720)
MIN_FPS = 24.5  # 25, with room for a camera that keeps uneven time
MIN_SECONDS = 60.0
MAX_LOST_FRAMES = 0.02
MAX_SHIFT = 0.01  # of the picture's width: more means that the camera moved
PILOT_MINUTES = 15  # at each test place, in each of these lights
PILOT_LIGHTS = {"day": "by day", "dusk": "at dusk"}
SAME_PLACE_POINTS = 12  # stricter than scenes.MIN_AGREEING, because here a match is an error

# What must never be in a public file: coordinates, telephone numbers, addresses of people.
PRIVATE = re.compile(r"-?\d{1,3}\.\d{4,}|\+?\d[\d \-]{8,}\d|\S+@\S+|https?://maps")

Split = Literal["train", "val", "test"]
Progress = Literal["none", "one person", "two people", "final"]
Position = tuple[float, float]


class Labels(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    boxes: Progress = "none"
    crossings: Progress = "none"
    tracks: Progress = "none"
    congestion: Progress = "none"


class Recording(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=40)
    file: str = Field(pattern=r"^[A-Za-z0-9._-]+$")
    place: str = Field(pattern=r"^[a-z]{2}-p\d{2,3}$")  # a code, such as lk-p01
    place_type: str = Field(max_length=80)
    source: str = Field(max_length=200)
    licence: str = Field(max_length=80)
    permission: Literal["written", "open licence"]
    permission_code: str = Field(pattern=r"^[A-Z0-9-]{3,20}$")  # names a file in private/
    recorded_on: date
    light: Literal["day", "dusk", "night"]
    weather: Literal["dry", "rain"]
    camera: str = Field(max_length=120)
    # Which side of most vehicles is seen. Vans and cars differ most from the front.
    facing: Literal["front", "rear", "side", "mixed"] = "mixed"
    delete_raw_by: date
    lines: tuple[tuple[Position, Position], ...] = ()
    region: tuple[Position, ...] = ()
    # The part, in seconds, in which every crossing was marked. Empty means the whole video.
    crossings_marked: Position | None = None
    # Measured by probe()
    width: int
    height: int
    fps: float
    seconds: float
    frames: int
    shift: float = 0.0  # how far the picture moved, as a share of its width
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    # Faces and number plates in the pictures that labellers get
    privacy: Literal["not done", "blurred", "nothing to blur"] = "not done"
    # Decided once
    split: Split | None = None
    assigned_on: datetime | None = None
    labels: Labels = Labels()

    @model_validator(mode="after")
    def _public_and_sensible(self) -> "Recording":
        texts = (self.place_type, self.source, self.licence, self.camera)
        if any(PRIVATE.search(t) for t in texts):
            raise ValueError("This file is public: no coordinates, telephone numbers or addresses")
        if self.delete_raw_by <= self.recorded_on:
            raise ValueError("The deletion date must be after the recording")
        points = [p for line in self.lines for p in line] + list(self.region)
        if any(not (0 <= x <= 1 and 0 <= y <= 1) for x, y in points):
            raise ValueError("Lines and regions are fractions of the picture, from 0 to 1")
        return self


def read(path: Path = REGISTER) -> list[Recording]:
    found = json.loads(path.read_text(encoding="utf-8"))["recordings"]
    recordings = [Recording.model_validate(r) for r in found]
    for name in ("id", "file", "sha256"):
        values = [getattr(r, name) for r in recordings]
        if len(set(values)) != len(values):
            raise ValueError(f"Two recordings have the same {name}")
    return recordings


def write(recordings: Sequence[Recording], path: Path = REGISTER) -> None:
    note = "Public register of road recordings. Codes only; see ml/datasets/recordings.py"
    rows = [r.model_dump(mode="json") for r in sorted(recordings, key=lambda r: r.id)]
    text = json.dumps({"note": note, "recordings": rows}, indent=1) + "\n"
    partial = path.with_suffix(".part")
    partial.write_text(text, encoding="utf-8", newline="\n")
    read(partial)  # never leave a register that cannot be read
    partial.replace(path)


def checksum(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def probe(path: Path) -> tuple[dict[str, Any], list[str]]:
    """Read the whole video. Returns what was measured, and what is wrong with it."""
    video = cv2.VideoCapture(str(path))
    if not video.isOpened():
        return {}, ["cannot be opened"]
    promised = int(video.get(cv2.CAP_PROP_FRAME_COUNT))
    times: list[float] = []
    shifts: list[float] = []
    first: Any = None
    blank = frozen = 0
    previous: Any = None
    size = (0, 0)
    while True:
        ok, frame = video.read()
        if not ok:
            break
        if size not in ((0, 0), (frame.shape[1], frame.shape[0])):
            return {}, ["changes its size"]
        size = frame.shape[1], frame.shape[0]
        times.append(float(video.get(cv2.CAP_PROP_POS_MSEC)))
        gray = cv2.cvtColor(cv2.resize(frame, (320, 180)), cv2.COLOR_BGR2GRAY).astype(np.float32)
        blank += float(gray.std()) < 5
        frozen += previous is not None and bool(np.array_equal(gray, previous))
        previous = gray
        if first is None:
            first = gray
        elif len(times) % 50 == 0:
            (dx, dy), _ = cv2.phaseCorrelate(first, gray)
            shifts.append(float(np.hypot(dx, dy)) / 320)
    video.release()
    if len(times) < 2:
        return {}, ["has no readable pictures"]
    seconds = (times[-1] - times[0]) / 1000
    # The median, because one passing lorry can look like a movement of the whole picture.
    shift = float(np.median(shifts)) if shifts else 0.0
    fps = round((len(times) - 1) / seconds, 3) if seconds > 0 else 0.0
    facts = {
        "width": size[0],
        "height": size[1],
        "fps": fps,
        "seconds": round(seconds, 2),
        "frames": len(times),
        "shift": round(shift, 4),
        "sha256": checksum(path),
    }
    problems = []
    if promised > 0 and len(times) < promised * (1 - MAX_LOST_FRAMES):
        problems.append(f"only {len(times)} of {promised} pictures can be read")
    if any(b <= a for a, b in zip(times, times[1:], strict=False)):
        problems.append("its times do not always increase")
    if size[0] < MIN_SIZE[0] or size[1] < MIN_SIZE[1]:
        problems.append(f"{size[0]}x{size[1]} is below {MIN_SIZE[0]}x{MIN_SIZE[1]}")
    if fps < MIN_FPS:
        problems.append(f"{fps} pictures a second is below {MIN_FPS:g}")
    if seconds < MIN_SECONDS:
        problems.append(f"{seconds:.0f} s is shorter than {MIN_SECONDS:g} s")
    if blank:
        problems.append(f"{blank} pictures are blank")
    if frozen > len(times) * 0.05:
        problems.append(f"{frozen} pictures repeat the one before")
    if shift > MAX_SHIFT:
        problems.append("the camera seems to have moved")
    return facts, problems


def assign(recordings: Sequence[Recording], now: datetime) -> list[Recording]:
    """Give every new place a split. Earlier decisions are never changed.

    Places are taken in the order of a hash of their code, so nobody chooses. The first ten go to
    the test set. Later ones go where most is missing.
    """
    chosen: dict[str, Split] = {r.place: r.split for r in recordings if r.split}
    waiting = sorted(
        {r.place for r in recordings} - set(chosen),
        key=lambda p: hashlib.sha256(f"{SEED}:{p}".encode()).digest(),
    )
    for place in waiting:
        have = {s: sum(v == s for v in chosen.values()) for s in SPLITS}
        total = len(chosen) + 1
        if have["test"] < FIRST_TEST_PLACES:
            chosen[place] = "test"
        else:
            missing = {s: SHARES[s] * total - have[s] for s in SPLITS}
            chosen[place] = max(("train", "val", "test"), key=lambda s: missing[s])
    return [
        r if r.split else r.model_copy(update={"split": chosen[r.place], "assigned_on": now})
        for r in recordings
    ]


def split_problems(recordings: Sequence[Recording]) -> list[str]:
    problems = [f"{r.id} has no split" for r in recordings if r.split is None]
    of: dict[str, set[str]] = defaultdict(set)
    for r in recordings:
        if r.split:
            of[r.place].add(r.split)
    problems += [f"{p} is in {' and '.join(sorted(s))}" for p, s in of.items() if len(s) > 1]
    places = {r.place for r in recordings if r.split == "test"}
    if len(places) < MIN_TEST_PLACES:
        problems.append(f"the test set has {len(places)} of {MIN_TEST_PLACES} places")
    return problems


def pictures_of(recording: Recording, folder: Path = FOLDER) -> list[Path]:
    return sorted((folder / "pictures" / recording.id).glob("*.jpg"))


def leaks(recordings: Sequence[Recording], folder: Path = FOLDER) -> list[str]:
    """Pictures, or whole views, that are under two place codes or in two splits.

    Two test places that are really one would make a result look better supported than it is.
    """
    problems = []
    seen: dict[str, Recording] = {}
    views = []
    for r in recordings:
        pictures = pictures_of(r, folder)
        for path in pictures:
            other = seen.setdefault(checksum(path), r)
            if (other.split, other.place) != (r.split, r.place):
                problems.append(f"{path.name} is also in {other.id}, another place or split")
        if pictures:
            views.append((r, scenes.describe(pictures[len(pictures) // 2])))
    for i, (a, first) in enumerate(views):
        for b, second in views[i + 1 :]:
            if a.place == b.place or first is None or second is None:
                continue
            cv2.setRNGSeed(0)
            points = scenes.agreeing_points((first[2], first[3]), (second[2], second[3]))
            if points >= SAME_PLACE_POINTS:
                problems.append(f"{a.id} ({a.split}) and {b.id} ({b.split}) look like one place")
    return problems


def label_problems(recording: Recording, folder: Path = FOLDER) -> list[str]:
    """What would make the final labels of a recording useless, or silently incomplete."""
    r = recording
    problems = []
    labels = folder / "labels" / r.id
    try:
        if r.labels.boxes == "final":
            sheets = annotations.read_sheets(labels / "boxes-final.xml")
            pictures = {p.name: p for p in pictures_of(r, folder)}
            if missing := sorted(set(pictures) - set(sheets)):
                problems.append(f"{len(missing)} pictures have no labels, such as {missing[0]}")
            if unknown := sorted(set(sheets) - set(pictures)):
                problems.append(f"labels for {len(unknown)} unknown pictures, such as {unknown[0]}")
            for name in sorted(set(sheets) & set(pictures)):
                image = cv2.imdecode(np.frombuffer(pictures[name].read_bytes(), np.uint8), 1)
                if image is None:
                    problems.append(f"{name} cannot be read")
                elif image.shape[:2] != (sheets[name].height, sheets[name].width):
                    problems.append(f"{name} was labelled at another size")
        if r.labels.crossings == "final":
            for c in annotations.read_crossings(labels / "crossings-final.tsv"):
                if c.time_ms > r.seconds * 1000:
                    problems.append(f"a crossing at {c.time_ms:.0f} ms is outside the video")
                if not 0 <= c.line < len(r.lines):
                    problems.append(f"a crossing at {c.time_ms:.0f} ms: there is no line {c.line}")
        if r.labels.tracks == "final":
            tracks = annotations.read_tracks(labels / "tracks-final.xml")
            if (tracks.width, tracks.height) != (r.width, r.height):
                problems.append("the tracks were labelled at another size")
            if tracks.frames and max(tracks.frames) >= r.frames:
                problems.append(f"a track in frame {max(tracks.frames)} is outside the video")
    except (OSError, ValueError, KeyError, ET.ParseError) as error:
        problems.append(f"its labels cannot be used: {error}")
    return [f"{r.id}: {p}" for p in problems]


def permitted(recording: Recording, folder: Path = FOLDER) -> bool:
    """Whether the document that the permission code names is there. A person must read it."""
    return any(p.stem == recording.permission_code for p in (folder / "private").glob("*"))


def quality(recordings: Sequence[Recording]) -> dict[str, Any]:
    """What the register holds, and what is missing for the pilot of docs/COLLECTION_GUIDE.md."""
    test = sorted({r.place for r in recordings if r.split == "test"})
    missing = []
    if len(test) < MIN_TEST_PLACES:
        missing.append(f"{len(test)} of {MIN_TEST_PLACES} test places")
    for place in test:
        for light, words in PILOT_LIGHTS.items():
            seconds = sum(r.seconds for r in recordings if (r.place, r.light) == (place, light))
            if seconds < PILOT_MINUTES * 60:
                missing.append(f"{place}: {int(seconds // 60)} of {PILOT_MINUTES} minutes {words}")
    shown = {"id", "place", "split", "light", "weather", "facing", "width", "height", "fps"}
    shown |= {"seconds", "frames", "shift", "sha256", "privacy", "labels"}
    return {
        "recordings": [r.model_dump(mode="json", include=shown) for r in recordings],
        "places": len({r.place for r in recordings}),
        "minutes": round(sum(r.seconds for r in recordings) / 60, 1),
        "pilot": {"complete": not missing, "missing": missing},
    }


def label_files(recording: Recording, folder: Path = FOLDER) -> list[Path]:
    return sorted((folder / "labels" / recording.id).glob("*-final.*"))


def contents(recordings: Sequence[Recording], folder: Path = FOLDER) -> list[dict[str, Any]]:
    """Every file that an evaluation reads, with its checksum."""
    return [
        {
            "id": r.id,
            "place": r.place,
            "split": r.split,
            "light": r.light,
            "weather": r.weather,
            "video_sha256": checksum(folder / "raw" / r.file),
            "pictures": {p.name: checksum(p) for p in pictures_of(r, folder)},
            "labels": {p.name: checksum(p) for p in label_files(r, folder)},
            **{k: r.model_dump(mode="json")[k] for k in ("lines", "region", "crossings_marked")},
        }
        for r in sorted(recordings, key=lambda r: r.id)
    ]


def digest(rows: Sequence[dict[str, Any]]) -> str:
    return hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()


def freeze(
    version: str,
    recordings: Sequence[Recording],
    folder: Path = FOLDER,
    manifests: Path = MANIFESTS,
) -> dict[str, Any]:
    """Fix a version for good. Any later change of a file, split or line makes verify() fail."""
    path = manifests / f"{version}.json"
    if path.exists():
        raise SystemExit(f"{version} exists and is never changed; choose a new name")
    problems = split_problems(recordings) + leaks(recordings, folder)
    for r in recordings:
        if not (folder / "raw" / r.file).is_file():
            problems.append(f"{r.id}: the video is missing")
        elif checksum(folder / "raw" / r.file) != r.sha256:
            problems.append(f"{r.id}: the video was changed since it was registered")
        if not permitted(r, folder):
            problems.append(f"{r.id}: {r.permission_code} is not in private/")
        if r.labels.boxes != "none" and r.privacy == "not done":
            problems.append(f"{r.id}: faces and plates were not dealt with before labelling")
        for kind in ("boxes", "crossings", "tracks", "congestion"):
            finished = getattr(r.labels, kind) == "final"
            if finished != any(p.name.startswith(kind) for p in label_files(r, folder)):
                problems.append(f"{r.id}: the register and the {kind} files disagree")
        if r.split == "test" and "final" not in (r.labels.boxes, r.labels.crossings):
            problems.append(f"{r.id}: its labels were not agreed by two people")
        problems += label_problems(r, folder)
    if problems:
        raise SystemExit("Not frozen:\n  " + "\n  ".join(problems))
    rows = contents(recordings, folder)
    manifest = {
        "version": version,
        "frozen_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "digest": digest(rows),
        "places": {s: sorted({r.place for r in recordings if r.split == s}) for s in SPLITS},
        "recordings": rows,
    }
    manifests.mkdir(exist_ok=True)
    path.write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8", newline="\n")
    return manifest


def verify(
    version: str,
    recordings: Sequence[Recording],
    folder: Path = FOLDER,
    manifests: Path = MANIFESTS,
) -> dict[str, Any]:
    """The manifest, if every file is still what was frozen."""
    manifest: dict[str, Any] = json.loads(
        (manifests / f"{version}.json").read_text(encoding="utf-8")
    )
    wanted = {row["id"] for row in manifest["recordings"]}
    rows = contents([r for r in recordings if r.id in wanted], folder)
    if digest(rows) != manifest["digest"] or digest(manifest["recordings"]) != manifest["digest"]:
        changed = [a["id"] for a, b in zip(manifest["recordings"], rows, strict=False) if a != b]
        raise SystemExit(f"{version} was changed after it was frozen: {', '.join(changed) or '?'}")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser("add")
    add.add_argument("video", type=Path)
    add.add_argument("--details", type=Path, required=True)
    commands.add_parser("report").add_argument("--output", type=Path, required=True)
    for name in ("check", "assign"):
        commands.add_parser(name)
    for name in ("freeze", "verify"):
        commands.add_parser(name).add_argument("version")
    args = parser.parse_args()
    recordings = read()
    if args.command == "add":
        if args.video.resolve().parent != FOLDER / "raw":
            raise SystemExit("Put the video in data/recordings/raw first; Git ignores that folder")
        facts, problems = probe(args.video)
        if not facts:
            raise SystemExit(f"{args.video.name} {problems[0]}")
        details = json.loads(args.details.read_text(encoding="utf-8"))
        write([*recordings, Recording(**details, **facts, file=args.video.name)])
        print("Registered.", *(f"Warning: {p}" for p in problems), sep="\n")
    elif args.command in ("check", "report"):
        problems = [] if recordings else ["no recordings are registered"]
        for r in recordings:
            path = FOLDER / "raw" / r.file
            if not permitted(r):
                problems.append(f"{r.id}: {r.permission_code} is not in private/")
            if not path.is_file():
                problems.append(f"{r.id}: the video is missing")
                continue
            facts, found = probe(path)
            problems += [f"{r.id}: {p}" for p in found]
            if facts and facts["sha256"] != r.sha256:
                problems.append(f"{r.id}: the video was changed since it was registered")
            if date.today() > r.delete_raw_by:
                problems.append(f"{r.id}: the raw video should have been deleted")
        if args.command == "report":
            problems += leaks(recordings)
            made = {"made_at": datetime.now(UTC).isoformat(timespec="seconds")}
            text = json.dumps(made | quality(recordings) | {"problems": problems}, indent=1)
            args.output.write_text(text + "\n", encoding="utf-8", newline="\n")
        print("\n".join(problems) or f"{len(recordings)} recordings: no problems")
        sys.exit(bool(problems))
    elif args.command == "assign":
        write(assign(recordings, datetime.now(UTC)))
        print("\n".join(split_problems(read())) or "Every place has one split")
    elif args.command == "freeze":
        print(freeze(args.version, recordings)["digest"])
    else:
        print(verify(args.version, recordings)["digest"], "unchanged")


if __name__ == "__main__":
    main()
