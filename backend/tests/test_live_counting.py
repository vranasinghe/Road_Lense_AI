"""Counting through the real server code and tracker. Detections are MOCKED."""

import json
import math

import pytest
from conftest import auth, make_jpeg, packet

from app.core.config import Settings
from app.services.registry import SessionStatus
from app.vision.types import Detection, VehicleClass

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
        self.next = ready["next_frame_id"]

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
        {
            "event_id": f"{counting[1]}:1:1",
            "captured_ms": events[0]["captured_ms"],
            "line": 0,
            "direction": "forward",
            "vehicle_class": "car",
            "class_share": 1.0,
        }
    ]
    assert 0 < events[0]["captured_ms"] < result["captured_ms"]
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
    assert metrics["traffic"]["congestion"]["reason"] == "no_region"
    assert metrics["traffic"]["speed"]["reason"] == "not_calibrated"
    assert (metrics["age_ms"], metrics["stale"]) == (None, False)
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


def corners(*points, name="Near lane"):
    return {"name": name, "points": [{"x": x, "y": y} for x, y in points]}


LEFT = corners((0, 0), (0.5, 0), (0.5, 1), (0, 1))


def test_a_region_limits_counts_and_separates_the_two_vehicle_numbers(api, detector):
    token = api.workspace()
    session_id = api.session(token, lines=[ACROSS], regions=[LEFT])
    with api.stream(token, session_id) as socket:
        drive = Drive(socket, detector)
        assert drive.ready["regions"] == [LEFT]
        for bottom in range(150, 400, 25):  # one vehicle in the region, two outside
            result = drive.frame(car(bottom, 100), car(bottom, 300), car(bottom, 450))
        path = f"/api/v1/sessions/{session_id}/metrics"
        metrics = api.client.get(path, headers=auth(token)).json()
        assert result["counting"]["total"] == 1
        assert (result["visible"], result["in_region"]) == (3, 1)
        flags = sorted((v["box"][0], v["in_region"]) for v in result["vehicles"])
        assert [inside for _, inside in flags] == [True, False, False]
        assert metrics["current"] == {"visible": 3, "in_region": 1}
        assert metrics["by_direction"] == {"forward": 1, "reverse": 0}
        assert metrics["by_class"] == {
            "bicycle": 0,
            "car": 1,
            "motorcycle": 0,
            "bus": 0,
            "truck": 0,
            "three_wheeler": 0,
            "van": 0,
        }
        assert metrics["minutes"][0]["max_visible"] == 1  # minutes describe the region
        reconciles(result["counting"])

        reply = drive.send(type="configure", lines=[ACROSS])["counting"]  # removes the region
        assert (reply["regions"], reply["total"], reply["revision"]) == ([], 0, 2)
        socket.send_json({"type": "stop"})
        socket.receive_json()
    after = api.client.get(path, headers=auth(token)).json()
    assert after["current"] == {"visible": 0, "in_region": 0}


@pytest.mark.parametrize(
    ("setup", "code"),
    [
        ({"lines": [ACROSS], "regions": [corners((0, 0), (1, 1))]}, "invalid_regions"),
        (
            {"lines": [ACROSS], "regions": [corners((0, 0), (1, 1), (1, 0), (0, 1))]},
            "invalid_regions",
        ),
        ({"lines": [ACROSS], "regions": [corners((0, 0), (1.1, 0), (1, 1))]}, "invalid_regions"),
        ({"lines": [ACROSS], "regions": [LEFT] * 5}, "invalid_regions"),
        ({"lines": [ACROSS], "regions": [{**LEFT, "extra": 1}]}, "invalid_regions"),
        ({"lines": [ACROSS], "regions": [corners((0, 0), (1, 0), (1, 0.4))]}, "invalid_lines"),
    ],
)
def test_invalid_regions_are_refused_and_counting_goes_on(api, detector, counting, setup, code):
    token, _ = counting
    response = api.client.post("/api/v1/sessions", json=setup, headers=auth(token))
    assert (response.status_code, response.json()["code"]) == (422, "invalid_request")
    with api.stream(*counting) as socket:
        drive = Drive(socket, detector)
        reply = drive.send(type="configure", **setup)
        assert (reply["type"], reply["code"]) == ("config_error", code)
        result = drive.down()
    assert (result["counting"]["total"], result["counting"]["revision"]) == (1, 1)


def test_the_largest_allowed_setup_fits_in_one_message(api, detector, counting):
    """Four lines and four regions of twelve points, with the longest names."""
    name = "\u8def" * 78
    ring = [
        (0.5 + 0.4 * math.cos(i * math.pi / 6), 0.5 + 0.4 * math.sin(i * math.pi / 6))
        for i in range(12)
    ]
    regions = [corners(*ring, name=f"{name}{i}") for i in range(4)]
    lines = [
        {**ACROSS, "name": f"{name}{i}", "forward_name": f"{name}A", "reverse_name": f"{name}B"}
        for i in range(4)
    ]
    with api.stream(*counting) as socket:
        drive = Drive(socket, detector)
        socket.send_text(
            json.dumps(
                {"type": "configure", "lines": lines, "regions": regions}, ensure_ascii=False
            )
        )
        reply = socket.receive_json()
        assert (reply["type"], len(reply["counting"]["regions"])) == ("counting", 4)
        assert drive.down()["counting"]["total"] == 4


def test_event_ids_are_unique_across_resets_and_reconnects(api, detector, counting):
    events = []
    with api.stream(*counting) as socket:
        drive = Drive(socket, detector)

        def pass_by():
            for bottom in range(150, 400, 25):
                events.extend(drive.frame(car(bottom))["counting"]["events"])
            for _ in range(15):
                drive.frame()

        pass_by()
        pass_by()
        drive.send(type="reset")
        pass_by()
    with api.stream(*counting) as socket:
        drive = Drive(socket, detector)
        pass_by()
    numbers = [e["event_id"].removeprefix(f"{counting[1]}:") for e in events]
    assert numbers == ["1:1", "1:2", "2:1", "2:2"]


def test_a_turned_camera_does_not_create_a_crossing(api, detector, counting):
    with api.stream(*counting) as socket:
        drive = Drive(socket, detector)
        # The box stays at the same pixels: below the line at first, above it in the taller picture.
        for _ in range(5):
            drive.frame(car(270))
        for _ in range(5):
            socket.send_bytes(packet(drive.next, jpeg=make_jpeg(480, 640)))
            drive.next += 1
            result = socket.receive_json()
    assert result["type"] == "result" and result["counting"]["total"] == 0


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
            "type", "session_id", "resumed", "next_frame_id", "min_captured_ms", "max_width",
            "max_bytes",
        } <= ready.keys()  # fmt: skip
        socket.send_bytes(packet(0))
        assert {
            "type", "session_id", "frame_id", "captured_ms", "inference_ms", "processing_ms",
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
        corners = [{"x": 0.1234, "y": 0.1}, {"x": 0.9, "y": 0.1}, {"x": 0.9, "y": 0.9}]
        crossed = [corners[0], corners[2], corners[1], {"x": 0.1234, "y": 0.9}]
        for points, answer in ((crossed, "config_error"), (corners, "counting")):
            region = {"name": "My driveway", "points": points}
            assert drive.send(type="configure", lines=[ACROSS], regions=[region])["type"] == answer
        drive.down()
    logs = "".join(capfd.readouterr())
    assert "stream_connected" in logs
    assert "town" not in logs and "Main road" not in logs
    assert "driveway" not in logs and "0.1234" not in logs
