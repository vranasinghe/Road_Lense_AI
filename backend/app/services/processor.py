"""Turn one packet into tracked vehicles, off the event loop."""

import asyncio
import math
import time
from collections.abc import Callable, Collection
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import partial

from app.services.frames import FramePacket, decode_jpeg
from app.tracking.tracker import SessionTracker
from app.vision.interface import Detector, Frame, Inference
from app.vision.stability import CameraWatch
from app.vision.types import CameraPose, TrackedVehicle, VehicleClass


@dataclass(frozen=True, slots=True)
class ProcessedFrame:
    vehicles: list[TrackedVehicle]
    width: int
    height: int
    inference_ms: float
    pose: CameraPose | None = None  # only on frames where the background was checked


class FrameProcessor:
    """One inference thread, so sessions take turns in arrival order.

    Each session has at most one frame here, so the queue cannot exceed the session limit.
    """

    def __init__(
        self, detector: Detector, measured: Callable[[float], object] = lambda _: None
    ) -> None:
        self.device = detector.device
        self.details = detector.details
        self._detector = detector
        self._measured = measured  # told the milliseconds of every inference
        self._last_live = -math.inf
        self._inference = ThreadPoolExecutor(max_workers=1, thread_name_prefix="inference")

    async def process(
        self,
        packet: FramePacket,
        tracker: SessionTracker,
        image_size: int,
        camera: CameraWatch | None = None,
    ) -> ProcessedFrame:
        self._last_live = time.monotonic()
        frame = await asyncio.to_thread(decode_jpeg, packet)
        return await self.process_frame(frame, packet.captured_ms, tracker, image_size, camera)

    async def process_frame(
        self,
        frame: Frame,
        captured_ms: float,
        tracker: SessionTracker,
        image_size: int,
        camera: CameraWatch | None = None,
    ) -> ProcessedFrame:
        """The one path for live and uploaded video."""
        return await asyncio.get_running_loop().run_in_executor(
            self._inference, self._infer, frame, captured_ms, tracker, image_size, camera
        )

    @property
    def live_now(self) -> bool:
        """Whether a camera frame arrived in the last second."""
        return time.monotonic() - self._last_live < 1

    async def detect_image(
        self,
        frame: Frame,
        image_size: int,
        confidence: float,
        classes: Collection[VehicleClass] | None,
    ) -> Inference:
        """One still image, without tracking. It takes its turn behind live frames."""
        return await asyncio.get_running_loop().run_in_executor(
            self._inference,
            partial(self._detector.infer, frame, image_size, confidence, classes),
        )

    def _infer(
        self,
        frame: Frame,
        captured_ms: float,
        tracker: SessionTracker,
        image_size: int,
        camera: CameraWatch | None,
    ) -> ProcessedFrame:
        started = time.perf_counter()
        detections = self._detector.detect(frame, image_size)
        inference_ms = (time.perf_counter() - started) * 1e3
        self._measured(inference_ms)
        height, width = frame.shape[:2]
        vehicles = tracker.update(detections, (height, width), captured_ms)
        pose = None
        if camera is not None:
            pose = camera.check(frame, captured_ms, [d.box for d in detections])
        return ProcessedFrame(vehicles, width, height, inference_ms, pose)

    def close(self) -> None:
        self._inference.shutdown(wait=True, cancel_futures=True)


def normalise_box(
    box: tuple[float, float, float, float], width: int, height: int
) -> tuple[float, float, float, float] | None:
    """Pixels to 0..1, clipped to the frame. None when nothing visible remains.

    Tracked boxes are motion-smoothed, so they can extend slightly outside the frame.
    """
    left, right = (min(max(x / width, 0.0), 1.0) for x in (box[0], box[2]))
    top, bottom = (min(max(y / height, 0.0), 1.0) for y in (box[1], box[3]))
    if right <= left or bottom <= top:
        return None
    return (round(left, 5), round(top, 5), round(right, 5), round(bottom, 5))
