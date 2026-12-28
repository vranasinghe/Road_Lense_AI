"""Framework-independent vision data types."""

from dataclasses import dataclass
from enum import StrEnum

# Longer than this between frames, and what happened in between was not observed.
MAX_GAP_MS = 2000.0


class VehicleClass(StrEnum):
    BICYCLE = "bicycle"
    CAR = "car"
    MOTORCYCLE = "motorcycle"
    BUS = "bus"
    TRUCK = "truck"


# COCO class index -> vehicle class. Other COCO classes are discarded.
COCO_VEHICLES: dict[int, VehicleClass] = {
    1: VehicleClass.BICYCLE,
    2: VehicleClass.CAR,
    3: VehicleClass.MOTORCYCLE,
    5: VehicleClass.BUS,
    7: VehicleClass.TRUCK,
}


@dataclass(frozen=True, slots=True)
class Detection:
    """Box in source-image pixels: left, top, right, bottom."""

    box: tuple[float, float, float, float]
    confidence: float
    vehicle_class: VehicleClass


@dataclass(frozen=True, slots=True)
class TrackedVehicle:
    track_id: int  # unique only within one tracking session
    detection: Detection
