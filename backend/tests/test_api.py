import pytest
from conftest import FakeDetector
from fastapi.testclient import TestClient

from app.api import create_app
from app.core.config import Settings
from app.vision.detector import DeviceUnavailableError
from app.vision.models import ClassMappingError
from app.vision.weights import WeightsIntegrityError


def test_ready_when_model_loads():
    app = create_app(Settings(), lambda _: FakeDetector())
    with TestClient(app) as client:
        response = client.get("/health/ready")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "model": "loaded",
        "device": "cpu",
        "model_version": "yolo26n-v8.4.0",
        "reason": None,
        "unavailable_model": None,
        "history": "off",
    }


def test_missing_weights_is_live_but_not_ready(tmp_path):
    secret_dir = tmp_path / "private"
    app = create_app(Settings(weights_path=secret_dir / "absent.pt"))
    with TestClient(app) as client:
        assert client.get("/health/live").status_code == 200
        response = client.get("/health/ready")
    assert response.status_code == 503
    assert response.json()["model"] == "unavailable"
    assert response.json()["reason"] == "weights_missing"
    assert "private" not in response.text


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (WeightsIntegrityError("x"), "weights_checksum_mismatch"),
        (ClassMappingError("x"), "class_mapping_invalid"),
        (DeviceUnavailableError("x"), "device_unavailable"),
        (RuntimeError("C:/private/secret"), "load_failed"),
    ],
)
def test_loading_failure_gives_a_safe_reason(error, reason):
    def fail(_):
        raise error

    with TestClient(create_app(Settings(), fail)) as client:
        ready = client.get("/health/ready")
        assert client.get("/api/v1/model").status_code == 503
    assert (ready.status_code, ready.json()["reason"]) == (503, reason)
    assert "secret" not in ready.text
