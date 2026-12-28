"""Per-session ByteTrack.

model.track(persist=True) keeps tracker state on the shared model, which would mix vehicles
from different users. Each session therefore owns one SessionTracker.
"""

from types import SimpleNamespace
from typing import Any

import numpy as np

import app.vision.detector  # noqa: F401  (sets ultralytics environment before import)
from app.vision.types import MAX_GAP_MS, Detection, TrackedVehicle, VehicleClass

_CLASSES = tuple(VehicleClass)  # ByteTrack needs numbers; these never leave this file

# Ultralytics 8.4 bytetrack.yaml defaults; not yet tuned on traffic footage.
_BYTETRACK_DEFAULTS = {
    "track_high_thresh": 0.25,
    "track_low_thresh": 0.1,
    "new_track_thresh": 0.25,
    "track_buffer": 30,
    "match_thresh": 0.8,
    "fuse_score": True,
}


# ByteTrack counts its memory in frames, but live frame rates vary, so it is set from real time.
LOST_TRACK_MS = 1000.0
MIN_LOST_FRAMES, MAX_LOST_FRAMES = 3, 60


class SessionTracker:
    def __init__(self) -> None:
        self._last_ms: float | None = None
        self._frame_size: tuple[int, int] | None = None
        self._interval_ms: float | None = None
        from ultralytics.trackers.byte_tracker import BYTETracker

        self._tracker: Any = BYTETracker(SimpleNamespace(**_BYTETRACK_DEFAULTS))

    def update(
        self,
        detections: list[Detection],
        frame_size: tuple[int, int],
        captured_ms: float | None = None,
    ) -> list[TrackedVehicle]:
        """Advance one frame. Call for every processed frame, including empty ones.

        frame_size is (height, width). captured_ms must increase; without it, tracks are kept for
        a fixed 30 frames.
        """
        if self._frame_size not in (None, frame_size):
            self._drop_tracks()  # positions in the old picture mean nothing in the new one
        self._frame_size = frame_size
        if captured_ms is not None:
            self._advance_clock(captured_ms)
        from ultralytics.engine.results import Boxes

        data = np.array(
            [(*d.box, d.confidence, _CLASSES.index(d.vehicle_class)) for d in detections],
            dtype=np.float32,
        ).reshape(-1, 6)
        rows = self._tracker.update(Boxes(data, frame_size))
        return [
            TrackedVehicle(
                track_id=int(r[4]),
                detection=Detection(
                    box=(float(r[0]), float(r[1]), float(r[2]), float(r[3])),
                    confidence=float(r[5]),
                    vehicle_class=_CLASSES[int(r[6])],
                ),
            )
            for r in rows
        ]

    def _drop_tracks(self) -> None:
        """Keep the ID sequence, so an ID is never given to a second vehicle."""
        self._tracker.tracked_stracks = []
        self._tracker.lost_stracks = []

    def _advance_clock(self, captured_ms: float) -> None:
        last, self._last_ms = self._last_ms, captured_ms
        if last is None:
            return
        gap = captured_ms - last
        if gap > MAX_GAP_MS:  # vehicles have moved too far to match
            self._drop_tracks()
            return
        previous = self._interval_ms
        self._interval_ms = gap if previous is None else 0.9 * previous + 0.1 * gap
        frames = round(LOST_TRACK_MS / max(self._interval_ms, 1.0))
        self._tracker.max_frames_lost = min(max(frames, MIN_LOST_FRAMES), MAX_LOST_FRAMES)
