"""Tracking scores: HOTA, IDF1, identity switches and broken tracks.

HOTA follows Luiten et al. (2021), IDF1 Ristani et al. (2016), and switches, broken tracks and MOTA
CLEAR MOT, all as the authors' TrackEval computes them. Vehicle types are not compared here: this
is about following a vehicle, and detection_metrics.py is about naming it.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import lap
import numpy as np

from ml.datasets.records import Box
from ml.datasets.taxonomy import IGNORE
from ml.evaluation.detection_metrics import ON_IGNORED, _area, _array, _shared, overlaps

Array = np.ndarray[Any, np.dtype[Any]]
ALPHAS = np.arange(5, 100, 5) / 100
MATCH = 0.5
TINY = float(np.finfo(float).eps)


@dataclass(frozen=True)
class Frame:
    """One frame: the numbers of labelled and of followed vehicles, and how much they overlap."""

    truth: Array
    found: Array
    overlap: Array  # labelled x followed


def frame_of(truth: Sequence[tuple[int, Box]], found: Sequence[tuple[int, Box]]) -> Frame:
    """Leaves out ignored vehicles, and tracks that lie on one and on nothing else."""
    real = [(n, b) for n, b in truth if b.label != IGNORE]
    ignored = _array([b for _, b in truth if b.label == IGNORE])
    boxes = _array([b for _, b in found])
    match = overlaps(_array([b for _, b in real]), boxes)
    keep = np.ones(len(found), bool)
    if len(ignored) and len(found):
        on = _shared(boxes, ignored).max(axis=1) / np.maximum(_area(boxes), 1e-12)
        best = match.max(axis=0) if len(real) else np.zeros(len(found))
        keep = ~((on >= ON_IGNORED) & (best < MATCH))
    return Frame(
        np.array([n for n, _ in real], int),
        np.array([n for n, _ in found], int)[keep],
        match[:, keep],
    )


def assign(score: Array) -> tuple[Array, Array]:
    """The pairs with the greatest total score. Every row or every column is used."""
    if not score.size:
        return np.zeros(0, int), np.zeros(0, int)
    _, columns, _ = lap.lapjv(-score.astype(float), extend_cost=True)
    rows = np.flatnonzero(np.asarray(columns) >= 0)
    return rows, np.asarray(columns)[rows]


def _numbered(frames: Sequence[Frame]) -> tuple[list[Frame], int, int]:
    """Replace the numbers by 0, 1, 2 and so on."""

    def table(pick: Callable[[Frame], Array]) -> dict[int, int]:
        return {n: i for i, n in enumerate(sorted({int(n) for f in frames for n in pick(f)}))}

    truth, found = table(lambda f: f.truth), table(lambda f: f.found)
    changed = [
        Frame(
            np.array([truth[int(n)] for n in f.truth], int),
            np.array([found[int(n)] for n in f.found], int),
            f.overlap,
        )
        for f in frames
    ]
    return changed, len(truth), len(found)


def _hota(frames: Sequence[Frame], truths: int, founds: int) -> dict[str, float]:
    together = np.zeros((truths, founds))
    truth_count, found_count = np.zeros((truths, 1)), np.zeros((1, founds))
    for f in frames:
        whole = f.overlap.sum(0)[None] + f.overlap.sum(1)[:, None] - f.overlap
        share = np.where(whole > TINY, f.overlap / np.maximum(whole, TINY), 0)
        together[f.truth[:, None], f.found[None]] += share
        truth_count[f.truth] += 1
        found_count[0, f.found] += 1
    alignment = together / np.maximum(truth_count + found_count - together, TINY)

    right = np.zeros(len(ALPHAS))
    matches = np.zeros((len(ALPHAS), truths, founds))
    for f in frames:
        rows, columns = assign(alignment[f.truth[:, None], f.found[None]] * f.overlap)
        for a, alpha in enumerate(ALPHAS):
            ok = f.overlap[rows, columns] >= alpha - TINY
            right[a] += ok.sum()
            matches[a, f.truth[rows[ok]], f.found[columns[ok]]] += 1
    labelled, followed = truth_count.sum(), found_count.sum()
    detection = right / np.maximum(labelled + followed - right, 1)
    share = matches / np.maximum(truth_count + found_count - matches, 1)
    association = (matches * share).sum(axis=(1, 2)) / np.maximum(right, 1)
    return {
        "hota": float(np.sqrt(detection * association).mean()),
        "detection_accuracy": float(detection.mean()),
        "association_accuracy": float(association.mean()),
    }


def _identity(frames: Sequence[Frame], truths: int, founds: int) -> dict[str, float | None]:
    together = np.zeros((truths, founds))
    labelled = followed = 0
    for f in frames:
        rows, columns = np.nonzero(f.overlap >= MATCH)
        together[f.truth[rows], f.found[columns]] += 1
        labelled += len(f.truth)
        followed += len(f.found)
    rows, columns = assign(together)
    same = float(together[rows, columns].sum())
    return {
        "idf1": 2 * same / (labelled + followed) if labelled + followed else None,
        "id_precision": same / followed if followed else None,
        "id_recall": same / labelled if labelled else None,
    }


def _clear(frames: Sequence[Frame], truths: int) -> dict[str, float | int | None]:
    last = np.full(truths, -1)  # the track that last followed each vehicle
    previous = np.full(truths, -1)  # and in the frame before
    pieces = np.zeros(truths)
    right = labelled = followed = switches = 0
    for f in frames:
        labelled += len(f.truth)
        followed += len(f.found)
        if not len(f.truth) or not len(f.found):
            continue  # as in TrackEval, the matches of the frame before stay as they were
        now = np.full(truths, -1)
        # A pair of the frame before is kept as long as it still fits.
        score = (f.found[None] == previous[f.truth[:, None]]) * 1000 + f.overlap
        score[f.overlap < MATCH - TINY] = 0
        rows, columns = assign(score)
        ok = score[rows, columns] > TINY
        vehicles, tracks = f.truth[rows[ok]], f.found[columns[ok]]
        switches += int(((last[vehicles] >= 0) & (last[vehicles] != tracks)).sum())
        last[vehicles] = tracks
        now[vehicles] = tracks
        right += len(vehicles)
        pieces += (previous < 0) & (now >= 0)
        previous = now
    return {
        "identity_switches": switches,
        "broken_tracks": int(np.maximum(pieces - 1, 0).sum()),
        "precision": right / followed if followed else None,
        "recall": right / labelled if labelled else None,
        "mota": (right - (followed - right) - switches) / labelled if labelled else None,
    }


def evaluate(clips: Mapping[str, Sequence[Frame]]) -> dict[str, Any]:
    """Scores of each clip. They are not averaged: a few clips are not a sample of roads."""
    result = {}
    for name, given in clips.items():
        frames, truths, founds = _numbered(given)
        if not truths:
            raise ValueError(f"{name} has no labelled vehicles")
        result[name] = {
            "frames": len(frames),
            "vehicles": truths,
            "tracks": founds,
            **_hota(frames, truths, founds),
            **_identity(frames, truths, founds),
            **_clear(frames, truths),
        }
    return result
