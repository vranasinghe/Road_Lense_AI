"""Find pictures that show the same place, so that a place is never both trained and tested on.

UVH-26 does not say which camera took a picture. Fixed cameras see the same buildings and road
markings each time, so two pictures from one camera share many fixed points in the same position.
Pictures are linked when enough points agree, and links are followed: A-B and B-C put A, B and C in
one group. Joining two places by mistake is harmless; missing a link is what must be rare.
"""

import hashlib
from collections.abc import Iterable, Sequence
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path
from typing import Any

import cv2
import numpy as np

Array = np.ndarray[Any, np.dtype[Any]]

WIDTH = 640
FEATURES = 700
NEIGHBOURS = 25  # candidates compared in detail for each picture
# Fixed points that must agree on one small shift, turn and zoom. Chosen by looking at pairs, before
# any training: at 7 points 11 of 14 pairs were one place, at 6 points only 2 or 3 of 14.
MIN_AGREEING = 7
NEAR_DUPLICATE_BITS = 6  # of 256


class Groups:
    """Union-find."""

    def __init__(self, count: int) -> None:
        self._parent = list(range(count))

    def find(self, item: int) -> int:
        while self._parent[item] != item:
            self._parent[item] = self._parent[self._parent[item]]
            item = self._parent[item]
        return item

    def join(self, a: int, b: int) -> None:
        a, b = self.find(a), self.find(b)
        self._parent[max(a, b)] = min(a, b)

    def labels(self) -> list[int]:
        return [self.find(i) for i in range(len(self._parent))]


def fingerprint(gray: Array) -> Array:
    """256 bits: is each cell of a 17x16 grid clearly darker than its right neighbour?

    Clearly, because in an even area, such as sky, noise alone would decide.
    """
    small = cv2.resize(gray, (17, 16), interpolation=cv2.INTER_AREA).astype(np.int16)
    return np.packbits(small[:, 1:] > small[:, :-1] + 3)


def layout(gray: Array) -> Array:
    """A short description of where edges are, for finding candidates quickly."""
    small = cv2.resize(gray, (160, 96), interpolation=cv2.INTER_AREA).astype(np.float32)
    dx, dy = cv2.Sobel(small, cv2.CV_32F, 1, 0), cv2.Sobel(small, cv2.CV_32F, 0, 1)
    strength = np.sqrt(np.sqrt(dx**2 + dy**2))
    angle = np.arctan2(dy, dx) % np.pi
    bins = []
    for k in range(6):
        near = np.cos(angle - k * np.pi / 6) ** 2
        bins.append(cv2.resize(strength * near**4, (20, 12), interpolation=cv2.INTER_AREA))
    v = np.stack(bins)
    v = (v - v.mean(axis=0, keepdims=True)).ravel()
    return np.asarray(v / (np.linalg.norm(v) + 1e-6), np.float32)


def describe(path: Path) -> tuple[Array, Array, Array, Array] | None:
    """Fingerprint, layout, point positions and point descriptions. None if unreadable."""
    data = np.frombuffer(path.read_bytes(), np.uint8)
    gray = cv2.imdecode(data, cv2.IMREAD_GRAYSCALE)
    if gray is None:
        return None
    gray = cv2.resize(gray, (WIDTH, round(gray.shape[0] * WIDTH / gray.shape[1])))
    points, descriptions = cv2.ORB.create(nfeatures=FEATURES, fastThreshold=10).detectAndCompute(
        cv2.createCLAHE(3.0, (8, 8)).apply(gray), None
    )
    if descriptions is None:
        descriptions = np.zeros((0, 32), np.uint8)
    positions = np.array([p.pt for p in points], np.float32).reshape(-1, 2)
    return fingerprint(gray), layout(gray), positions, descriptions


