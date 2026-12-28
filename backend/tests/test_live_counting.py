"""Counting through the real server code and tracker. Detections are MOCKED."""

import json

import pytest
from conftest import auth, packet

from roadlens.config import Settings
from roadlens.sessions.registry import SessionStatus
from roadlens.vision.types import Detection, VehicleClass

ACROSS = {
    "name": "Main road",
    "a": {"x": 0.1, "y": 0.5},
    "b": {"x": 0.9, "y": 0.5},
    "forward_name": "Toward town",
    "reverse_name": "Away from town",
}


def car(bottom, left=200, kind=VehicleClass.CAR):
    return Detection((left, bottom - 120, left + 160, bottom), 0.9, kind)  # in a 640x480 frame


class Drive:
    """Moves scripted vehicles through one live connection."""

    def __init__(self, socket, detector):
        self.socket, self.detector = socket, detector
        ready = socket.receive_json()
        self.ready = ready["counting"]
        self.next = ready["next_sequence"]

    def frame(self, *detections):
        self.detector.detections = list(detections)
        self.socket.send_bytes(packet(self.next))
        self.next += 1
        result = self.socket.receive_json()
        assert result["type"] == "result", result
        return result

    def down(self, left=200, kind=VehicleClass.CAR):
        """One vehicle drives from the top to the bottom, then leaves for long enough to forget."""
        for bottom in range(150, 400, 25):
            result = self.frame(car(bottom, left, kind))
        for _ in range(15):
            self.frame()
        return result

    def send(self, **message):
        self.socket.send_json(message)
        return self.socket.receive_json()


@pytest.fixture
def settings():
    # These tests send frames much faster than a camera does.
    return Settings(workspaces_per_minute=1000, max_messages_per_s=100_000)


@pytest.fixture
def counting(api):
    token = api.workspace()
    return token, api.session(token, lines=[ACROSS])


def reconciles(counting):
    total = counting["total"]
    minutes = sum(m["forward"] + m["reverse"] for m in counting["minutes"])
    assert total == sum(row["count"] for row in counting["totals"])
    assert total == minutes + counting["earlier_crossings"]


def test_a_vehicle_is_counted_with_direction_and_type(api, detector, counting):
    with api.stream(*counting) as socket:
        drive = Drive(socket, detector)
        assert (drive.ready["total"], drive.ready["lines"]) == (0, [ACROSS])
        events = []
        for bottom in range(150, 400, 25):
            result = drive.frame(car(bottom))
            events += result["counting"]["events"]
    assert events == [
        {"line": 0, "direction": "forward", "vehicle_class": "car", "class_share": 1.0}
    ]
    assert result["counting"]["totals"] == [
        {"line": 0, "direction": "forward", "vehicle_class": "car", "count": 1}
    ]
    assert result["duration_ms"] == result["counting"]["observed_ms"] == 900
    reconciles(result["counting"])


def test_without_lines_nothing_is_counted(api, detector):
    token = api.workspace()
    with api.stream(token, api.session(token)) as socket:
        result = Drive(socket, detector).down()
    assert (result["counting"]["total"], result["counting"]["events"]) == (0, [])
    assert result["counting"]["flow"]["reason"] == "no_counting_line"


def test_metrics_endpoint_matches_the_stream(api, detector, counting):
    token, session_id = counting
    with api.stream(*counting) as socket:
        drive = Drive(socket, detector)
        drive.down()
        drive.down(kind=VehicleClass.BUS)
        socket.send_json({"type": "stop"})
        ended = socket.receive_json()
    reconciles(ended["counting"])
    metrics = api.client.get(f"/api/v1/sessions/{session_id}/metrics", headers=auth(token)).json()
    assert metrics["total"] == ended["counting"]["total"] == 2
    assert metrics["totals"] == ended["counting"]["totals"]
    assert sum(row["count"] for m in metrics["minutes"] for row in m["crossings"]) == 2
    assert metrics["duration_ms"] == ended["duration_ms"]
    assert metrics["congestion"] == {"value": None, "reason": "not_validated"}
    assert metrics["speed_kmh"] == {"value": None, "reason": "not_calibrated"}
    session = api.registry.get(api.registry.authenticate(token), session_id)
    assert (session.status, session.counter, session.tracker) == (
        SessionStatus.COMPLETED,
        None,
        None,
    )


def test_counts_continue_after_a_reconnect(api, detector, counting):
    with api.stream(*counting) as socket:
        drive = Drive(socket, detector)
        drive.down()
        for bottom in range(150, 230, 25):
            drive.frame(car(bottom))
        before = drive.next
    with api.stream(*counting) as socket:
        drive = Drive(socket, detector)
        assert (drive.ready["total"], drive.next) == (1, before)
        socket.send_bytes(packet(before - 1))  # sent again after the reconnect
        assert socket.receive_json()["code"] == "out_of_order"
        for bottom in range(250, 400, 25):  # the same vehicle finishes its crossing
            result = drive.frame(car(bottom))
    assert result["counting"]["total"] == 2
    reconciles(result["counting"])


def test_reset_keeps_the_lines_and_starts_from_zero(api, detector, counting):
    with api.stream(*counting) as socket:
        drive = Drive(socket, detector)
        assert drive.down()["counting"]["total"] == 1
        reply = drive.send(type="reset")
        assert (reply["type"], reply["counting"]["total"]) == ("counting", 0)
        assert reply["counting"]["revision"] == drive.ready["revision"] + 1
        assert (reply["counting"]["lines"], reply["counting"]["minutes"]) == ([ACROSS], [])
        result = drive.down()
    assert result["counting"]["total"] == 1
    assert result["duration_ms"] > result["counting"]["observed_ms"]  # the session did not restart


