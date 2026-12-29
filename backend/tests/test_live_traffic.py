"""Traffic conditions through the real server code and tracker. Detections are MOCKED."""

import cv2
import numpy as np
import pytest
import test_live_counting
from conftest import auth, make_jpeg, packet
from pydantic import ValidationError
from test_live_counting import ACROSS, Drive, car

from app.api import schemas
from app.core.config import Settings
from app.services import registry
from app.vision.types import Detection, VehicleClass

ROAD = {
    "name": "Road",
    "points": [{"x": 0, "y": 0.1}, {"x": 1, "y": 0.1}, {"x": 1, "y": 1}, {"x": 0, "y": 1}],
}
LOWER = {**ACROSS, "name": "Second", "a": {"x": 0.1, "y": 0.8}, "b": {"x": 0.9, "y": 0.8}}
SPEED = {"first": 0, "second": 1, "distance_m": 20.0}


@pytest.fixture
def settings():
    # Scripted drives send minutes of video in moments.
    return Settings(workspaces_per_minute=1000, max_messages_per_s=100_000)


@pytest.fixture
def token(api):
    return api.workspace()


def parked(columns=4):
    """A still queue that fills much of the 640x480 picture."""
    return [
        Detection((x, y, x + 130, y + 110), 0.9, VehicleClass.CAR)
        for x in range(10, 10 + 155 * columns, 155)
        for y in (100, 230, 350)
    ]


def street(seed):
    """A SYNTHETIC picture with enough detail to tell whether the camera moved."""
    rough = np.random.default_rng(seed).integers(0, 255, (24, 32, 3), np.uint8)
    picture = cv2.resize(rough, (640, 480), interpolation=cv2.INTER_NEAREST)
    return cv2.imencode(".jpg", picture)[1].tobytes()


def latest(drive, detections, frames):
    traffic = None
    for _ in range(frames):
        traffic = drive.frame(*detections)["counting"]["traffic"] or traffic
    return traffic


def test_a_standing_queue_is_explained_and_raises_one_alert(api, detector, token):
    session = api.session(token, regions=[ROAD], alerts={"level": "heavy", "confirm_s": 5})
    with api.stream(token, session) as socket:
        drive = Drive(socket, detector)
        assert drive.ready["traffic"]["congestion"]["level"] == "insufficient_data"
        early = latest(drive, parked(), 100)
        assert early["congestion"]["reason"] == "not_enough_observed"
        traffic = latest(drive, parked(), 300)
    now, found = traffic["now"], traffic["congestion"]
    assert now["vehicles"] == now["measured"] == now["stopped"] == 12
    assert found["level"] == "severe"
    assert found["validated"] is False
    assert found["score"] == pytest.approx(sum(f["points"] for f in found["factors"]), abs=0.2)
    assert [f["name"] for f in found["factors"]] == [
        "occupancy",
        "stopped_ratio",
        "relative_motion",
    ]
    assert traffic["queue"]["vehicles"] == 12
    (alert,) = traffic["alerts"]["items"]
    assert alert["alert_id"] == f"{session}:1:1"
    assert (alert["peak"], alert["ended_ms"]) == ("severe", None)


def test_without_a_region_there_is_no_congestion_level(api, detector, token):
    with api.stream(token, api.session(token)) as socket:
        traffic = latest(Drive(socket, detector), parked(), 250)
    assert traffic["congestion"]["reason"] == "no_region"
    assert "no_region" in traffic["quality"]["issues"]
    assert traffic["now"]["stopped"] == 12  # the measurements themselves are still shown


def test_traffic_is_sent_twice_a_second_and_always_with_the_state(api, detector, token):
    with api.stream(token, api.session(token)) as socket:
        drive = Drive(socket, detector)
        sent = [drive.frame()["counting"]["traffic"] is not None for _ in range(50)]
        assert sum(sent) == 10
        assert drive.send(type="reset")["counting"]["traffic"]["now"] is None


