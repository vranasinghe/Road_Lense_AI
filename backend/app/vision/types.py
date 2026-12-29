"""Framework-independent vision data types."""

from dataclasses import dataclass
from enum import StrEnum

# Longer than this between frames, and what happened in between was not observed.
MAX_GAP_MS = 2000.0


# How the background has moved since a session began: a 2x3 affine transform, in picture heights.
Transform = tuple[float, float, float, float, float, float]


@dataclass(frozen=True, slots=True)
class CameraPose:
    transform: Transform
    known: bool  # False when there was too little background to compare


class VehicleClass(StrEnum):
    BICYCLE = "bicycle"
    CAR = "car"
    MOTORCYCLE = "motorcycle"
    BUS = "bus"
    TRUCK = "truck"
    # Only models trained for them report these two; COCO has neither.
    THREE_WHEELER = "three_wheeler"
    VAN = "van"


@dataclass(frozen=True, slots=True)
class Detection:
    """Box in source-image pixels: left, top, right, bottom."""

    box: tuple[float, float, float, float]
    confidence: float
    vehicle_class: VehicleClass
    class_id: int | None = None  # the model's own index; None once tracked


@dataclass(frozen=True, slots=True)
class TrackedVehicle:
    track_id: int  # unique only within one tracking session
    detection: Detection  # as the model gave it, for showing
    # The tracker's smoothed estimate, for counting. It shakes less, but its shape adapts slowly.
    path_box: tuple[float, float, float, float]
