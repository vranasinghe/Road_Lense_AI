from types import SimpleNamespace

from fastapi.testclient import TestClient

from roadlens.api import create_app
from roadlens.config import Settings


def test_ready_when_model_loads():
    app = create_app(Settings(), lambda _: SimpleNamespace(device="cpu"))
    with TestClient(app) as client:
        response = client.get("/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "model": "loaded", "device": "cpu"}


def test_missing_weights_is_live_but_not_ready(tmp_path):
    secret_dir = tmp_path / "private"
    app = create_app(Settings(weights_path=secret_dir / "absent.pt"))
    with TestClient(app) as client:
        assert client.get("/health/live").status_code == 200
        response = client.get("/health/ready")
    assert response.status_code == 503
    assert response.json()["model"] == "unavailable"
    assert "private" not in response.text