def test_new_lines_start_from_zero_and_ignore_the_past(api, detector, counting):
    with api.stream(*counting) as socket:
        drive = Drive(socket, detector)
        drive.down()
        for bottom in range(150, 230, 25):
            drive.frame(car(bottom))
        higher = {**ACROSS, "a": {"x": 0.1, "y": 0.4}, "b": {"x": 0.9, "y": 0.4}}
        reply = drive.send(type="configure", lines=[higher])
        assert (reply["counting"]["total"], reply["counting"]["lines"]) == (0, [higher])
        # The vehicle is already past the new line, so it must not be counted.
        for bottom in range(250, 400, 25):
            result = drive.frame(car(bottom))
        assert result["counting"]["total"] == 0
        for _ in range(15):
            drive.frame()
        assert drive.down()["counting"]["total"] == 1
        assert drive.send(type="configure", lines=[])["counting"]["lines"] == []


@pytest.mark.parametrize(
    "lines",
    [
        [{**ACROSS, "b": ACROSS["a"]}],
        [{**ACROSS, "b": {"x": 0.11, "y": 0.5}}],
        [{**ACROSS, "a": {"x": 1.2, "y": 0.5}}],
        [{**ACROSS, "a": {"x": "0.1", "y": 0.5}}],
        [{**ACROSS, "a": {"x": None, "y": 0.5}}],
        [{**ACROSS, "reverse_name": "Toward town"}],
        [{**ACROSS, "name": "x" * 81}],
        [{**ACROSS, "extra": 1}],
        [ACROSS] * 5,
        "none",
    ],
)
def test_invalid_lines_are_refused_and_counting_goes_on(api, detector, counting, lines):
    token, _ = counting
    response = api.client.post("/api/v1/sessions", json={"lines": lines}, headers=auth(token))
    assert (response.status_code, response.json()["code"]) == (422, "invalid_request")
    with api.stream(*counting) as socket:
        drive = Drive(socket, detector)
        reply = drive.send(type="configure", lines=lines)
        assert (reply["type"], reply["code"]) == ("config_error", "invalid_lines")
        assert reply["detail"].startswith("lines")
        result = drive.down()
    assert (result["counting"]["total"], result["counting"]["revision"]) == (1, 1)


def test_not_a_number_is_refused(api, detector, counting):
    with api.stream(*counting) as socket:
        drive = Drive(socket, detector)
        text = json.dumps({"type": "configure", "lines": [ACROSS]}).replace("0.1", "NaN", 1)
        socket.send_text(text)
        assert socket.receive_json()["type"] == "config_error"
        assert drive.frame()["counting"]["revision"] == 1


def test_sessions_have_separate_lines_and_totals(api, detector, counting):
    upright = {**ACROSS, "a": {"x": 0.9, "y": 0.1}, "b": {"x": 0.9, "y": 0.9}}
    other_token = api.workspace()
    other = (other_token, api.session(other_token, lines=[upright]))
    with api.stream(*counting) as one, api.stream(*other) as two:
        first, second = Drive(one, detector), Drive(two, detector)
        for bottom in range(150, 400, 25):
            a, b = first.frame(car(bottom)), second.frame(car(bottom))
    assert (a["counting"]["total"], b["counting"]["total"]) == (1, 0)
    path = f"/api/v1/sessions/{counting[1]}/metrics"
    assert api.client.get(path, headers=auth(other_token)).status_code == 404
    assert api.client.get(path).status_code == 401


def test_two_lines_reconcile(api, detector):
    token = api.workspace()
    lower = {**ACROSS, "name": "Lower", "a": {"x": 0.9, "y": 0.7}, "b": {"x": 0.1, "y": 0.7}}
    with api.stream(token, api.session(token, lines=[ACROSS, lower])) as socket:
        result = Drive(socket, detector).down()
    assert [(r["line"], r["direction"]) for r in result["counting"]["totals"]] == [
        (0, "forward"),
        (1, "reverse"),
    ]
    reconciles(result["counting"])


def test_phase_01_clients_still_work(api, detector, opened_without_lines):
    """The Phase 01 fields keep their names and meaning; only new fields were added."""
    with api.stream(*opened_without_lines) as socket:
        ready = socket.receive_json()
        assert {
            "type", "session_id", "resumed", "next_sequence", "min_captured_ms", "max_width",
            "max_bytes",
        } <= ready.keys()  # fmt: skip
        socket.send_bytes(packet(0))
        assert {
            "type", "session_id", "sequence", "captured_ms", "inference_ms", "processing_ms",
            "vehicles",
        } <= socket.receive_json().keys()  # fmt: skip


@pytest.fixture
def opened_without_lines(api):
    token = api.workspace()
    return token, api.session(token)


def test_names_and_positions_are_not_logged(api, detector, counting, capfd):
    with api.stream(*counting) as socket:
        drive = Drive(socket, detector)
        drive.send(type="configure", lines=[{**ACROSS, "a": {"x": 7, "y": 0}}])
        drive.down()
    logs = "".join(capfd.readouterr())
    assert "stream_connected" in logs
    assert "town" not in logs and "Main road" not in logs
