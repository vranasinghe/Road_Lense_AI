import asyncio
import json
import time

import pytest
from conftest import JPEG, auth, make_jpeg, packet
from starlette.websockets import WebSocketDisconnect

from app.api import stream
from app.api.stream import LiveConnection
from app.services.frames import HEADER, MAX_JPEG_BYTES
from app.services.processor import FrameProcessor
from app.services.registry import Session, SessionStatus
from app.tracking.tracker import SessionTracker


def close_code(socket):
    with pytest.raises(WebSocketDisconnect) as caught:
        while True:
            socket.receive_json()
    return caught.value.code


def wait_until(condition, timeout=3):
    end = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < end, "condition not met in time"
        time.sleep(0.01)


def session_of(api, token, session_id):
    return api.registry.get(api.registry.authenticate(token), session_id)


@pytest.fixture
def opened(api):
    token = api.workspace()
    return token, api.session(token, image_size=320)


def test_frame_gives_a_tracked_result(api, detector, opened):
    with api.stream(*opened) as socket:
        ready = socket.receive_json()
        assert (ready["type"], ready["session_id"], ready["resumed"]) == (
            "ready",
            opened[1],
            False,
        )
        socket.send_bytes(packet(0, 12.5))
        result = socket.receive_json()
    assert result["type"] == "result"
    assert (result["session_id"], result["frame_id"], result["captured_ms"]) == (opened[1], 0, 12.5)
    assert result["processing_ms"] >= result["inference_ms"] >= 0
    [vehicle] = result["vehicles"]
    assert (vehicle["id"], vehicle["class"]) == (1, "car")
    assert vehicle["confidence"] == pytest.approx(0.9, abs=1e-3)
    assert vehicle["box"] == pytest.approx([0.1, 0.1, 0.2, 0.2], abs=1e-3)
    assert detector.sizes == [320]


def test_empty_detections_give_an_empty_result(api, detector, opened):
    detector.detections = []
    with api.stream(*opened) as socket:
        socket.receive_json()
        socket.send_bytes(packet(0))
        assert socket.receive_json()["vehicles"] == []


def test_bad_frame_does_not_end_the_stream(api, opened):
    with api.stream(*opened) as socket:
        socket.receive_json()
        socket.send_bytes(packet(0, jpeg=b"junk"))
        error = socket.receive_json()
        assert (error["type"], error["frame_id"], error["code"]) == ("frame_error", 0, "bad_image")
        socket.send_bytes(packet(1))
        assert socket.receive_json()["type"] == "result"


@pytest.mark.parametrize("second", [packet(5, 900), packet(6, 500), packet(4, 900)])
def test_repeated_or_older_frames_are_rejected(api, opened, second):
    with api.stream(*opened) as socket:
        socket.receive_json()
        socket.send_bytes(packet(5, 500))
        socket.receive_json()
        socket.send_bytes(second)
        assert socket.receive_json()["code"] == "out_of_order"


def test_flood_keeps_only_the_newest_waiting_frame(api, detector, opened):
    detector.gate.clear()
    with api.stream(*opened) as socket:
        socket.receive_json()
        socket.send_bytes(packet(0))
        assert detector.entered.acquire(timeout=3)
        for frame_id in range(1, 11):
            socket.send_bytes(packet(frame_id))
        dropped = [socket.receive_json() for _ in range(9)]
        assert [(m["frame_id"], m["code"]) for m in dropped] == [
            (n, "superseded") for n in range(1, 10)
        ]
        detector.gate.set()
        assert [socket.receive_json()["frame_id"] for _ in range(2)] == [0, 10]
    assert len(detector.sizes) == 2


def test_inference_failure_is_reported_then_fatal(api, detector, opened):
    detector.error = RuntimeError("secret detail")
    with api.stream(*opened) as socket:
        socket.receive_json()
        for frame_id in range(4):
            socket.send_bytes(packet(frame_id))
            message = socket.receive_json()
            assert message["code"] == "inference_failed"
            assert "secret" not in json.dumps(message)
        socket.send_bytes(packet(4))
        assert close_code(socket) == 1011


