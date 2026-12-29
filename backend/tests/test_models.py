"""Class mapping and model provenance. No model is loaded."""

from pathlib import Path

import pytest
from conftest import COCO_NAMES
from pydantic import ValidationError

from app.core.config import Settings
from app.vision.models import BASELINE, DEFAULT_CLASSES, ClassMappingError, describe, map_classes
from app.vision.types import VehicleClass


def test_default_mapping_uses_the_models_own_numbers():
    assert [(c.class_id, c.vehicle_class) for c in map_classes(COCO_NAMES, DEFAULT_CLASSES)] == [
        (1, "bicycle"),
        (2, "car"),
        (3, "motorcycle"),
        (5, "bus"),
        (7, "truck"),
    ]


def test_mapping_can_be_narrowed_from_the_environment(monkeypatch):
    monkeypatch.setenv("ROADLENS_VEHICLE_CLASSES", '{"car": "car", "bus": "bus"}')
    mapped = map_classes(COCO_NAMES, Settings().vehicle_classes)
    assert [c.vehicle_class for c in mapped] == ["car", "bus"]


def test_another_models_names_can_be_mapped():
    names = {0: "motorbike", 1: "car"}
    [motorbike, _] = map_classes(
        names, {"motorbike": VehicleClass.MOTORCYCLE, "car": VehicleClass.CAR}
    )
    assert (motorbike.model_class, motorbike.vehicle_class) == ("motorbike", "motorcycle")


@pytest.mark.parametrize("name", ["three-wheeler", "van"])
def test_a_class_the_model_lacks_is_refused(name):
    with pytest.raises(ClassMappingError, match=name):
        map_classes(COCO_NAMES, {name: VehicleClass.CAR})


@pytest.mark.parametrize("label", ["three-wheeler", "three_wheeler", "van"])
def test_a_generic_class_cannot_be_relabelled_as_something_finer(label, monkeypatch):
    monkeypatch.setenv("ROADLENS_VEHICLE_CLASSES", f'{{"car": "{label}"}}')
    if label not in tuple(VehicleClass):
        with pytest.raises(ValidationError):
            Settings()
        return
    with pytest.raises(ClassMappingError, match="cannot be reported"):
        map_classes(COCO_NAMES, Settings().vehicle_classes)


@pytest.mark.parametrize("wanted", [{}, {"truck": VehicleClass.CAR}])
def test_empty_or_contradictory_mappings_are_refused(wanted):
    with pytest.raises(ClassMappingError):
        map_classes(COCO_NAMES, wanted)


def test_provenance_is_only_given_for_a_recorded_checksum():
    known = describe(Path("yolo26n.pt"), BASELINE.sha256, ())
    assert (known.version, known.license) == ("yolo26n-v8.4.0", "AGPL-3.0")
    assert known.source_url == BASELINE.url and "COCO" in known.training_dataset
    other = describe(Path("mine.pt"), "ab" * 32, ())
    assert other.version == "mine-abababababab"
    assert (other.source_url, other.training_dataset, other.license) == (None, None, None)
