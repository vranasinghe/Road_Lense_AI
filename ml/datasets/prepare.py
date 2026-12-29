"""Check UVH-26, group pictures by place, split by group, and write a versioned manifest.

    python ml/datasets/prepare.py --version uvh26-7c-v1

Reads what fetch.py stored. Writes YOLO label files next to the pictures, the picture lists to
data/prepared/<version>/, and the manifest to ml/datasets/manifests/, which is committed. The file
given to the trainer names only the training and validation pictures; the test list is separate and
only evaluate_detector.py reads it.
"""

import argparse
import hashlib
import json
import os
import statistics
import time
from collections import Counter
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from functools import partial
from multiprocessing import get_context
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from ml.datasets import scenes
from ml.datasets.fetch import DATASET, ROOT, TARGET, choose, source
from ml.datasets.records import Picture, distribution, read_coco, read_index, to_yolo
from ml.datasets.taxonomy import CLASSES, UVH_26

FOLDER = TARGET / DATASET
PREPARED = ROOT / "data" / "prepared"
MANIFESTS = Path(__file__).with_name("manifests")
SPLITS = {"train": 0.70, "val": 0.15, "test": 0.15}
SEED = 20261229


@dataclass(frozen=True)
class Item:
    picture: Picture
    file: str
    source_sha256: str
    sha256: str
    group: str
    split: str


def problem(path: Path, sha256: str, size: tuple[int, int]) -> str | None:
    """Why a stored picture cannot be used, if it cannot."""
    if not path.is_file():
        return "missing"
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != sha256:
        return "changed since it was downloaded"
    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        return "unreadable"
    if (image.shape[1], image.shape[0]) != tuple(size):
        return "wrong size"
    if float(image.std()) < 5:
        return "blank"
    return None


def _look(folder: Path, entry: dict[str, Any]) -> tuple[str | None, Any]:
    cv2.setNumThreads(1)
    path = folder / entry["file"]
    reason = problem(path, entry["sha256"], entry["size"])
    return (reason, None) if reason else (None, scenes.describe(path))


def find_places(
    looks: Sequence[tuple[Any, Any, Any, Any]], workers: int
) -> tuple[list[int], dict[str, Any]]:
    """The group of each picture, and how the grouping went."""
    prints = np.stack([look[0] for look in looks])
    layouts = np.stack([look[1] for look in looks])
    points = [(look[2], look[3]) for look in looks]
    nearly = scenes.near_duplicates(prints)
    agreeing = scenes.link(points, scenes.candidates(layouts, prints), workers)
    groups = scenes.Groups(len(looks))
    for (a, b), count in agreeing.items():
        if count >= scenes.MIN_AGREEING or (a, b) in nearly:
            groups.join(a, b)
    labels = groups.labels()
    sizes = Counter(labels).values()
    return labels, {
        "pairs_compared": len(agreeing),
        "pairs_linked": sum(n >= scenes.MIN_AGREEING for n in agreeing.values()),
        "near_duplicate_pairs": len(nearly),
        "groups": len(sizes),
        "pictures_alone": sum(n == 1 for n in sizes),
        "largest_group": max(sizes),
        "median_group": statistics.median(sizes),
        "agreeing_points": {f"{a}|{b}": n for (a, b), n in agreeing.items()},
    }


def digest(items: Sequence[Item]) -> str:
    """Changes when any picture, box, group or split does."""
    total = hashlib.sha256()
    for i in sorted(items, key=lambda i: i.picture.name):
        labels = to_yolo(i.picture.boxes)
        total.update(f"{i.picture.name}|{i.source_sha256}|{i.group}|{i.split}|{labels}\n".encode())
    return total.hexdigest()


def label_digest(files: Sequence[Path]) -> str:
    """Of the label files on disk, so that training can tell whether they were changed."""
    total = hashlib.sha256()
    for path in sorted(files):
        total.update(path.name.encode() + b"\0" + path.read_bytes() + b"\0")
    return total.hexdigest()


def label_file(picture: Path) -> Path:
    return picture.parent.parent / "labels" / f"{picture.stem}.txt"


def pictures_of(version: str, split: str) -> list[Path]:
    """The pictures of one split, after checking lists and labels against the manifest."""
    manifest = json.loads((MANIFESTS / f"{version}.json").read_text(encoding="utf-8"))
    lines = (PREPARED / version / f"{split}.txt").read_text(encoding="utf-8").split("\n")
    pictures = [Path(line) for line in lines if line]
    listed = manifest["splits"][split]
    digest = label_digest([label_file(p) for p in pictures])
    if len(pictures) != listed["pictures"] or digest != listed["labels_sha256"]:
        raise SystemExit(f"{version} {split} differs from its manifest; run prepare.py again")
    return pictures


