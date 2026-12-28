import pytest
from conftest import auth
from fastapi.testclient import TestClient

from roadlens.api import create_app
from roadlens.config import Settings


def test_model_reports_no_evaluation(api):
    body = api.client.get("/api/v1/model").json()
    assert body["name"] == "yolo26n"
    assert body["classes"] == ["bicycle", "car", "motorcycle", "bus", "truck"]
    assert body["evaluation"] is None


def test_session_create_read_list_delete(api):
    token = api.workspace()
    first, second = api.session(token, name=" A "), api.session(token, image_size=320)
    assert api.client.get(f"/api/v1/sessions/{first}", headers=auth(token)).json()["name"] == "A"
    listed = api.client.get("/api/v1/sessions", headers=auth(token)).json()["sessions"]
    assert [s["id"] for s in listed] == [second, first]
    assert api.client.delete(f"/api/v1/sessions/{first}", headers=auth(token)).status_code == 204
    assert api.client.get(f"/api/v1/sessions/{first}", headers=auth(token)).status_code == 404


@pytest.mark.parametrize("method", ["get", "delete"])
def test_another_workspace_gets_404(api, method):
    session_id = api.session(api.workspace())
    response = getattr(api.client, method)(
        f"/api/v1/sessions/{session_id}", headers=auth(api.workspace())
    )
    assert response.status_code == 404


@pytest.mark.parametrize("headers", [{}, auth("wrong"), {"Authorization": "Basic eA=="}])
def test_token_is_required(api, headers):
    response = api.client.get("/api/v1/sessions", headers=headers)
    assert response.status_code == 401
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["code"] == "unauthorized"


@pytest.mark.parametrize(
    "body", [{"image_size": 641}, {"name": "x" * 81}, {"source": "synthetic"}, {"region": []}]
)
def test_invalid_session_is_rejected(api, body):
    response = api.client.post("/api/v1/sessions", json=body, headers=auth(api.workspace()))
    assert (response.status_code, response.json()["code"]) == (422, "invalid_request")


def test_new_workspaces_are_rate_limited(detector):
    app = create_app(Settings(workspaces_per_minute=2), lambda _: detector)
    with TestClient(app) as client:
        codes = [client.post("/api/v1/workspaces").status_code for _ in range(3)]
    assert codes == [201, 201, 429]


def test_cors_allows_only_the_frontend(api):
    def allowed(origin):
        response = api.client.get("/health/live", headers={"Origin": origin})
        return response.headers.get("access-control-allow-origin")

    assert allowed("http://localhost:3100") == "http://localhost:3100"
    assert allowed("https://evil.example") is None
