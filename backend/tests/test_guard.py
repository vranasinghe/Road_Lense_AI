"""Limits for each visitor, safe headers, metrics and container limits. Inference is MOCKED."""

import json
import logging

import pytest
from conftest import Api, FakeDetector, auth, packet
from fastapi.testclient import TestClient
from pydantic import SecretStr
from starlette.websockets import WebSocketDisconnect

from app.api import create_app
from app.api.guard import visitor
from app.core.logging import configure_logging
from app.core.resources import Memory, cpu_limit, memory

TOKEN = "metrics-token-for-tests"  # noqa: S105


@pytest.fixture
def serve(settings):
    clients = []

    def start(address="203.0.113.5", **changes):
        app = create_app(settings.model_copy(update=changes), lambda _: FakeDetector())
        client = TestClient(app, client=(address, 5000))
        client.__enter__()
        clients.append(client)
        return client

    yield start
    for client in clients:
        client.__exit__(None, None, None)


def elsewhere(client, address):
    """Another visitor of the same running server."""
    other = TestClient(client.app, client=(address, 5000))
    other.portal = client.portal
    return other


def closed(client, token, session_id):
    with client.websocket_connect(f"/api/v1/ws/live/{session_id}") as socket:
        socket.send_json({"type": "start", "version": 2, "token": token})
        message = socket.receive()
        return message.get("code") or json.loads(message["text"])["type"]


def test_one_visitor_cannot_take_every_place(serve):
    client = serve(max_live_sessions=3, max_sessions_per_visitor=1)
    api = Api(client)
    first, second = api.workspace(), api.workspace()
    with api.stream(first, api.session(first)) as socket:
        assert socket.receive_json()["type"] == "ready"
        assert closed(client, second, api.session(second)) == 4430
        # A different network address still gets in.
        neighbour = elsewhere(client, "198.51.100.7")
        assert closed(neighbour, second, api.session(second)) == "ready"


def test_a_live_session_ends_at_its_time_limit_and_keeps_its_totals(serve):
    client = serve(live_time_limit_s=0.5)
    api = Api(client)
    token = api.workspace()
    session = api.session(token)
    with api.stream(token, session) as socket:
        assert socket.receive_json()["type"] == "ready"
        socket.send_bytes(packet(0))
        assert socket.receive_json()["type"] == "result"
        with pytest.raises(WebSocketDisconnect) as gone:
            socket.receive_json()
    assert gone.value.code == 4410
    body = client.get(f"/api/v1/sessions/{session}", headers=auth(token)).json()
    assert body["status"] == "completed"
    assert body["processed_frames"] == 1


def test_repeated_connections_and_requests_are_limited(serve):
    client = serve(connections_per_minute=2, requests_per_minute=8)
    api = Api(client)
    token = api.workspace()
    session = api.session(token)
    codes = [closed(client, "wrong", session) for _ in range(3)]
    assert codes == [4401, 4401, 4429]
    statuses = [client.get("/api/v1/model").status_code for _ in range(8)]
    assert statuses == [200] * 6 + [429] * 2
    assert client.get("/health/live").status_code == 200  # monitoring is never refused
    assert elsewhere(client, "198.51.100.7").get("/api/v1/model").status_code == 200


def test_oversized_and_unmeasured_requests_are_refused_unread(serve):
    client = serve()
    big = client.post("/api/v1/sessions", content=b"x" * 70_000)
    assert (big.status_code, big.json()["code"]) == (413, "request_too_large")
    endless = client.post("/api/v1/sessions", content=iter([b"{", b"}"]))
    assert (endless.status_code, endless.json()["code"]) == (411, "length_required")


def test_full_memory_stops_new_work_but_not_running_sessions(serve):
    client = serve()
    api = Api(client)
    token, other = api.workspace(), api.workspace()
    with api.stream(token, api.session(token)) as socket:
        assert socket.receive_json()["type"] == "ready"
        api.registry.memory_full = True
        code = closed(client, other, api.session(other))
        refused = client.post("/api/v1/sessions", json={"source": "upload"}, headers=auth(other))
        socket.send_bytes(packet(0))
        assert socket.receive_json()["type"] == "result"
    assert code == 4429
    assert refused.status_code == 429


