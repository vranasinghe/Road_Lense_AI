"""Notice a moving camera by following still background between frames. No picture is kept after
the session ends, only a small grey copy of one frame while it runs."""

import math
from collections.abc import Iterable
from typing import Any

import cv2
import numpy as np

from app.vision.interface import Frame
from app.vision.types import CameraPose

CHECK_MS = 1000.0
HEIGHT = 240  # rows of the small grey copy
MAX_POINTS = 150
MIN_POINTS = 20  # fewer distinct background points than this prove nothing
MIN_AGREE = 0.5  # part of them that must have moved together
MAX_KEY_SHIFT = 0.08  # picture heights; beyond it a newer frame is followed instead
KEY_AGE_MS = 60_000.0  # light changes slowly, so the followed frame must not grow old
SAME_VIEW = 0.5  # correlation above which it is the same view, only partly hidden
LOST_CHECKS = 2  # a flash can spoil one check
LOST_SHIFT = 1.0  # stands for "a different view": how far it went is unknown

Matrix = np.ndarray[Any, Any]


class CameraWatch:
    """One per session."""

    def __init__(self) -> None:
        self._checked_ms = -math.inf
        self._key: Matrix | None = None  # grey picture whose points are followed
        self._key_still: Matrix | None = None
        self._key_ms = 0.0
        self._points: Matrix | None = None
        self._key_pose = np.eye(3)
        self._pose = np.eye(3)
        self._lost = 0

    def check(
        self,
        frame: Frame,
        captured_ms: float,
        vehicles: Iterable[tuple[float, float, float, float]],
    ) -> CameraPose | None:
        """About once a second, the background's position. Otherwise None."""
        if captured_ms - self._checked_ms < CHECK_MS - 1:
            return None
        self._checked_ms = captured_ms
        height, width = frame.shape[:2]
        scale = HEIGHT / height
        small = cv2.resize(
            frame, (max(round(width * scale), 1), HEIGHT), interpolation=cv2.INTER_AREA
        )
        grey = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        still = np.full(grey.shape, 255, np.uint8)
        for box in vehicles:
            left, top, right, bottom = (round(v * scale) for v in box)
            still[max(top - 4, 0) : max(bottom + 4, 0), max(left - 4, 0) : max(right + 4, 0)] = 0

        if self._key is None:
            self._follow(grey, still)
            return self._result(self._points is not None)
        if self._key.shape != grey.shape:  # the phone was turned, for example
            return self._changed_view(grey, still)

        moved = self._compare(grey, still)
        if moved is None:
            if self._points is None:  # nothing to compare so far, for example at night
                self._follow(grey, still)
            elif self._alike(grey, still) < SAME_VIEW:
                self._lost += 1
                if self._lost >= LOST_CHECKS:
                    return self._changed_view(grey, still)
            return self._result(False)
        self._lost = 0
        self._pose = moved @ self._key_pose
        old = captured_ms - self._key_ms > KEY_AGE_MS
        if old or abs(moved[:2, 2]).max() > MAX_KEY_SHIFT:
            self._follow(grey, still)
        return self._result(True)

    def _alike(self, grey: Matrix, still: Matrix) -> float:
        """Correlation of the two pictures where neither shows a vehicle, 1 for the same view."""
        if self._key is None or self._key_still is None:
            return 1.0
        both = (still > 0) & (self._key_still > 0)
        if both.mean() < 0.1:
            return 1.0  # hidden, so nothing is known
        blurred = (cv2.GaussianBlur(g, (0, 0), 4) for g in (grey, self._key))
        now, before = (b[both].astype(float) for b in blurred)
        spread = now.std() * before.std()
        if spread < 1:
            return 1.0  # a blank picture proves nothing
        return float(((now - now.mean()) * (before - before.mean())).mean() / spread)

    def _compare(self, grey: Matrix, still: Matrix) -> Matrix | None:
        """How the key frame's background moved to here, in picture heights."""
        if self._key is None or self._points is None:
            return None
        found, status, _ = cv2.calcOpticalFlowPyrLK(
            self._key, grey, self._points, np.empty_like(self._points), winSize=(21, 21), maxLevel=4
        )
        before, after = self._points.reshape(-1, 2), found.reshape(-1, 2)
        rows, columns = grey.shape
        inside = (
            (after[:, 0] >= 0)
            & (after[:, 1] >= 0)
            & (after[:, 0] <= columns - 1)
            & (after[:, 1] <= rows - 1)
        )
        good = (status.ravel() == 1) & inside
        # A vehicle now covers these, so they were followed to something that is not background.
        at = after[good].astype(int)
        good[np.flatnonzero(good)[still[at[:, 1], at[:, 0]] == 0]] = False
        if good.sum() < MIN_POINTS:
            return None
        before, after = before[good] / rows, after[good] / rows
        matrix, agree = cv2.estimateAffinePartial2D(
            before, after, method=cv2.RANSAC, ransacReprojThreshold=1.5 / rows
        )
        if matrix is None or agree is None or agree.mean() < MIN_AGREE:
            return None
        return np.vstack([matrix, (0.0, 0.0, 1.0)])

    def _changed_view(self, grey: Matrix, still: Matrix) -> CameraPose:
        away = np.eye(3)
        away[0, 2] = LOST_SHIFT
        self._pose = away @ self._pose
        self._follow(grey, still)
        return self._result(True)

    def _follow(self, grey: Matrix, still: Matrix) -> None:
        self._key, self._key_still, self._points = grey, still, _corners(grey, still)
        self._key_pose, self._key_ms, self._lost = self._pose, self._checked_ms, 0

    def _result(self, known: bool) -> CameraPose:
        a, b, c, d, e, f = (float(v) for v in self._pose[:2].ravel())
        return CameraPose((a, b, c, d, e, f), known)


def _corners(grey: Matrix, still: Matrix) -> Matrix | None:
    points = cv2.goodFeaturesToTrack(grey, MAX_POINTS, 0.02, 8, mask=still)
    return points if points is not None and len(points) >= MIN_POINTS else None
