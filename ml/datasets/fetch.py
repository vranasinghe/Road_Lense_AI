"""Download part of the approved dataset, check every file, and keep only reduced copies.

    python ml/datasets/fetch.py --images 6000

Files go to data/datasets/, which Git ignores. Safe to stop and run again: finished files are
skipped. Pictures are reduced to 1280 px and stored as JPEG, because the originals take 90 GB.
Which images are taken depends only on their names, so everyone gets the same ones.
"""

import argparse
import hashlib
import json
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
SOURCES = Path(__file__).with_name("sources.json")
TARGET = ROOT / "data" / "datasets"
DATASET = "uvh-26"
MAX_SIDE = 1280
JPEG_QUALITY = 92
ATTEMPTS = 5
HOST = "https://huggingface.co/"


@dataclass(frozen=True)
class Remote:
    name: str  # unique within the dataset
    url: str
    sha256: str


@dataclass(frozen=True)
class Stored:
    """One line of index.jsonl: where a kept picture came from."""

    name: str
    file: str
    source_sha256: str
    source_size: tuple[int, int]  # width, height
    size: tuple[int, int]
    sha256: str


def source(dataset: str) -> dict[str, Any]:
    entries = json.loads(SOURCES.read_text(encoding="utf-8"))["sources"]
    entry: dict[str, Any] = next(e for e in entries if e["id"] == dataset)
    if entry["use"] != "training":
        raise SystemExit(f"{dataset} is not approved for download: {entry['reason']}")
    return entry


def choose(names: Iterable[str], count: int) -> list[str]:
    """A repeatable random choice that does not depend on the order of the list."""
    return sorted(names, key=lambda n: hashlib.sha256(n.encode()).hexdigest())[:count]


def download(url: str, sha256: str | None = None) -> bytes:
    if not url.startswith(HOST):
        raise ValueError(f"Unexpected address: {url}")
    request = urllib.request.Request(url, headers={"User-Agent": "dataset-fetcher/1.0"})  # noqa: S310
    for attempt in range(ATTEMPTS):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310
                data = bytes(response.read())
            if sha256 is None or hashlib.sha256(data).hexdigest() == sha256:
                return data
            problem = "checksum mismatch"
        except urllib.error.HTTPError as error:
            if error.code not in (408, 429, 500, 502, 503, 504):
                raise
            problem = f"HTTP {error.code}"
        except OSError as error:
            problem = type(error).__name__
        time.sleep(5 * 2**attempt)
    raise OSError(f"Gave up after {ATTEMPTS} attempts: {problem}")


def listing(url: str) -> Iterator[dict[str, Any]]:
    """All pages of a Hugging Face folder listing."""
    next_url: str | None = f"{url}?limit=1000"
    while next_url:
        with urllib.request.urlopen(next_url, timeout=60) as response:  # noqa: S310
            yield from json.load(response)
            link = response.headers.get("Link", "")
        next_url = link.split("<")[1].split(">")[0] if 'rel="next"' in link else None


def reduce(data: bytes) -> tuple[bytes, tuple[int, int], tuple[int, int]]:
    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("not a readable picture")
    height, width = image.shape[:2]
    scale = MAX_SIDE / max(height, width)
    if scale < 1:
        size = round(width * scale), round(height * scale)
        image = cv2.resize(image, size, interpolation=cv2.INTER_AREA)
    ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
    if not ok:
        raise ValueError("could not be stored")
    return encoded.tobytes(), (width, height), (image.shape[1], image.shape[0])


def fetch_images(
    folder: Path, wanted: list[Remote], workers: int, get: Callable[[str, str], bytes] = download
) -> list[str]:
    """Returns what failed. index.jsonl gets a line only after its picture is on disk."""
    images, index = folder / "images", folder / "index.jsonl"
    images.mkdir(parents=True, exist_ok=True)
    done = {json.loads(x)["name"] for x in index.read_text().splitlines()} if index.exists() else ()
    todo = [r for r in wanted if r.name not in done]
    print(f"{len(wanted)} wanted, {len(todo)} to download", flush=True)
    lock, failed, started = threading.Lock(), [], time.monotonic()
    count = 0

    def one(remote: Remote) -> None:
        nonlocal count
        try:
            data, source_size, size = reduce(get(remote.url, remote.sha256))
        except (OSError, ValueError) as error:
            with lock:
                failed.append(f"{remote.name}: {error}")
            return
        file = f"{Path(remote.name).stem}.jpg"
        (images / file).write_bytes(data)
        stored = Stored(
            remote.name, file, remote.sha256, source_size, size, hashlib.sha256(data).hexdigest()
        )
        with lock, index.open("a", encoding="utf-8", newline="\n") as lines:
            lines.write(json.dumps(asdict(stored)) + "\n")
            count += 1
            if count % 250 == 0:
                print(f"{count}/{len(todo)} in {time.monotonic() - started:.0f} s", flush=True)

    with ThreadPoolExecutor(workers) as pool:
        list(pool.map(one, todo))
    return failed


def uvh(entry: dict[str, Any], folder: Path, count: int) -> list[Remote]:
    base = "https://huggingface.co/{}datasets/iisc-aim/UVH-26/{}/" + entry["revision"] + "/"
    tree, raw = base.format("api/", "tree"), base.format("", "resolve")
    remotes = {}
    for part in ("Train", "Val"):
        top = {f["path"]: f for f in listing(f"{tree}UVH-26-{part}")}
        labels = f"UVH-26-{part}/UVH-26-MV-{part}.json"
        target = folder / Path(labels).name
        if not target.exists():
            target.write_bytes(download(raw + labels, top[labels]["lfs"]["oid"]))
        for sub in listing(f"{tree}UVH-26-{part}/data"):
            for f in listing(tree + sub["path"]):
                name = Path(f["path"]).name
                if name in remotes:
                    raise SystemExit(f"{name} is listed twice")
                remotes[name] = Remote(name, raw + f["path"], f["lfs"]["oid"])
    return [remotes[n] for n in choose(remotes, count)]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--images", type=int, default=6000)
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()
    entry, folder = source(DATASET), TARGET / DATASET
    folder.mkdir(parents=True, exist_ok=True)
    failed = fetch_images(folder, uvh(entry, folder, args.images), args.workers)
    print(f"Finished with {len(failed)} failures", *failed[:20], sep="\n")
    sys.exit(bool(failed))


if __name__ == "__main__":
    main()
