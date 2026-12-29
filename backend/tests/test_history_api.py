"""From camera frames to PostgreSQL and back through the API. Detections are MOCKED."""

import csv
import io
import logging
import subprocess
import sys
import time
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from app_helpers import new_session, play, saved
from conftest import Api, auth, until
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.exc import DataError, OperationalError
from test_live_counting import ACROSS, Drive

from app.api import create_app
from app.core.config import Settings
from app.vision.types import VehicleClass

HISTORY = "/api/v1/history/sessions"


@pytest.fixture
def settings(tmp_path):
    return Settings(
        workspaces_per_minute=1000, max_messages_per_s=100_000, upload_dir=tmp_path / "uploads"
    )


def get(api, token, path="", status=200, **params):
    response = api.client.get(f"{HISTORY}{path}", params=params, headers=auth(token))
    assert response.status_code == status, response.text
    return response.json()


def drive(api, detector, token, vehicles=2, **body):
    """One monitored session, finished in the normal way."""
    session_id = api.session(token, **{"lines": [ACROSS], **body})
    with api.stream(token, session_id) as socket:
        road = Drive(socket, detector)
        for n in range(vehicles):
            road.down(kind=VehicleClass.BUS if n == 0 else VehicleClass.CAR)
        ended = road.send(type="stop")
        assert ended["type"] == "ended"
    return session_id, ended["counting"]


def in_history(api, token, session_id):
    def check():
        found = [s for s in get(api, token)["sessions"] if s["id"] == session_id]
        return found and found[0]["status"] != "running" and found[0]

    return until(check)


def rows(store, sql):
    with store.engine.connect() as connection:
        return connection.execute(text(sql)).all()


def test_what_the_camera_page_showed_is_what_history_returns(saved_api, detector, store):
    token = saved_api.workspace()
    session_id, live = drive(saved_api, detector, token, vehicles=3)
    item = in_history(saved_api, token, session_id)
    assert (item["crossings"], item["status"], item["synthetic"]) == (3, "completed", False)
    assert item["model_version"] == "yolo26n-v8.4.0"
    path = f"/{session_id}"
    summary = get(saved_api, token, f"{path}/summary")
    assert summary["crossings"] == live["total"] == 3
    assert summary["observed_ms"] == pytest.approx(live["observed_ms"], abs=5)
    assert (summary["lost_records"], summary["congestion_level"]) == (0, None)
    volume = get(saved_api, token, f"{path}/volume", interval="1m")
    assert sum(p["crossings"] or 0 for p in volume["points"]) == 3
    kinds = get(saved_api, token, f"{path}/vehicles")["classes"]
    assert (kinds["bus"]["count"], kinds["car"]["count"], kinds["truck"]["count"]) == (1, 2, 0)
    directions = get(saved_api, token, f"{path}/directions")
    assert directions["directions"]["forward"] == {"count": 3, "share": 1.0}
    assert [(x["name"], x["forward"], x["reverse"]) for x in directions["lines"]] == [
        ("Main road", 3, 0)
    ]
    details = get(saved_api, token, path)
    assert details["periods"][0]["lines"] == [ACROSS]
    assert details["processed_frames"] == 75
    events = rows(store, "SELECT event_id, track_id FROM crossing_events ORDER BY number")
    assert [tuple(e) for e in events] == [(f"{session_id}:1:{n}", None) for n in (1, 2, 3)]


def test_a_running_session_is_saved_as_it_goes(saved_api, detector, store):
    token = saved_api.workspace()
    session_id = saved_api.session(token, lines=[ACROSS])
    with saved_api.stream(token, session_id) as socket:
        Drive(socket, detector).down()
        until(lambda: any(s["crossings"] for s in get(saved_api, token)["sessions"]))
        assert get(saved_api, token, f"/{session_id}")["status"] == "running"
        assert rows(store, "SELECT count(track_id) FROM crossing_events")[0][0] == 1


def test_history_survives_a_restart_with_the_same_token(detector, settings, database, store):
    settings = settings.model_copy(
        update={"database_url": SecretStr(database), "save_interval_s": 10}
    )
    with TestClient(create_app(settings, lambda _: detector)) as client:
        api = Api(client)
        until(lambda: client.app.state.recorder.available)
        token = api.workspace()
        session_id = api.session(token, lines=[ACROSS])
        socket = client.websocket_connect(f"/api/v1/ws/live/{session_id}")
        with socket as live:
            live.send_json({"type": "start", "version": 2, "token": token})
            Drive(live, detector).down()
        # Not stopped and not yet saved: closing the server has to do both.
    with TestClient(create_app(settings, lambda _: detector)) as client:
        api = Api(client)
        until(lambda: client.app.state.recorder.available)
        (item,) = get(api, token)["sessions"]
        assert (item["id"], item["crossings"], item["status"]) == (session_id, 1, "interrupted")
        assert api.session(token)  # the visitor simply goes on
        assert client.get(HISTORY, headers=auth("A" * 43)).status_code == 401
        assert client.get(HISTORY, headers=auth("short")).status_code == 401