def drive_past(drive, times=6):
    """The lines are 0.3 of the picture apart: 14.4 frames of 10 rows, so 1.44 s."""
    for _ in range(times):
        for bottom in range(130, 470, 10):
            traffic = drive.frame(car(bottom))["counting"]["traffic"]
        traffic = latest(drive, [], 15) or traffic
    return traffic


def test_speed_is_withheld_while_the_camera_cannot_be_checked(api, detector, token):
    """The usual test picture is plain grey."""
    session = api.session(token, lines=[ACROSS, LOWER], speed=SPEED)
    with api.stream(token, session) as socket:
        speed = drive_past(Drive(socket, detector))["speed"]
    assert (speed["average_kmh"], speed["reason"]) == (None, "camera_unchecked")


def test_speed_between_two_lines(api, detector, token, monkeypatch):
    detailed = street(1)
    monkeypatch.setattr(test_live_counting, "packet", lambda n: packet(n, jpeg=detailed))
    session = api.session(token, lines=[ACROSS, LOWER], speed=SPEED)
    with api.stream(token, session) as socket:
        drive = Drive(socket, detector)
        assert drive.ready["speed"] == SPEED
        latest(drive, [], 25)  # nothing is trusted in the first two seconds
        traffic = drive_past(drive)
        speed = traffic["speed"]
        assert (speed["vehicles"], speed["rejected_timing"], speed["reason"]) == (6, 0, None)
        assert speed["average_kmh"] == pytest.approx(50, rel=0.03)
        assert speed["calibration"] == SPEED
        assert "not_calibrated" not in traffic["quality"]["issues"]
        without = drive.send(type="configure", lines=[ACROSS])["counting"]
    assert without["speed"] is None
    assert without["traffic"]["speed"]["reason"] == "not_calibrated"


@pytest.mark.parametrize(
    "speed",
    [
        {**SPEED, "second": 0},
        {**SPEED, "second": 2},
        {**SPEED, "distance_m": 1},
        {**SPEED, "distance_m": 1e9},
        {**SPEED, "distance_m": "20"},
        {**SPEED, "first": -1},
        {**SPEED, "unit": "miles"},
    ],
)
def test_a_bad_calibration_is_refused_and_the_old_setup_goes_on(api, detector, token, speed):
    body = {"lines": [ACROSS, LOWER], "speed": speed}
    response = api.client.post("/api/v1/sessions", json=body, headers=auth(token))
    assert response.status_code == 422
    session = api.session(token, lines=[ACROSS, LOWER], speed=SPEED)
    with api.stream(token, session) as socket:
        drive = Drive(socket, detector)
        answer = drive.send(type="configure", **body)
        assert (answer["type"], answer["code"]) == ("config_error", "invalid_speed")
        assert drive.frame()["counting"]["revision"] == 1


def test_removing_a_line_without_the_calibration_is_refused(api, detector, token):
    session = api.session(token, lines=[ACROSS, LOWER], speed=SPEED)
    with api.stream(token, session) as socket:
        answer = Drive(socket, detector).send(type="configure", lines=[ACROSS], speed=SPEED)
    assert answer["code"] == "invalid_speed"


def test_alert_settings_change_without_losing_counts(api, detector, token):
    with api.stream(token, api.session(token, lines=[ACROSS], regions=[ROAD])) as socket:
        drive = Drive(socket, detector)
        drive.down()
        answer = drive.send(type="alerts", level="moderate", confirm_s=10)
        assert answer["type"] == "counting"
        assert (answer["counting"]["total"], answer["counting"]["revision"]) == (1, 1)
        settings = {"level": "moderate", "confirm_s": 10}
        assert answer["counting"]["traffic"]["alerts"]["settings"] == settings
        again = drive.send(type="reset")["counting"]
        assert again["traffic"]["alerts"]["settings"] == settings