def test_every_answer_has_safe_headers(serve):
    client = serve()
    for answer in (client.get("/health/live"), client.get("/nowhere")):
        assert answer.headers["x-content-type-options"] == "nosniff"
        assert answer.headers["x-frame-options"] == "DENY"
        assert answer.headers["cache-control"] == "no-store"
        assert "default-src 'none'" in answer.headers["content-security-policy"]
        assert "server" not in answer.headers


def test_metrics_need_the_token_and_name_nobody(serve):
    assert serve().get("/metrics").status_code == 404
    client = serve(metrics_token=SecretStr(TOKEN))
    assert client.get("/metrics").status_code == 401
    assert client.get("/metrics", headers=auth("wrong")).status_code == 401
    api = Api(client)
    token = api.workspace()
    session = api.session(token)
    with api.stream(token, session) as socket:
        assert socket.receive_json()["type"] == "ready"
        socket.send_bytes(packet(0))
        assert socket.receive_json()["type"] == "result"
        text = client.get("/metrics", headers=auth(TOKEN)).text
    assert "roadlens_live_sessions 1.0" in text
    assert "roadlens_model_ready 1.0" in text
    assert "roadlens_inference_ms_count 1.0" in text
    assert 'route="/api/v1/sessions",status="201"' in text
    for private in (session, token, "203.0.113.5"):
        assert private not in text


def test_the_version_names_the_exact_source(serve):
    client = serve(commit="b" * 40, source_url="https://example.org/roadlens")
    assert client.get("/api/v1/about").json()["commit"] == "b" * 40


def test_api_pages_exist_only_in_development(serve):
    assert serve().get("/openapi.json").status_code == 200
    for environment in ("testing", "production"):
        assert serve(environment=environment).get("/openapi.json").status_code == 404
        assert serve(environment=environment).get("/docs").status_code == 404


def test_an_unexpected_error_hides_its_details(serve, monkeypatch):
    client = serve(metrics_token=SecretStr(TOKEN))
    quiet = TestClient(client.app, raise_server_exceptions=False)
    monkeypatch.setattr(client.app.state.registry, "create_workspace", lambda: 1 / 0)
    answer = quiet.post("/api/v1/workspaces")
    assert answer.status_code == 500
    assert answer.json()["code"] == "server_error"
    assert "division" not in answer.text
    text = client.get("/metrics", headers=auth(TOKEN)).text
    assert 'roadlens_unexpected_errors_total{part="http"} 1.0' in text


def test_visitors_are_names_not_addresses():
    assert "203" not in visitor("203.0.113.5") or len(visitor("203.0.113.5")) == 32
    assert visitor("2001:db8:1:2::1") == visitor("2001:db8:1:2:ffff::9")
    assert visitor("2001:db8:1:2::1") != visitor("2001:db8:1:3::1")
    assert visitor("::ffff:203.0.113.5") == visitor("203.0.113.5")


def test_library_messages_are_json_too(capsys):
    configure_logging("INFO", True)
    logging.getLogger("uvicorn.error").warning("Invalid HTTP request received.")
    line = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert line["event"] == "Invalid HTTP request received."
    assert line["level"] == "warning"


def test_container_limits_are_read(tmp_path):
    assert cpu_limit(tmp_path) is None
    assert memory(tmp_path) is None
    (tmp_path / "cpu.max").write_text("max 100000\n")
    assert cpu_limit(tmp_path) is None
    (tmp_path / "cpu.max").write_text("150000 100000\n")
    assert cpu_limit(tmp_path) == 1
    (tmp_path / "memory.max").write_text("1000\n")
    (tmp_path / "memory.current").write_text("700\n")
    (tmp_path / "memory.stat").write_text("anon 400\ninactive_file 200\n")
    assert memory(tmp_path) == Memory(500, 1000)
    assert memory(tmp_path).share == 0.5