def test_stop_completes_and_releases_the_session(api, opened):
    with api.stream(*opened) as socket:
        socket.receive_json()
        socket.send_bytes(packet(0))
        socket.receive_json()
        socket.send_json({"type": "stop", "dropped_frames": 4})
        ended = socket.receive_json()
        assert (ended["type"], ended["session_id"], ended["status"]) == (
            "ended",
            opened[1],
            "completed",
        )
        assert close_code(socket) == 1000
    session = session_of(api, *opened)
    assert (session.tracker, session.disconnect, api.registry.live_count) == (None, None, 0)
    body = api.client.get(f"/api/v1/sessions/{opened[1]}", headers=auth(opened[0])).json()
    assert (body["processed_frames"], body["dropped_frames"]) == (1, 4)


def test_reconnect_resumes_ids_and_sequence(api, opened):
    with api.stream(*opened) as socket:
        socket.receive_json()
        socket.send_bytes(packet(0))
        socket.receive_json()
    wait_until(lambda: session_of(api, *opened).disconnect is None)
    with api.stream(*opened) as socket:
        ready = socket.receive_json()
        assert (ready["resumed"], ready["next_frame_id"]) == (True, 1)
        socket.send_bytes(packet(1))
        assert socket.receive_json()["vehicles"][0]["id"] == 1


def test_closed_page_frees_its_slot_at_once(api, opened):
    """Browsers close with 1001 when a page goes away, sometimes without sending "stop"."""
    with api.stream(*opened) as socket:
        socket.receive_json()
        socket.close(1001)
        session = session_of(api, *opened)
        wait_until(lambda: session.status is SessionStatus.COMPLETED)
    assert (session.tracker, api.registry.live_count) == (None, 0)


def test_closed_page_does_not_end_a_session_taken_over_by_another(api, opened):
    with api.stream(*opened) as old:
        old.receive_json()
        with api.stream(*opened) as new:
            assert new.receive_json()["resumed"] is True
            old.close(1001)
            new.send_bytes(packet(0))
            assert new.receive_json()["type"] == "result"
            assert session_of(api, *opened).status is SessionStatus.RUNNING


def test_stop_counts_even_if_the_last_result_cannot_be_delivered(settings, detector):
    """The page sends "stop" and disappears while its last frame is being processed."""

    class VanishingSocket:
        def __init__(self):
            self.result_failed = asyncio.Event()

        messages = iter(
            [
                {"type": "websocket.receive", "bytes": packet(0)},
                {"type": "websocket.receive", "text": '{"type":"stop","dropped_frames":2}'},
            ]
        )

        async def receive(self):
            message = next(self.messages)
            if "text" in message:
                await self.result_failed.wait()
                await asyncio.sleep(0.01)
            return message

        async def send_text(self, _):
            self.result_failed.set()
            raise WebSocketDisconnect(1006)

    session = Session("workspace", "name", 320)
    session.tracker = SessionTracker()
    processor = FrameProcessor(detector)

    async def scenario():
        return await LiveConnection(VanishingSocket(), session, processor, settings).run()

    try:
        assert asyncio.run(scenario()) is True
    finally:
        processor.close()
    assert session.dropped_frames == 2


def test_disconnected_session_is_released_after_grace(api, opened):
    with api.stream(*opened) as socket:
        socket.receive_json()
    session = session_of(api, *opened)
    wait_until(lambda: session.disconnect is None)
    session.disconnected_at -= 31
    wait_until(lambda: session.status is SessionStatus.INTERRUPTED)  # the background sweep
    assert session.tracker is None


