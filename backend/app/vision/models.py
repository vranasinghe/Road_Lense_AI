"""Record of models whose origin was checked, and the mapping from model classes to vehicles."""

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from app.vision.interface import MappedClass, ModelDetails
from app.vision.types import VehicleClass


class ClassMappingError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class ModelRecord:
    name: str
    release: str
    url: str
    sha256: str
    training_dataset: str
    license: str


# The dataset and licence match the metadata stored inside the checkpoint. SHA-256 is of the file
# published by GitHub for the ultralytics/assets release.
YOLO26N = ModelRecord(
    name="yolo26n",
    release="v8.4.0",
    url="https://github.com/ultralytics/assets/releases/download/v8.4.0/yolo26n.pt",
    sha256="9b09cc8bf347f0fc8a5f7657480587f25db09b34bf33b0652110fb03a8ad4fef",
    training_dataset="COCO (80 classes)",
    license="AGPL-3.0",
)
KNOWN_MODELS = {YOLO26N.sha256: YOLO26N}

# Model class name -> vehicle class.
DEFAULT_CLASSES: dict[str, VehicleClass] = {c.value: c for c in VehicleClass}


def map_classes(
    names: Mapping[int, str], wanted: Mapping[str, VehicleClass]
) -> tuple[MappedClass, ...]:
    """Match by name, so a mapping can never point at a class that the loaded model lacks."""
    if not wanted:
        raise ClassMappingError("Map at least one class")
    if missing := sorted(set(wanted) - set(names.values())):
        raise ClassMappingError(f"The model has no class named {', '.join(missing)}")
    for name, vehicle in wanted.items():
        if name in DEFAULT_CLASSES and vehicle != name:
            raise ClassMappingError(f"The model's {name} cannot be reported as a {vehicle}")
    return tuple(MappedClass(i, name, wanted[name]) for i, name in names.items() if name in wanted)


def describe(weights: Path, sha256: str, classes: tuple[MappedClass, ...]) -> ModelDetails:
    record = KNOWN_MODELS.get(sha256)
    return ModelDetails(
        name=record.name if record else weights.stem,
        version=f"{record.name}-{record.release}" if record else f"{weights.stem}-{sha256[:12]}",
        sha256=sha256,
        source_url=record.url if record else None,
        training_dataset=record.training_dataset if record else None,
        license=record.license if record else None,
        classes=classes,
    )
