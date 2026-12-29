"""YOLO vehicle detector: stateless between frames, so one instance serves all sessions."""

import os
import threading
from collections.abc import Collection, Mapping
from pathlib import Path
from typing import Any, Literal

import numpy as np
import structlog

from app.core.resources import cpu_limit
from app.vision.interface import DETECTION_FLOOR, Frame, Inference, StageTimes
from app.vision.models import DEFAULT_CLASSES, ClassMappingError, describe, map_classes
from app.vision.types import Detection, VehicleClass
from app.vision.weights import WeightsIntegrityError, WeightsMissingError, verify_weights

# Must be set before ultralytics is imported: no telemetry, no runtime pip installs.
os.environ["YOLO_OFFLINE"] = "true"
os.environ["YOLO_AUTOINSTALL"] = "false"

Device = Literal["auto", "cpu", "cuda"]


class DeviceUnavailableError(RuntimeError):
    pass


def resolve_device(requested: Device) -> str:
    import torch

    if requested == "cpu":
        return "cpu"
    if torch.cuda.is_available():
        return "cuda:0"
    if requested == "cuda":
        raise DeviceUnavailableError("CUDA was requested but this PyTorch build cannot use a GPU")
    return "cpu"


class VehicleDetector:
    """Implements app.vision.interface.Detector. Loading verifies the file and warms up."""

    def __init__(
        self,
        weights: Path,
        sha256: str,
        device: Device = "auto",
        image_size: int = 640,
        classes: Mapping[str, VehicleClass] = DEFAULT_CLASSES,
    ) -> None:
        verify_weights(weights, sha256)
        from ultralytics import YOLO

        self.device = resolve_device(device)
        self.image_size = image_size
        self._model: Any = YOLO(str(weights), task="detect")
        self.details = describe(weights, sha256, map_classes(self._model.names, classes))
        self._vehicle = {c.class_id: c.vehicle_class for c in self.details.classes}
        self._lock = threading.Lock()  # the ultralytics predictor is not thread-safe
        empty = np.zeros((image_size, image_size, 3), dtype=np.uint8)
        self.detect(empty)  # warm up
        if self.device == "cpu" and (threads := cpu_limit()) is not None:
            import torch

            torch.set_num_threads(threads)  # after the first use, because ultralytics resets it
            self.detect(empty)

    def infer(
        self,
        frame: Frame,
        image_size: int | None = None,
        confidence: float = DETECTION_FLOOR,
        classes: Collection[VehicleClass] | None = None,
    ) -> Inference:
        """Detect vehicles in a BGR uint8 frame. image_size overrides the default resolution."""
        if frame.ndim != 3 or frame.shape[2] != 3 or frame.dtype != np.uint8 or not frame.size:
            raise ValueError("Expected a non-empty HxWx3 uint8 BGR frame")
        wanted = [
            i for i, vehicle in self._vehicle.items() if classes is None or vehicle in classes
        ]
        if not wanted:
            raise ValueError("The model detects none of these classes")
        with self._lock:
            result = self._model.predict(
                frame,
                conf=confidence,
                classes=wanted,
                imgsz=image_size or self.image_size,
                device=self.device,
                verbose=False,
                save=False,
            )[0]
        detections = [
            Detection(
                box=(float(r[0]), float(r[1]), float(r[2]), float(r[3])),
                confidence=float(r[4]),
                vehicle_class=self._vehicle[int(r[5])],
                class_id=int(r[5]),
            )
            for r in result.boxes.data.cpu().numpy()
        ]
        # Ultralytics waits for the GPU at each boundary, so these are real on CUDA too.
        speed = result.speed
        return Inference(
            detections,
            StageTimes(
                float(speed["preprocess"]), float(speed["inference"]), float(speed["postprocess"])
            ),
        )

    def detect(self, frame: Frame, image_size: int | None = None) -> list[Detection]:
        return self.infer(frame, image_size).detections


def load_detector(
    weights: Path,
    sha256: str,
    device: Device,
    image_size: int,
    classes: Mapping[str, VehicleClass] = DEFAULT_CLASSES,
) -> VehicleDetector:
    """Load the model. With "auto", a GPU that fails its warm-up falls back to the CPU."""
    try:
        return VehicleDetector(weights, sha256, device, image_size, classes)
    except (WeightsMissingError, WeightsIntegrityError, ClassMappingError):
        raise
    except Exception:
        if device != "auto" or resolve_device("auto") == "cpu":
            raise
        structlog.get_logger().warning("gpu_failed_using_cpu", exc_info=True)
        return VehicleDetector(weights, sha256, "cpu", image_size, classes)


def failure_reason(error: Exception) -> str:
    """A code that is safe to show publicly. The log has the details."""
    reasons: dict[type[Exception], str] = {
        WeightsMissingError: "weights_missing",
        WeightsIntegrityError: "weights_checksum_mismatch",
        ClassMappingError: "class_mapping_invalid",
        DeviceUnavailableError: "device_unavailable",
    }
    return reasons.get(type(error), "load_failed")