def test_a_closing_page_can_end_its_lost_session(api, opened):
    token, session_id = opened
    with api.stream(*opened) as socket:
        socket.receive_json()
    session = session_of(api, *opened)
    wait_until(lambda: session.disconnect is None)  # lost, so its place is still held
    assert api.registry.live_count == 1
    url = f"/api/v1/sessions/{session_id}/end"
    stranger = {"Authorization": f"Bearer {api.workspace()}"}
    assert api.client.post(url, headers=stranger).status_code == 404
    assert session.status is SessionStatus.RUNNING
    for _ in range(2):  # the stream may have ended it already
        answer = api.client.post(url, headers={"Authorization": f"Bearer {token}"})
        assert answer.status_code == 204
    assert session.status is SessionStatus.COMPLETED
    assert api.registry.live_count == 0


def test_disconnect_during_inference_leaves_nothing_behind(api, detector, opened):
    detector.gate.clear()
    with api.stream(*opened) as socket:
        socket.receive_json()
        socket.send_bytes(packet(0))
        assert detector.entered.acquire(timeout=3)
    session = session_of(api, *opened)
    wait_until(lambda: session.disconnect is None)
    detector.gate.set()
    with api.stream(*opened) as socket:
        assert socket.receive_json()["resumed"] is True
        socket.send_bytes(packet(1))
        assert socket.receive_json()["frame_id"] == 1


def test_second_connection_takes_over(api, opened):
    with api.stream(*opened) as old:
        old.receive_json()
        with api.stream(*opened) as new:
            assert new.receive_json()["resumed"] is True
            assert close_code(old) == 4409
            new.send_bytes(packet(0))
            assert new.receive_json()["type"] == "result"


def test_two_sessions_have_separate_ids(api):
    one, two = [(t := api.workspace(), api.session(t)) for _ in range(2)]
    with api.stream(*one) as a, api.stream(*two) as b:
        a.receive_json()
        b.receive_json()
        for frame_id in range(3):
            for socket, (_, session_id) in ((a, one), (b, two)):
                socket.send_bytes(packet(frame_id))
                result = socket.receive_json()
                assert result["session_id"] == session_id
                assert [v["id"] for v in result["vehicles"]] == [1]
    assert session_of(api, *one).tracker is not session_of(api, *two).tracker


def test_twenty_connection_cycles_leave_no_trackers(api):
    token = api.workspace()
    for _ in range(20):
        with api.stream(token, api.session(token)) as socket:
            socket.receive_json()
            socket.send_bytes(packet(0))
            socket.receive_json()
            socket.send_json({"type": "stop"})
            socket.receive_json()
    assert api.registry.live_count == 0


def test_server_full(api):
    sessions = [(t := api.workspace(), api.session(t)) for _ in range(3)]
    with api.stream(*sessions[0]) as a, api.stream(*sessions[1]) as b:
        a.receive_json()
        b.receive_json()
        with api.stream(*sessions[2]) as c:
            assert close_code(c) == 4429
        a.send_bytes(packet(0))
        assert a.receive_json()["type"] == "result"


def test_wrong_token_and_wrong_workspace(api, opened):
    with api.stream("wrong", opened[1]) as socket:
        assert close_code(socket) == 4401
    with api.stream(api.workspace(), opened[1]) as socket:
        assert close_code(socket) == 4404


def test_finished_session_cannot_restart(api, opened):
    with api.stream(*opened) as socket:
        socket.receive_json()
        socket.send_json({"type": "stop"})
        socket.receive_json()
    with api.stream(*opened) as socket:
        assert close_code(socket) == 4409


def test_foreign_origin_is_refused(api, opened):
    url = f"/api/v1/ws/live/{opened[1]}"
    with (
        pytest.raises(WebSocketDisconnect),
        api.client.websocket_connect(url, headers={"Origin": "https://evil.example"}),
    ):
        pass


def test_start_message_must_be_first(api, opened):
    with api.client.websocket_connect(f"/api/v1/ws/live/{opened[1]}") as socket:
        socket.send_bytes(packet(0))
        assert close_code(socket) == 4400


