"""Record of models whose origin was checked, and the mapping from model classes to vehicles."""

import json
from collections.abc import Mapping
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from app.vision.interface import MappedClass, ModelDetails
from app.vision.types import VehicleClass


class ClassMappingError(ValueError):
    pass


class Evaluation(BaseModel):
    """A measured result. Scores of other people's evaluations are never put here."""

    model_config = ConfigDict(frozen=True, extra="forbid", from_attributes=True)
    dataset: str
    date: str
    pictures: int = Field(gt=0)
    places: int = Field(gt=0)
    vehicles: int = Field(gt=0)
    classes: tuple[VehicleClass, ...] = Field(description="The classes that were scored")
    map50: float = Field(ge=0, le=1)
    map50_95: float = Field(ge=0, le=1)
    precision: float = Field(ge=0, le=1)
    recall: float = Field(ge=0, le=1)
    confidence: float = Field(description="Threshold for precision and recall")
    limits: str = Field(description="What the result does not show")
    report: str


class ModelRecord(BaseModel):
    """The checksum is of the published file, and is checked before every load."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    name: str
    version: str = Field(pattern=r"^[a-z0-9][a-z0-9.-]{2,63}$")
    file: str = Field(pattern=r"^[A-Za-z0-9._-]+\.pt$")
    url: str | None  # None when the file is not published
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    training_dataset: str
    license: str
    approved: bool
    classes: dict[str, VehicleClass] = Field(min_length=1)
    evaluation: Evaluation | None


def read_records(path: Path) -> dict[str, ModelRecord]:
    entries = json.loads(path.read_text(encoding="utf-8"))["models"]
    records = [ModelRecord.model_validate(entry) for entry in entries]
    if len({r.version for r in records}) != len(records):
        raise ValueError("Two models have the same version")
    if len({r.sha256 for r in records}) != len(records):
        raise ValueError("Two models have the same checksum")
    if not records[0].approved:
        raise ValueError("The baseline must be approved")
    return {r.version: r for r in records}


RECORDS_FILE = Path(__file__).with_name("models.json")
RECORDS = read_records(RECORDS_FILE)
# The dataset and licence match the metadata stored inside the checkpoint. The checksum is of the
# file published by GitHub for the ultralytics/assets release.
BASELINE = next(iter(RECORDS.values()))
DEFAULT_CLASSES = BASELINE.classes


def map_classes(
    names: Mapping[int, str], wanted: Mapping[str, VehicleClass]
) -> tuple[MappedClass, ...]:
    """Match by name, so a mapping can never point at a class that the loaded model lacks."""
    if not wanted:
        raise ClassMappingError("Map at least one class")
    if missing := sorted(set(wanted) - set(names.values())):
        raise ClassMappingError(f"The model has no class named {', '.join(missing)}")
    for name, vehicle in wanted.items():
        if name in tuple(VehicleClass) and vehicle != name:
            raise ClassMappingError(f"The model's {name} cannot be reported as a {vehicle}")
    return tuple(MappedClass(i, name, wanted[name]) for i, name in names.items() if name in wanted)


def describe(weights: Path, sha256: str, classes: tuple[MappedClass, ...]) -> ModelDetails:
    record = next((r for r in RECORDS.values() if r.sha256 == sha256), None)
    return ModelDetails(
        name=record.name if record else weights.stem,
        version=record.version if record else f"{weights.stem}-{sha256[:12]}",
        sha256=sha256,
        source_url=record.url if record else None,
        training_dataset=record.training_dataset if record else None,
        license=record.license if record else None,
        classes=classes,
    )


def evaluation_of(sha256: str) -> Evaluation | None:
    return next((r.evaluation for r in RECORDS.values() if r.sha256 == sha256), None)