def agreeing_points(a: tuple[Array, Array], b: tuple[Array, Array]) -> int:
    """Points found in both pictures that fit one small movement of the camera."""
    if min(len(a[1]), len(b[1])) < MIN_AGREEING:
        return 0
    matches = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True).match(a[1], b[1])
    matches = [m for m in matches if m.distance <= 64]
    if len(matches) < MIN_AGREEING:
        return 0
    source = np.array([a[0][m.queryIdx] for m in matches])
    target = np.array([b[0][m.trainIdx] for m in matches])
    transform, inliers = cv2.estimateAffinePartial2D(
        source, target, method=cv2.RANSAC, ransacReprojThreshold=4, maxIters=500
    )
    if transform is None:
        return 0
    zoom = float(np.hypot(transform[0, 0], transform[1, 0]))
    turn = abs(float(np.degrees(np.arctan2(transform[1, 0], transform[0, 0]))))
    if not (0.6 <= zoom <= 1.7 and turn <= 15):
        return 0
    # Points crowded in one corner may be a repeated sign or a leftover logo, not a place.
    spread = target[inliers.ravel().astype(bool)]
    if len(spread) < 2 or np.ptp(spread, axis=0).max() < WIDTH * 0.15:
        return 0
    return len(spread)


_POINTS: list[tuple[Array, Array]] = []


def _share(points: list[tuple[Array, Array]]) -> None:
    global _POINTS
    cv2.setNumThreads(1)
    _POINTS = points


def _agree(pair: tuple[int, int]) -> int:
    cv2.setRNGSeed(0)  # the same pictures must always give the same groups
    return agreeing_points(_POINTS[pair[0]], _POINTS[pair[1]])


def candidates(layouts: Array, prints: Array, neighbours: int = NEIGHBOURS) -> set[tuple[int, int]]:
    """The most similar pictures of each picture, by layout, plus all nearly identical ones."""
    pairs: set[tuple[int, int]] = set()
    for start in range(0, len(layouts), 512):
        close = layouts[start : start + 512] @ layouts.T
        for row, scores in enumerate(close, start):
            scores[row] = -np.inf
            best = np.argpartition(-scores, min(neighbours, len(scores) - 1))[:neighbours]
            pairs.update((min(row, int(j)), max(row, int(j))) for j in best if j != row)
    return pairs | near_duplicates(prints)


def near_duplicates(prints: Array, bits: int = NEAR_DUPLICATE_BITS) -> set[tuple[int, int]]:
    pairs: set[tuple[int, int]] = set()
    for i in range(len(prints) - 1):
        different = np.bitwise_count(prints[i + 1 :] ^ prints[i]).sum(axis=1)
        pairs.update((i, i + 1 + int(j)) for j in np.flatnonzero(different <= bits))
    return pairs


def exact_duplicates(checksums: Sequence[str]) -> list[list[int]]:
    seen: dict[str, list[int]] = {}
    for index, checksum in enumerate(checksums):
        seen.setdefault(checksum, []).append(index)
    return [indexes for indexes in seen.values() if len(indexes) > 1]


def link(
    points: list[tuple[Array, Array]], pairs: Iterable[tuple[int, int]], workers: int
) -> dict[tuple[int, int], int]:
    """How many fixed points agree, for each pair."""
    ordered = sorted(pairs)
    # Not "fork", the default on Linux: a copy of a process with OpenCV's threads can wait forever.
    with ProcessPoolExecutor(
        workers, initializer=_share, initargs=(points,), mp_context=get_context("spawn")
    ) as pool:
        return dict(zip(ordered, pool.map(_agree, ordered, chunksize=256), strict=True))


def split_of(group: str, seed: int, shares: dict[str, float]) -> str:
    """Decided by the group's name alone, not by what the group contains."""
    digest = hashlib.sha256(f"{seed}:{group}".encode()).digest()
    place, edge = int.from_bytes(digest[:8]) / 2**64, 0.0
    for name, share in shares.items():
        edge += share
        if place < edge:
            return name
    return name
