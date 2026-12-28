"""YOLO vehicle detector: stateless between frames, so one instance serves all sessions."""

import os
import threading
from pathlib import Path
from typing import Any, Literal

import numpy as np
import structlog
from numpy.typing import NDArray

from roadlens.vision.types import COCO_VEHICLES, Detection
from roadlens.vision.weights import WeightsIntegrityError, WeightsMissingError, verify_weights

# Must be set before ultralytics is imported: no telemetry, no runtime pip installs.
os.environ["YOLO_OFFLINE"] = "true"
os.environ["YOLO_AUTOINSTALL"] = "false"

# ByteTrack's second association stage uses boxes down to 0.1. Filtering higher here would
# silently disable it; apply stricter display thresholds after tracking instead.
DETECTION_FLOOR = 0.1

Frame = NDArray[np.uint8]


def resolve_device(requested: Literal["auto", "cpu", "cuda"]) -> str:
    import torch

    if requested == "cpu":
        return "cpu"
    if torch.cuda.is_available():
        return "cuda:0"
    if requested == "cuda":
        raise RuntimeError("CUDA was requested but this PyTorch build cannot use a GPU")
    return "cpu"


class VehicleDetector:
    def __init__(
        self,
        weights: Path,
        sha256: str,
        device: Literal["auto", "cpu", "cuda"] = "auto",
        image_size: int = 640,
    ) -> None:
        verify_weights(weights, sha256)
        from ultralytics import YOLO

        self.device = resolve_device(device)
        self.image_size = image_size
        self._model: Any = YOLO(str(weights), task="detect")
        self._lock = threading.Lock()  # the ultralytics predictor is not thread-safe
        self.detect(np.zeros((image_size, image_size, 3), dtype=np.uint8))  # warm up

    def detect(self, frame: Frame, image_size: int | None = None) -> list[Detection]:
        """Detect vehicles in a BGR uint8 frame. image_size overrides the default resolution."""
        if frame.ndim != 3 or frame.shape[2] != 3 or frame.dtype != np.uint8 or not frame.size:
            raise ValueError("Expected a non-empty HxWx3 uint8 BGR frame")
        with self._lock:
            result = self._model.predict(
                frame,
                conf=DETECTION_FLOOR,
                classes=list(COCO_VEHICLES),
                imgsz=image_size or self.image_size,
                device=self.device,
                verbose=False,
                save=False,
            )[0]
        rows = result.boxes.data.cpu().numpy()
        return [
            Detection(
                box=(float(r[0]), float(r[1]), float(r[2]), float(r[3])),
                confidence=float(r[4]),
                vehicle_class=COCO_VEHICLES[int(r[5])],
            )
            for r in rows
        ]


def load_detector(
    weights: Path, sha256: str, device: Literal["auto", "cpu", "cuda"], image_size: int
) -> VehicleDetector:
    """Load the model. With "auto", a GPU that fails its warm-up falls back to the CPU."""
    try:
        return VehicleDetector(weights, sha256, device, image_size)
    except (WeightsMissingError, WeightsIntegrityError):
        raise
    except Exception:
        if device != "auto" or resolve_device("auto") == "cpu":
            raise
        structlog.get_logger().warning("gpu_failed_using_cpu", exc_info=True)
        return VehicleDetector(weights, sha256, "cpu", image_size)