@pytest.mark.parametrize(
    "alerts", [{"level": "free_flow"}, {"level": "x"}, {"confirm_s": 1}, {"confirm_s": 1e9}]
)
def test_bad_alert_settings_are_refused(api, token, alerts):
    response = api.client.post("/api/v1/sessions", json={"alerts": alerts}, headers=auth(token))
    assert response.status_code == 422


def test_failed_frames_are_reported(api, detector, token):
    with api.stream(token, api.session(token)) as socket:
        drive = Drive(socket, detector)
        latest(drive, [], 40)
        for _ in range(12):
            socket.send_bytes(packet(drive.next, jpeg=b"\xff\xd8 not a picture"))
            drive.next += 1
            assert socket.receive_json()["type"] == "frame_error"
        quality = latest(drive, [], 10)["quality"]
    assert "some_detections_failed" in quality["issues"]
    assert quality["failed_share"] == pytest.approx(12 / 62, abs=0.02)


def test_a_moved_camera_is_noticed(api, detector, token):
    """The picture suddenly shows another place."""
    detector.detections = []
    with api.stream(token, api.session(token)) as socket:
        ready = socket.receive_json()
        assert ready["type"] == "ready"
        seen = []
        for i in range(80):
            socket.send_bytes(packet(i, jpeg=street(1 if i < 40 else 2)))
            traffic = socket.receive_json()["counting"]["traffic"]
            seen.append(traffic["quality"]["issues"] if traffic else [])
    assert not any("camera_moved" in issues for issues in seen[:40])
    assert "camera_moved" in seen[75]


def test_metrics_become_stale(api, detector, token, monkeypatch):
    session = api.session(token)
    with api.stream(token, session) as socket:
        Drive(socket, detector).frame()

        def metrics():
            return api.client.get(f"/api/v1/sessions/{session}/metrics", headers=auth(token)).json()

        fresh = metrics()
        assert not fresh["stale"]
        assert fresh["age_ms"] < 1000 * schemas.STALE_S
        real = registry.time.monotonic
        monkeypatch.setattr(registry.time, "monotonic", lambda: real() + 60)
        assert metrics()["stale"]


def test_nothing_sent_or_kept_identifies_a_vehicle(api, detector, token):
    session_id = api.session(token, lines=[ACROSS, LOWER], regions=[ROAD], speed=SPEED)
    with api.stream(token, session_id) as socket:
        drive = Drive(socket, detector)
        traffic = latest(drive, parked(), 60)
        socket.send_json({"type": "stop"})
        socket.receive_json()
    assert "track" not in str(traffic)
    session = api.registry.get(api.registry.authenticate(token), session_id)
    assert session.camera is None
    assert session.traffic.features.track_count == session.traffic.speed.waiting == 0


def test_a_picture_that_changes_shape_does_not_break_anything(api, detector, token):
    with api.stream(token, api.session(token, regions=[ROAD])) as socket:
        drive = Drive(socket, detector)
        latest(drive, parked(), 20)
        tall = make_jpeg(480, 640)
        for _ in range(20):
            socket.send_bytes(packet(drive.next, jpeg=tall))
            drive.next += 1
            assert socket.receive_json()["type"] == "result"


# Server settings


def test_congestion_settings_come_from_the_environment(monkeypatch):
    monkeypatch.setenv(
        "ROADLENS_CONGESTION", '{"window_ms": 60000, "thresholds": [10, 30, 50, 70]}'
    )
    found = Settings(_env_file=None).congestion
    assert (found.window_ms, found.thresholds) == (60_000, (10, 30, 50, 70))
    assert found.occupancy_weight == 0.3


@pytest.mark.parametrize(
    "value", ['{"windows_ms": 60000}', '{"occupancy_weight": 0.9}', '{"thresholds": [1, 2]}']
)
def test_wrong_congestion_settings_stop_the_server(monkeypatch, value):
    monkeypatch.setenv("ROADLENS_CONGESTION", value)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
