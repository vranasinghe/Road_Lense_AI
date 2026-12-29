"""Whether the figures can be trusted. Each problem has a code; blocking ones withhold results.

It cannot notice a vehicle that the model never sees at all.
"""

import math
from collections import deque
from collections.abc import Sequence
from enum import StrEnum

from app.vision.types import MAX_GAP_MS, CameraPose, Transform

WINDOW_MS = 10_000.0
MIN_SPAN_MS = 2000.0
MIN_FRAMES = 10
LOW_FPS = 9.5  # counts lose many vehicles below 10, see docs/COUNTING.md
BLOCKING_FPS = 4.0
FAILED_SHARE, BLOCKING_FAILED_SHARE = 0.1, 0.5
MIN_FAILED = 3  # one bad frame at the start is not a pattern
MISSED_SHARE = 0.25
MIN_SIGHTINGS = 20
CAMERA_DRIFT = 0.03  # picture heights since the setup was saved: lines no longer fit exactly
CAMERA_SHIFT = 0.15  # ... and regions no longer show the same road
CAMERA_STEP = 0.02  # picture heights per second; more makes stopped vehicles seem to move
CAMERA_SETTLE_MS = 5000.0


class Issue(StrEnum):
    DETECTION_FAILING = "detection_failing"
    INSUFFICIENT_FRAMES = "insufficient_frames"
    VERY_LOW_FPS = "very_low_fps"
    CAMERA_MOVING = "camera_moving"
    CAMERA_MOVED = "camera_moved"
    CAMERA_DRIFTED = "camera_drifted"
    LOW_FPS = "low_fps"
    SOME_DETECTIONS_FAILED = "some_detections_failed"
    UNSTABLE_DETECTIONS = "unstable_detections"
    CAMERA_UNCHECKED = "camera_unchecked"
    NOT_CALIBRATED = "not_calibrated"
    NO_REGION = "no_region"


# In order of importance. The first one present is the reason given for a withheld result.
BLOCKING = (
    Issue.DETECTION_FAILING,
    Issue.INSUFFICIENT_FRAMES,
    Issue.VERY_LOW_FPS,
    Issue.CAMERA_MOVING,
    Issue.CAMERA_MOVED,
)
# A speed also needs the measuring lines to be exactly where they were drawn.
SPEED_BLOCKING = (*BLOCKING, Issue.CAMERA_DRIFTED, Issue.CAMERA_UNCHECKED)


class QualityMonitor:
    def __init__(self) -> None:
        self._frames: deque[tuple[float, int, int]] = deque()  # time, seen, missed
        self._failed: deque[float] = deque()
        self._reference: Transform | None = None
        self._pose: tuple[float, CameraPose] | None = None
        self._moving_until = -math.inf
        self._aspect = 1.0
        self.camera_shift: float | None = None

    def update(
        self, now: float, seen: int, missed: int, aspect: float, pose: CameraPose | None
    ) -> None:
        if self._frames and now - self._frames[-1][0] > MAX_GAP_MS:
            self._frames.clear()
        self._frames.append((now, seen, missed))
        self._trim(now)
        self._aspect = aspect
        if pose is not None:
            self._check_camera(now, pose)

    def failed(self, now: float) -> None:
        """A frame that could not be analysed."""
        self._failed.append(now)
        self._trim(now)

    @property
    def fps(self) -> float | None:
        if len(self._frames) < 2:
            return None
        span = self._frames[-1][0] - self._frames[0][0]
        return (len(self._frames) - 1) * 1000 / span if span >= MIN_SPAN_MS else None

    @property
    def missed_share(self) -> float | None:
        seen, missed = sum(f[1] for f in self._frames), sum(f[2] for f in self._frames)
        return missed / (seen + missed) if seen + missed >= MIN_SIGHTINGS else None

    @property
    def failed_share(self) -> float:
        total = len(self._frames) + len(self._failed)
        return len(self._failed) / total if total else 0.0

    def issues(self) -> list[Issue]:
        found = []
        fps, missed = self.fps, self.missed_share
        if len(self._failed) >= MIN_FAILED and self.failed_share >= FAILED_SHARE:
            most = self.failed_share >= BLOCKING_FAILED_SHARE
            found.append(Issue.DETECTION_FAILING if most else Issue.SOME_DETECTIONS_FAILED)
        if fps is None or (fps >= BLOCKING_FPS and len(self._frames) < MIN_FRAMES):
            found.append(Issue.INSUFFICIENT_FRAMES)
        elif fps < BLOCKING_FPS:
            found.append(Issue.VERY_LOW_FPS)
        elif fps < LOW_FPS:
            found.append(Issue.LOW_FPS)
        if missed is not None and missed >= MISSED_SHARE:
            found.append(Issue.UNSTABLE_DETECTIONS)
        if self._pose is None or not self._pose[1].known:
            found.append(Issue.CAMERA_UNCHECKED)
        if self._frames and self._frames[-1][0] < self._moving_until:
            found.append(Issue.CAMERA_MOVING)
        if self.camera_shift is not None and self.camera_shift > CAMERA_DRIFT:
            moved = self.camera_shift > CAMERA_SHIFT
            found.append(Issue.CAMERA_MOVED if moved else Issue.CAMERA_DRIFTED)
        return found

    def _check_camera(self, now: float, pose: CameraPose) -> None:
        last, self._pose = self._pose, (now, pose)
        if self._reference is None:
            self._reference = pose.transform
        self.camera_shift = shift(self._reference, pose.transform, self._aspect)
        if last is None or now <= last[0]:
            return
        step = shift(last[1].transform, pose.transform, self._aspect)
        if step * 1000 / (now - last[0]) > CAMERA_STEP:
            self._moving_until = now + CAMERA_SETTLE_MS

    def _trim(self, now: float) -> None:
        while self._frames and now - self._frames[0][0] > WINDOW_MS:
            self._frames.popleft()
        while self._failed and now - self._failed[0] > WINDOW_MS:
            self._failed.popleft()


def first_blocking(issues: Sequence[Issue], blocking: Sequence[Issue] = BLOCKING) -> Issue | None:
    return next((issue for issue in blocking if issue in issues), None)


def shift(before: Transform, after: Transform, aspect: float) -> float:
    """How far the picture's quarter points moved from one pose to the other, at most."""
    return max(
        math.hypot(
            _apply(after, x * aspect, y)[0] - _apply(before, x * aspect, y)[0],
            _apply(after, x * aspect, y)[1] - _apply(before, x * aspect, y)[1],
        )
        for x in (0.25, 0.75)
        for y in (0.25, 0.75)
    )


def _apply(m: Transform, x: float, y: float) -> tuple[float, float]:
    return m[0] * x + m[1] * y + m[2], m[3] * x + m[4] * y + m[5]
