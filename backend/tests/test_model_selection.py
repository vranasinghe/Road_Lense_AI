"""Choosing a model version, refusing unapproved ones, and going back to the baseline."""

import hashlib
import json

import pytest
from conftest import FakeDetector
from fastapi.testclient import TestClient
from pydantic import ValidationError

import app.api.app as server
from app.api import create_app
from app.core import config
from app.core.config import Settings
from app.vision import models
from app.vision.models import BASELINE, RECORDS, Evaluation, ModelRecord, read_records
from app.vision.types import VehicleClass

SCORES = Evaluation(
    dataset="invented test data",
    date="2026-12-29",
    pictures=10,
    places=5,
    vehicles=99,
    classes=("car", "van"),
    map50=0.5,
    map50_95=0.3,
    precision=0.6,
    recall=0.4,
    confidence=0.25,
    limits="not real",
    report="none",
)


@pytest.fixture
def custom(monkeypatch, tmp_path):
    """Records a second version whose file exists but is not a model."""
    (tmp_path / "custom.pt").write_bytes(b"not a model")
    record = ModelRecord(
        name="custom",
        version="custom-1.0",
        file="custom.pt",
        url=None,
        sha256=hashlib.sha256(b"not a model").hexdigest(),
        training_dataset="invented",
        license="AGPL-3.0",
        approved=True,
        classes={"car": "car", "van": "van"},
        evaluation=SCORES,
    )
    monkeypatch.setitem(RECORDS, record.version, record)
    monkeypatch.setattr(config, "MODELS", tmp_path)
    return record


def loader(broken=()):
    """Stands in for load_detector; versions whose checksum is in broken fail to load."""

    def load(path, sha256, device, size, classes):
        if sha256 in broken:
            raise RuntimeError("bad file")
        detector = FakeDetector()
        mapped = models.map_classes(dict(enumerate(classes)), classes)
        detector.details = models.describe(path, sha256, mapped)
        return detector

    return load


def test_the_baseline_is_the_default():
    settings = Settings()
    assert settings.model == BASELINE.version == "yolo26n-v8.4.0"
    assert settings.weights_sha256 == BASELINE.sha256
    assert settings.weights_path.name == "yolo26n.pt"
    assert settings.baseline() is None


def test_choosing_a_version_takes_its_file_checksum_and_classes(custom, monkeypatch, tmp_path):
    monkeypatch.setenv("ROADLENS_MODEL", "custom-1.0")
    settings = Settings()
    assert settings.weights_path == tmp_path / "custom.pt"
    assert settings.weights_sha256 == custom.sha256
    assert settings.vehicle_classes == {"car": VehicleClass.CAR, "van": VehicleClass.VAN}


def test_an_unknown_version_is_refused():
    with pytest.raises(ValidationError, match=r"unknown model .* choose from yolo26n-v8.4.0"):
        Settings(model="yolo99")


def test_an_unapproved_version_needs_an_explicit_override(custom, monkeypatch):
    monkeypatch.setitem(RECORDS, "custom-1.0", custom.model_copy(update={"approved": False}))
    with pytest.raises(ValidationError, match="not approved"):
        Settings(model="custom-1.0")
    assert Settings(model="custom-1.0", allow_unapproved_model=True).model == "custom-1.0"


def test_the_chosen_version_runs_and_its_measured_result_is_public(custom, monkeypatch):
    monkeypatch.setattr(server, "load_detector", loader())
    with TestClient(create_app(Settings(model="custom-1.0"))) as client:
        ready, model = client.get("/health/ready").json(), client.get("/api/v1/model").json()
    assert (ready["model_version"], ready["unavailable_model"]) == ("custom-1.0", None)
    assert model["classes"] == ["car", "van"]
    assert model["evaluation"] == json.loads(SCORES.model_dump_json())


def test_a_version_that_cannot_be_loaded_is_replaced_by_the_baseline(custom, monkeypatch):
    monkeypatch.setattr(server, "load_detector", loader({custom.sha256}))
    with TestClient(create_app(Settings(model="custom-1.0"))) as client:
        ready, model = client.get("/health/ready").json(), client.get("/api/v1/model").json()
    assert ready["status"] == "ready"
    assert ready["model_version"] == BASELINE.version
    assert ready["unavailable_model"] == "custom-1.0"
    assert model["classes"] == [c.value for c in BASELINE.classes.values()]


def test_without_a_working_baseline_the_server_is_not_ready(custom, monkeypatch):
    monkeypatch.setattr(server, "load_detector", loader({custom.sha256, BASELINE.sha256}))
    with TestClient(create_app(Settings(model="custom-1.0"))) as client:
        response = client.get("/health/ready")
    assert (response.status_code, response.json()["reason"]) == (503, "load_failed")


def test_an_owners_own_file_is_never_silently_replaced(custom, monkeypatch, tmp_path):
    settings = Settings(weights_path=tmp_path / "custom.pt", weights_sha256=custom.sha256)
    monkeypatch.setattr(server, "load_detector", loader({custom.sha256}))
    with TestClient(create_app(settings)) as client:
        assert client.get("/health/ready").status_code == 503


def test_changing_the_version_back_restores_the_baseline_completely(custom):
    changed, back = Settings(model="custom-1.0"), Settings(model=BASELINE.version)
    assert changed.weights_sha256 != back.weights_sha256
    assert back == Settings()


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ({"version": BASELINE.version}, "same version"),
        ({"sha256": BASELINE.sha256}, "same checksum"),
        ({"file": "../evil.pt"}, "file"),
        ({"classes": {}}, "classes"),
        ({"surprise": 1}, "surprise"),
    ],
)
def test_a_bad_record_is_refused(custom, tmp_path, change, problem):
    entries = [BASELINE.model_dump(mode="json"), custom.model_dump(mode="json") | change]
    path = tmp_path / "models.json"
    path.write_text(json.dumps({"models": entries}))
    with pytest.raises(ValueError, match=problem):
        read_records(path)