# Access


ENDPOINTS = ["", "/summary", "/volume", "/vehicles", "/directions", "/congestion", "/export.csv"]


def test_nobody_sees_or_deletes_another_visitors_session(saved_api, store):
    client = saved_api.client
    owner = saved_api.workspace()
    workspace = saved_api.registry.authenticate(owner)
    session = new_session(workspace.id, workspace.token_hash)
    play(session, 0, 5, crossings=1)
    session.end()
    saved(store, session)
    stranger = saved_api.workspace()
    assert get(saved_api, stranger)["sessions"] == []
    for end in ENDPOINTS:
        path = f"{HISTORY}/{session.id}{end}"
        assert client.get(path, headers=auth(owner)).status_code == 200, end
        hidden = client.get(path, headers=auth(stranger))
        missing = client.get(f"{HISTORY}/{uuid.uuid4()}{end}", headers=auth(stranger))
        assert hidden.status_code == missing.status_code == 404, end
        assert hidden.json() == missing.json()  # the answer does not say that it exists
        assert client.get(path).status_code == 401, end
        assert client.get(f"{HISTORY}/1'--{end}", headers=auth(owner)).status_code == 422, end
    delete = f"/api/v1/sessions/{session.id}"
    assert client.delete(delete, headers=auth(stranger)).status_code == 404
    assert len(get(saved_api, owner)["sessions"]) == 1
    assert client.delete(delete, headers=auth(owner)).status_code == 204
    assert get(saved_api, owner)["sessions"] == []


def test_deleting_the_workspace_removes_its_history_for_good(saved_api, detector, store):
    token = saved_api.workspace()
    session_id = saved_api.session(token, lines=[ACROSS])
    with saved_api.stream(token, session_id) as socket:
        Drive(socket, detector).down()
        until(lambda: rows(store, "SELECT count(*) FROM crossing_events")[0][0])
        response = saved_api.client.delete("/api/v1/workspaces/current", headers=auth(token))
        assert response.status_code == 204
    time.sleep(0.4)  # several saves later it has still not come back
    assert rows(store, "SELECT count(*) FROM workspaces")[0][0] == 0
    assert saved_api.client.get(HISTORY, headers=auth(token)).status_code == 401


# Lists