@pytest.mark.parametrize(
    ("send", "code"),
    [
        (lambda s: s.send_bytes(b"\x00" * 4), 4400),
        (lambda s: s.send_text("{}"), 4400),
        (lambda s: s.send_text("x" * 9000), 4413),
        (lambda s: s.send_bytes(HEADER.pack(0, 0) + b"\x00" * (MAX_JPEG_BYTES + 1)), 4413),
    ],
)
def test_protocol_violations_close_the_connection(api, opened, send, code):
    with api.stream(*opened) as socket:
        socket.receive_json()
        send(socket)
        assert close_code(socket) == code


def test_message_rate_is_limited(api, settings, opened):
    settings.max_messages_per_s = 5
    with api.stream(*opened) as socket:
        socket.receive_json()
        for frame_id in range(12):
            socket.send_bytes(packet(frame_id))
        assert close_code(socket) == 4400


def test_frames_faster_than_the_session_allows_are_refused(api, monkeypatch):
    monkeypatch.setattr(stream, "FRAME_BURST_S", 1)
    token = api.workspace()
    with api.stream(token, api.session(token, max_fps=5)) as socket:
        assert socket.receive_json()["max_fps"] == 5
        answers = []
        for frame_id in range(9):
            socket.send_bytes(packet(frame_id))
            answers.append(socket.receive_json())
        assert [a["type"] for a in answers[:5]] == ["result"] * 5
        assert {a["code"] for a in answers[6:]} == {"rate_limited"}
        assert [a["frame_id"] for a in answers] == list(range(9))


def test_heartbeat_is_answered_but_does_not_replace_video(api, settings, opened):
    settings.idle_timeout_s = 0.4
    with api.stream(*opened) as socket:
        assert socket.receive_json()["heartbeat_ms"] == 5000
        for sent in range(3):
            socket.send_json({"type": "ping", "sent_ms": sent})
            pong = socket.receive_json()
            assert (pong["type"], pong["sent_ms"]) == ("pong", sent)
            time.sleep(0.1)
        assert close_code(socket) == 4408


def test_an_old_protocol_version_is_told_which_one_is_needed(api, opened):
    with api.client.websocket_connect(f"/api/v1/ws/live/{opened[1]}") as socket:
        socket.send_json({"type": "start", "version": 1, "token": opened[0]})
        closed = socket.receive()
        assert (closed["code"], closed["reason"]) == (4400, "protocol version 2 required")


def test_open_connections_are_bounded_and_released(api, settings, opened):
    settings.max_live_connections = 2
    url = f"/api/v1/ws/live/{opened[1]}"
    with api.client.websocket_connect(url), api.client.websocket_connect(url):
        with api.client.websocket_connect(url) as third:
            assert close_code(third) == 4429
    until = time.monotonic() + 5
    while api.client.app.state.live_connections and time.monotonic() < until:
        time.sleep(0.01)
    assert api.client.app.state.live_connections == 0


def test_the_result_states_the_size_of_the_picture_it_describes(api, opened):
    with api.stream(*opened) as socket:
        socket.receive_json()
        socket.send_bytes(packet(0, jpeg=make_jpeg(320, 640)))
        result = socket.receive_json()
        assert (result["width"], result["height"]) == (320, 640)


def test_silent_connections_are_closed(api, settings, opened):
    settings.start_timeout_s = settings.idle_timeout_s = 0.05
    with api.client.websocket_connect(f"/api/v1/ws/live/{opened[1]}") as socket:
        assert close_code(socket) == 4400
    settings.start_timeout_s = 5
    with api.stream(*opened) as socket:
        socket.receive_json()
        assert close_code(socket) == 4408


def test_frames_and_tokens_are_never_logged_or_written(api, opened, capfd, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with api.stream(*opened) as socket:
        socket.receive_json()
        socket.send_bytes(packet(0, jpeg=b"junk"))
        socket.receive_json()
        socket.send_bytes(packet(1, jpeg=JPEG))
        socket.receive_json()
        socket.send_json({"type": "stop"})
        socket.receive_json()
    output = "".join(capfd.readouterr())
    assert opened[1] in output  # the session is logged
    assert opened[0] not in output
    assert "JFIF" not in output
    assert "testclient" not in output  # the client address
    assert list(tmp_path.iterdir()) == []
