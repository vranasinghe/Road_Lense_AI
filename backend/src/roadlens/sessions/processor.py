"""Turn one packet into tracked vehicles, off the event loop."""

import asyncio
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Protocol

from roadlens.sessions.frames import FramePacket, decode_jpeg
from roadlens.vision.detector import Frame
from roadlens.vision.tracker import SessionTracker
from roadlens.vision.types import Detection, TrackedVehicle


class Detector(Protocol):
    @property
    def device(self) -> str: ...

    def detect(self, frame: Frame, image_size: int | None = None) -> list[Detection]: ...


@dataclass(frozen=True, slots=True)
class ProcessedFrame:
    vehicles: list[TrackedVehicle]
    width: int
    height: int
    inference_ms: float


class FrameProcessor:
    """One inference thread, so sessions take turns in arrival order.

    Each session has at most one frame here, so the queue cannot exceed the session limit.
    """

    def __init__(self, detector: Detector) -> None:
        self.device = detector.device
        self._detector = detector
        self._inference = ThreadPoolExecutor(max_workers=1, thread_name_prefix="inference")

    async def process(
        self, packet: FramePacket, tracker: SessionTracker, image_size: int
    ) -> ProcessedFrame:
        frame = await asyncio.to_thread(decode_jpeg, packet)
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            self._inference, self._infer, frame, packet.captured_ms, tracker, image_size
        )

    def _infer(
        self, frame: Frame, captured_ms: float, tracker: SessionTracker, image_size: int
    ) -> ProcessedFrame:
        started = time.perf_counter()
        detections = self._detector.detect(frame, image_size)
        inference_ms = (time.perf_counter() - started) * 1e3
        height, width = frame.shape[:2]
        vehicles = tracker.update(detections, (height, width), captured_ms)
        return ProcessedFrame(vehicles, width, height, inference_ms)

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