@pytest.fixture
def many(saved_api, store):
    token = saved_api.workspace()
    workspace = saved_api.registry.authenticate(token)
    start = datetime(2026, 5, 1, 12, 0, tzinfo=UTC)
    for day in range(7):
        session = new_session(
            workspace.id,
            workspace.token_hash,
            start=start + timedelta(days=day // 2),  # some begin at exactly the same time
            name=f"Session {day}",
        )
        play(session, 0, 1, crossings=1)
        session.end()
        saved(store, session)
    return token


def test_pages_hold_every_session_once_newest_first(saved_api, many):
    seen, cursor = [], None
    while True:
        page = get(saved_api, many, limit=3, **({"cursor": cursor} if cursor else {}))
        seen += page["sessions"]
        assert len(page["sessions"]) <= 3
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert len({s["id"] for s in seen}) == len(seen) == 7
    starts = [s["started_at"] for s in seen]
    assert starts == sorted(starts, reverse=True)


def test_the_list_takes_a_date_range_in_any_offset(saved_api, many):
    found = get(
        saved_api, many, **{"from": "2026-05-02T17:30:00+05:30", "to": "2026-05-03T12:00:00Z"}
    )
    assert {s["name"] for s in found["sessions"]} == {"Session 2", "Session 3"}
    assert get(saved_api, many, source="upload")["sessions"] == []


@pytest.mark.parametrize(
    "params",
    [
        {"from": "2026-05-02"},
        {"from": "2026-05-02T10:00:00"},  # no offset, so it could mean anything
        {"from": "2026-05-03T00:00:00Z", "to": "2026-05-02T00:00:00Z"},
        {"from": "0001-01-01T00:00:00+14:00"},
        {"limit": 0},
        {"limit": 101},
        {"cursor": "nonsense"},
        {"cursor": "WzEsMl0="},
        {"cursor": "WyIyMDI2LTAxLTAxIiwgIngiXQ=="},
        {"source": "secret"},
    ],
)
def test_wrong_list_parameters_are_refused(saved_api, params):
    get(saved_api, saved_api.workspace(), status=422, **params)


# One session


@pytest.fixture
def sample(saved_api):
    token = saved_api.workspace()
    response = saved_api.client.post("/api/v1/history/sample", headers=auth(token))
    assert response.status_code == 201, response.text
    return token, response.json()


def test_the_sample_is_marked_as_invented_everywhere(saved_api, sample):
    token, item = sample
    assert (item["synthetic"], item["source"], item["model_version"]) == (True, "sample", None)
    for end in ENDPOINTS[:-1]:
        assert get(saved_api, token, f"/{item['id']}{end}")["synthetic"] is True, end
    again = saved_api.client.post("/api/v1/history/sample", headers=auth(token)).json()
    assert again["id"] == item["id"]
    assert len(get(saved_api, token)["sessions"]) == 1


def test_the_sample_shows_both_no_traffic_and_no_observation(saved_api, sample):
    token, item = sample
    volume = get(saved_api, token, f"/{item['id']}/volume", interval="1m")["points"]
    quiet = [p for p in volume if p["crossings"] == 0]
    missing = [p for p in volume if p["coverage"] == "missing"]
    assert len(quiet) >= 7 and len(missing) == 15 and len(volume) == 180
    assert all(p["crossings"] is None and p["classes"] is None for p in missing)
    congestion = get(saved_api, token, f"/{item['id']}/congestion", interval="1h")
    assert congestion["alerts"][0]["peak"] == "heavy"
    assert {p["level"] for p in congestion["points"]} >= {"free_flow"}


def test_every_view_adds_up_to_the_same_total(saved_api, sample):
    token, item = sample
    path, total = f"/{item['id']}", item["crossings"]
    for interval in ("1m", "5m", "1h"):
        for zone in ("UTC", "Asia/Colombo", "Asia/Kathmandu"):
            points = get(saved_api, token, f"{path}/volume", interval=interval, timezone=zone)[
                "points"
            ]
            assert sum(p["crossings"] or 0 for p in points) == total
            if interval == "1h":
                assert all(p["start"][14:16] == "00" for p in points)  # whole local hours
    kinds = get(saved_api, token, f"{path}/vehicles")["classes"].values()
    assert sum(k["count"] for k in kinds) == total
    assert sum(k["share"] for k in kinds) == pytest.approx(1)
    lines = get(saved_api, token, f"{path}/directions")["lines"]
    assert sum(x["forward"] + x["reverse"] for x in lines) == total
    assert get(saved_api, token, f"{path}/summary")["crossings"] == total


@pytest.mark.parametrize(
    "params",
    [
        {"interval": "2m"},
        {"timezone": "Mars/Base"},
        {"timezone": "../../etc/passwd"},
        {"from": "yesterday"},
    ],
)
def test_wrong_series_parameters_are_refused(saved_api, sample, params):
    token, item = sample
    get(saved_api, token, f"/{item['id']}/volume", status=422, **params)


def test_the_csv_file(saved_api, store):
    token = saved_api.workspace()
    workspace = saved_api.registry.authenticate(token)
    name = '=HYPERLINK("http://bad.example","මාර්ගය")'
    session = new_session(workspace.id, workspace.token_hash, name=name)
    play(session, 0, 60, crossings=4)
    play(session, 120, 180)
    session.end()
    saved(store, session)
    response = saved_api.client.get(
        f"{HISTORY}/{session.id}/export.csv",
        params={"timezone": "Asia/Colombo"},
        headers=auth(token),
    )
    assert response.headers["content-type"] == "text/csv; charset=utf-8"
    assert response.headers["content-disposition"].endswith('-1m.csv"')
    assert response.content.startswith(b"\xef\xbb\xbf")
    first, gap, quiet = csv.DictReader(io.StringIO(response.content.decode("utf-8-sig")))
    assert first["session_name"] == f"'{name}"
    assert (first["start_utc"], first["start_local"]) == (
        "2026-03-01T10:00:00Z",
        "2026-03-01T15:30:00+05:30",
    )
    assert [r["crossings"] for r in (first, gap, quiet)] == ["4", "", "0"]
    assert [r["coverage"] for r in (first, gap, quiet)] == ["complete", "missing", "complete"]
    assert first["model_sha256"] and first["data"] == "measured"
    assert "track" not in response.text


def test_the_sample_csv_says_so_in_every_row(saved_api, sample):
    token, item = sample
    response = saved_api.client.get(f"{HISTORY}/{item['id']}/export.csv", headers=auth(token))
    assert "sample" in response.headers["content-disposition"]
    found = list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"))))
    assert len(found) == 180
    assert {r["data"] for r in found} == {"SYNTHETIC SAMPLE, not real traffic"}


# When the database is missing or away


def test_without_a_database_everything_else_works(api, detector):
    token = api.workspace()
    _, counting = drive(api, detector, token, vehicles=1)
    assert counting["total"] == 1
    response = api.client.get(HISTORY, headers=auth(token))
    assert (response.status_code, response.json()["code"]) == (503, "history_unavailable")
    assert api.client.get("/health/ready").json()["history"] == "off"


def test_an_outage_delays_saving_and_loses_nothing(saved_api, detector, store, monkeypatch):
    recorder = saved_api.client.app.state.recorder
    real, tried = recorder.store.save, []

    def away(batch):
        tried.append(batch)
        raise OperationalError("SELECT secret", {}, Exception("secret-host"))

    monkeypatch.setattr(recorder.store, "save", away)
    token = saved_api.workspace()
    session_id, _ = drive(saved_api, detector, token, vehicles=2)
    until(lambda: len(tried) >= 3 and not recorder.available)
    ready = saved_api.client.get("/health/ready")
    assert (ready.status_code, ready.json()["history"]) == (200, "unavailable")
    refused = saved_api.client.get(HISTORY, headers=auth(token))
    assert refused.status_code == 503 and "secret" not in refused.text
    monkeypatch.setattr(recorder.store, "save", real)
    until(lambda: recorder.available)
    assert in_history(saved_api, token, session_id)["crossings"] == 2
    assert rows(store, "SELECT count(*) FROM crossing_events")[0][0] == 2


def test_one_refused_session_does_not_stop_the_others(saved_api, detector, monkeypatch, caplog):
    recorder = saved_api.client.app.state.recorder
    real, bad = recorder.store.save, []

    def refuse_first(batch):
        bad[:] = bad or [batch.id]
        if batch.id == bad[0]:
            raise DataError("INSERT secret", {}, Exception())
        return real(batch)

    monkeypatch.setattr(recorder.store, "save", refuse_first)
    token = saved_api.workspace()
    with caplog.at_level(logging.DEBUG):
        first, _ = drive(saved_api, detector, token, vehicles=1)
        second, _ = drive(saved_api, detector, token, vehicles=1)
        assert in_history(saved_api, token, second)["crossings"] == 1
        until(lambda: not recorder._sessions)  # given up, instead of tried for ever
    assert [s["id"] for s in get(saved_api, token)["sessions"]] == [second]
    assert "secret" not in caplog.text


def test_no_table_can_hold_a_picture_or_an_address(store):
    columns = {
        r[0]
        for r in rows(
            store,
            "SELECT column_name FROM information_schema.columns WHERE table_schema = 'public'",
        )
    }
    for word in ("image_data", "frame", "jpeg", "box", "address", "ip", "token", "plate", "face"):
        assert word not in columns


def test_sql_in_a_name_is_only_text(saved_api, detector, store):
    token, name = saved_api.workspace(), "x'); DROP TABLE crossing_events; --"
    session_id, _ = drive(saved_api, detector, token, vehicles=1, name=name)
    assert in_history(saved_api, token, session_id)["name"] == name
    assert rows(store, "SELECT count(*) FROM crossing_events")[0][0] >= 1


def test_the_database_address_never_leaks(detector, settings, capfd, caplog):
    address = SecretStr("postgresql://someone:hunter2@127.0.0.1:1/private_db")
    changed = settings.model_copy(update={"database_url": address, "save_interval_s": 0.1})
    with TestClient(create_app(changed, lambda _: detector)) as client:
        token = client.post("/api/v1/workspaces").json()["token"]
        # Not by reading the captured log again and again: pytest reads, then clears, and would
        # lose a line that is written in between. This one is written only once.
        until(lambda: client.app.state.recorder._reported is False)
        answer = client.get(HISTORY, headers=auth(token))
        assert (answer.status_code, answer.json()["code"]) == (503, "history_unavailable")
    output = "".join(capfd.readouterr())
    assert "OperationalError" in output
    seen = answer.text + repr(changed) + caplog.text + output
    for private in ("hunter2", "someone", "private_db"):
        assert private not in seen


def test_an_unreadable_database_address_is_refused_without_showing_it(monkeypatch):
    monkeypatch.setenv("ROADLENS_DATABASE_URL", "someone:hunter2@nowhere")
    done = subprocess.run([sys.executable, "-m", "app"], capture_output=True, text=True, timeout=60)
    assert done.returncode != 0
    assert "hunter2" not in done.stdout + done.stderr
