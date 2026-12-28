"""What the rest of the app may rely on from a detector. A replacement model implements this."""

from collections.abc import Collection
from dataclasses import dataclass
from typing import Protocol

import numpy as np
from numpy.typing import NDArray

from app.vision.types import Detection, VehicleClass

Frame = NDArray[np.uint8]

# ByteTrack's second association stage uses boxes down to 0.1. Filtering higher here would
# silently disable it; apply stricter display thresholds after tracking instead.
DETECTION_FLOOR = 0.1


@dataclass(frozen=True, slots=True)
class MappedClass:
    class_id: int  # the model's own index
    model_class: str  # the model's own name
    vehicle_class: VehicleClass


@dataclass(frozen=True, slots=True)
class ModelDetails:
    """Provenance is None when the weights are not in the record of known models."""

    name: str
    version: str
    sha256: str
    source_url: str | None
    training_dataset: str | None
    license: str | None
    classes: tuple[MappedClass, ...]


@dataclass(frozen=True, slots=True)
class StageTimes:
    """Milliseconds. Preprocess: resize and convert. Postprocess: filter and scale boxes back."""

    preprocess: float
    inference: float
    postprocess: float


@dataclass(frozen=True, slots=True)
class Inference:
    detections: list[Detection]
    times: StageTimes


class Detector(Protocol):
    @property
    def device(self) -> str: ...

    @property
    def details(self) -> ModelDetails: ...

    def infer(
        self,
        frame: Frame,
        image_size: int | None = None,
        confidence: float = DETECTION_FLOOR,
        classes: Collection[VehicleClass] | None = None,
    ) -> Inference:
        """Boxes are in pixels of the frame that was passed in, whatever size the model used."""
        ...

    def detect(self, frame: Frame, image_size: int | None = None) -> list[Detection]:
        """Everything the tracker needs: all mapped classes, down to the detection floor."""
        ...