def prepare(count: int, workers: int) -> tuple[list[Item], dict[str, Any], dict[str, int]]:
    index = read_index(FOLDER)
    pictures: dict[str, Picture] = {}
    label_problems: Counter[str] = Counter()
    for part in ("Train", "Val"):
        path = FOLDER / f"UVH-26-MV-{part}.json"
        read, found = read_coco(json.loads(path.read_text(encoding="utf-8")), UVH_26)
        label_problems += found
        if any(p.name in pictures for p in read):
            raise SystemExit("A picture is in both published parts")
        pictures |= {p.name: p for p in read}
    names = choose(index, count)
    if len(names) < count:
        raise SystemExit(f"Only {len(names)} of {count} pictures are downloaded; run fetch.py")
    if missing := [n for n in names if n not in pictures]:
        raise SystemExit(f"{len(missing)} pictures have no labels, such as {missing[0]}")

    entries = [index[n] for n in names]
    # Not "fork", the default on Linux: a copy of a process with OpenCV's threads can wait forever.
    with ProcessPoolExecutor(workers, mp_context=get_context("spawn")) as pool:
        looks = list(pool.map(partial(_look, FOLDER / "images"), entries, chunksize=16))
    bad = {n: reason for n, (reason, _) in zip(names, looks, strict=True) if reason}
    same = scenes.exact_duplicates([e["source_sha256"] for e in entries])
    repeated = {names[i] for indexes in same for i in indexes[1:]}
    keep = [i for i, n in enumerate(names) if n not in bad and n not in repeated]
    labels, grouping = find_places([looks[i][1] for i in keep], workers)
    links = {
        tuple(names[keep[int(x)]] for x in k.split("|")): n
        for k, n in grouping.pop("agreeing_points").items()
    }
    items = []
    for position, i in enumerate(keep):
        group = Path(names[keep[labels[position]]]).stem  # named after its first picture
        entry = entries[i]
        items.append(
            Item(
                pictures[names[i]],
                entry["file"],
                entry["source_sha256"],
                entry["sha256"],
                group,
                scenes.split_of(group, SEED, SPLITS),
            )
        )
    checks = {
        "label_problems_in_the_whole_source": dict(label_problems),
        "unusable_pictures": bad,
        "exact_duplicates_removed": sorted(repeated),
        "grouping": grouping,
    }
    return items, checks, {"|".join(k): n for k, n in links.items()}


def write(version: str, items: Sequence[Item], checks: dict[str, Any]) -> dict[str, Any]:
    labels, lists = FOLDER / "labels", PREPARED / version
    labels.mkdir(exist_ok=True)
    lists.mkdir(parents=True, exist_ok=True)
    MANIFESTS.mkdir(exist_ok=True)
    for i in items:
        (labels / f"{Path(i.file).stem}.txt").write_text(to_yolo(i.picture.boxes), newline="\n")
    parts = {s: [i for i in items if i.split == s] for s in SPLITS}
    for split, members in parts.items():
        lines = "".join(f"{(FOLDER / 'images' / i.file).as_posix()}\n" for i in members)
        (lists / f"{split}.txt").write_text(lines, encoding="utf-8", newline="\n")
    names = "".join(f"  {n}: {c}\n" for n, c in enumerate(CLASSES))
    (lists / "dataset.yaml").write_text(
        f"path: {lists.as_posix()}\ntrain: train.txt\nval: val.txt\nnames:\n{names}",
        encoding="utf-8",
        newline="\n",
    )
    entry = source(DATASET)
    summary = {
        "version": version,
        "digest": digest(items),
        "source": {k: entry[k] for k in ("id", "title", "license", "revision", "pages")},
        "seed": SEED,
        "shares_asked": SPLITS,
        "pictures": len(items),
        "splits": {
            s: {
                "pictures": len(members),
                "groups": len({i.group for i in members}),
                "classes": distribution(i.picture for i in members),
                "labels_sha256": label_digest(
                    [label_file(FOLDER / "images" / i.file) for i in members]
                ),
            }
            for s, members in parts.items()
        },
        "checks": checks,
    }
    (MANIFESTS / f"{version}.json").write_text(json.dumps(summary, indent=2) + "\n", newline="\n")
    rows = [f"{i.picture.name}\t{i.split}\t{i.group}\t{i.source_sha256}\n" for i in items]
    header = "picture\tsplit\tgroup\tsource_sha256\n"
    (MANIFESTS / f"{version}.tsv").write_text(header + "".join(sorted(rows)), newline="\n")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True)
    parser.add_argument("--images", type=int, default=6000)
    parser.add_argument("--workers", type=int, default=min(10, os.cpu_count() or 1))
    args = parser.parse_args()
    started = time.monotonic()
    items, checks, links = prepare(args.images, args.workers)
    summary = write(args.version, items, checks)
    # For looking at doubtful pairs by eye; too large to commit.
    (PREPARED / args.version / "links.json").write_text(json.dumps(links))
    print(json.dumps(summary, indent=2))
    print(f"{time.monotonic() - started:.0f} s")


if __name__ == "__main__":
    main()
