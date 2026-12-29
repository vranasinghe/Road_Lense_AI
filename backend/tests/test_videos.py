"""Uploaded video. The clips are SYNTHETIC. The detector finds a white rectangle, not vehicles."""

import asyncio
import subprocess
import threading
import time
from pathlib import Path

import cv2
import numpy as np
import pytest
from conftest import Api, FakeDetector, auth, packet, until
from fastapi.testclient import TestClient

from app.api import create_app
from app.services import videos as module
from app.services.videos import VideoError, VideoReader
from app.vision import video_decoder
from app.vision.types import Detection, VehicleClass
from app.vision.video_decoder import FrameSampler

FIXTURES = Path(__file__).parent / "fixtures"
LINE = {"name": "Road", "a": {"x": 0, "y": 0.5}, "b": {"x": 1, "y": 0.5}}
WIDTH, HEIGHT, FPS = 320, 240, 30


def write_clip(path, tops, fps=FPS, size=(WIDTH, HEIGHT)):
    """A white 60x40 rectangle whose top edge is at each given height; None leaves it out."""
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"VP80"), fps, size)
    assert writer.isOpened()
    for top in tops:
        image = np.zeros((size[1], size[0], 3), np.uint8)
        if top is not None:
            cv2.rectangle(image, (130, top), (190, top + 40), (255, 255, 255), -1)
        writer.write(image)
    writer.release()
    return path.read_bytes()


@pytest.fixture(scope="session")
def crossing(tmp_path_factory):
    """Down across the middle, away, then down again: two crossings in four seconds."""
    down = list(range(10, 190, 3))
    path = tmp_path_factory.mktemp("clips") / "crossing.webm"
    return write_clip(path, down + [None] * 45 + down)


class RectangleDetector(FakeDetector):
    def detect(self, frame, image_size=None):
        super().detect(frame, image_size)
        rows, columns = np.nonzero(frame[:, :, 0] > 128)
        if len(rows) < 200:
            return []
        box = tuple(float(v) for v in (columns.min(), rows.min(), columns.max(), rows.max()))
        return [Detection(box, 0.9, VehicleClass.CAR, 2)]


@pytest.fixture
def detector():
    return RectangleDetector()


@pytest.fixture
def folder(settings):
    return settings.upload_folder


def send(api, token, session_id, data, kind="video/webm"):
    return api.client.post(
        f"/api/v1/sessions/{session_id}/video",
        content=data,
        headers={**auth(token), "Content-Type": kind},
    )


def progress(api, token, session_id):
    return api.client.get(f"/api/v1/sessions/{session_id}/video", headers=auth(token)).json()


def finished(api, token, session_id, timeout=20):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        state = progress(api, token, session_id)
        if state["stage"] == "finished":
            return state
        time.sleep(0.02)
    raise AssertionError(state)


def files(folder):
    return list(folder.glob("*"))


@pytest.fixture
def new(api):
    token = api.workspace()
    return lambda **body: (token, api.session(token, source="upload", **body))


def hold(detector):
    """Stop the analysis inside its next frame."""
    while detector.entered.acquire(blocking=False):
        pass
    detector.gate.clear()
    assert detector.entered.acquire(timeout=10)


# The whole path


def test_counts_crossings_at_their_time_in_the_video(api, new, crossing, folder):
    token, session_id = new(lines=[LINE])
    response = send(api, token, session_id, crossing)
    assert response.status_code == 202, response.text
    assert response.json()["received_bytes"] == len(crossing)
    state = finished(api, token, session_id)
    assert (state["status"], state["reason"], state["ended_early"]) == ("completed", None, False)
    assert state["counting"]["total"] == 2
    assert {c["direction"] for c in state["counting"]["totals"]} == {"forward"}
    assert (state["width"], state["height"], state["analysed_frames"]) == (WIDTH, HEIGHT, 165)
    assert state["skipped_frames"] == 0
    # The video's own clock, although the analysis took a fraction of that time.
    assert state["position_ms"] == pytest.approx(164 * 1000 / FPS, abs=2)
    assert state["counting"]["observed_ms"] == pytest.approx(164 * 1000 / FPS, abs=2)
    assert state["latest"] is None
    assert files(folder) == []


def test_three_runs_are_identical(api, new, crossing):
    runs = []
    for _ in range(3):
        token, session_id = new(lines=[LINE])
        send(api, token, session_id, crossing)
        state = finished(api, token, session_id)
        runs.append({k: v for k, v in state.items() if k != "session_id"})
    assert runs[0] == runs[1] == runs[2]


def test_progress_shows_a_real_frame_with_its_time(api, new, crossing, detector):
    token, session_id = new(lines=[LINE])
    send(api, token, session_id, crossing)
    hold(detector)
    state = progress(api, token, session_id)
    assert (state["status"], state["stage"]) == ("running", "running")
    latest = state["latest"]
    if latest is not None:
        frame = round(latest["video_ms"] * FPS / 1000)
        assert latest["video_ms"] == pytest.approx(frame * 1000 / FPS, abs=1)
        assert latest["video_ms"] == state["position_ms"]
    detector.gate.set()
    assert finished(api, token, session_id)["status"] == "completed"


def test_the_sampling_rate_is_applied_and_reported(api, new, crossing):
    token, session_id = new(lines=[LINE], max_fps=10)
    send(api, token, session_id, crossing)
    state = finished(api, token, session_id)
    assert (state["analysed_frames"], state["skipped_frames"]) == (55, 110)


# Cancelling and failures. The file must be gone every time.


def test_cancel_stops_at_once_and_deletes_the_file(api, new, crossing, detector, folder):
    token, session_id = new(lines=[LINE])
    send(api, token, session_id, crossing)
    hold(detector)
    assert len(files(folder)) == 1
    url = f"/api/v1/sessions/{session_id}/cancel"
    response = api.client.post(url, headers=auth(token))
    assert (response.status_code, response.json()["status"]) == (202, "cancelled")
    assert files(folder) == []
    counted = response.json()["analysed_frames"]
    detector.gate.set()
    time.sleep(0.2)
    assert progress(api, token, session_id)["analysed_frames"] == counted
    assert api.client.post(url, headers=auth(token)).status_code == 409
    token, session_id = new(lines=[LINE])  # the worker is free again
    send(api, token, session_id, crossing)
    assert finished(api, token, session_id)["status"] == "completed"


def test_deleting_the_workspace_stops_its_video(api, new, crossing, detector, folder):
    token, session_id = new(lines=[LINE])
    send(api, token, session_id, crossing)
    hold(detector)
    deleted = api.client.delete("/api/v1/workspaces/current", headers=auth(token))
    assert deleted.status_code == 204
    assert files(folder) == []
    detector.gate.set()


def test_an_inference_failure_ends_the_video(api, new, crossing, detector, folder):
    detector.error = RuntimeError("C:/secret/path")
    token, session_id = new(lines=[LINE])
    send(api, token, session_id, crossing)
    state = finished(api, token, session_id)
    assert (state["status"], state["reason"]) == ("failed", "analysis_failed")
    assert "secret" not in str(state)
    assert files(folder) == []


def test_slow_analysis_is_stopped(api, new, crossing, detector, folder):
    api.client.app.state.videos._time_limit_s = 1
    detector.gate.clear()
    token, session_id = new(lines=[LINE])
    send(api, token, session_id, crossing)
    time.sleep(1.2)
    detector.gate.set()
    assert finished(api, token, session_id)["reason"] == "analysis_timeout"
    assert files(folder) == []


def test_shutdown_and_startup_leave_no_files(settings, detector, crossing, folder):
    folder.mkdir(parents=True)
    (folder / "video-left-by-a-crash").write_bytes(b"x")
    with TestClient(create_app(settings, lambda _: detector)) as client:
        assert files(folder) == []
        api = Api(client)
        token = api.workspace()
        session_id = api.session(token, source="upload")
        send(api, token, session_id, crossing)
        hold(detector)
        assert len(files(folder)) == 1
        threading.Timer(0.2, detector.gate.set).start()
    assert files(folder) == []


def test_the_sweeper_removes_only_old_files(api, folder, monkeypatch):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "video-new").write_bytes(b"x")
    service = api.client.app.state.videos
    service._swept -= 1000
    service.sweep()
    assert len(files(folder)) == 1
    monkeypatch.setattr(module, "MAX_FILE_AGE_S", -1)
    service._swept -= 1000
    service.sweep()
    assert files(folder) == []


# Checks before analysis


@pytest.mark.parametrize(
    ("data", "kind", "status", "code"),
    [
        (b"not a video", "video/mp4", 415, "unsupported_video"),
        (b"#EXTM3U\n#EXTINF:1,\n/etc/passwd\n", "video/mp4", 415, "unsupported_video"),
        (b"\0\0\0\x18ftypisom" + b"\0" * 500, "video/mp4", 422, "bad_video"),
        ((FIXTURES / "variable-rate.mp4").read_bytes()[:900], "video/mp4", 422, "bad_video"),
        ((FIXTURES / "mpeg4.mp4").read_bytes(), "video/mp4", 415, "unsupported_video"),
        ((FIXTURES / "hevc.mp4").read_bytes(), "video/webm", 415, "unsupported_video"),
        (b"", "video/mp4", 415, "unsupported_video"),
        (b"x", "text/html", 415, "unsupported_video"),
    ],
)
def test_unusable_files_are_refused_with_a_reason(api, new, folder, data, kind, status, code):
    token, session_id = new()
    response = send(api, token, session_id, data, kind)
    assert (response.status_code, response.json()["code"]) == (status, code)
    assert files(folder) == []
    if kind != "text/html":
        assert progress(api, token, session_id)["reason"] == code


def test_size_is_limited_whatever_the_header_says(api, new, folder, monkeypatch):
    monkeypatch.setattr(module, "MAX_VIDEO_BYTES", 1000)
    monkeypatch.setattr("app.api.videos.MAX_VIDEO_BYTES", 1000)
    token, session_id = new()
    assert send(api, token, session_id, b"x" * 1001).status_code == 413  # by Content-Length
    response = send(api, token, session_id, iter([b"x" * 600, b"x" * 600]))  # sent in chunks
    assert (response.status_code, response.json()["code"]) == (413, "video_too_large")
    assert files(folder) == []


def test_dimensions_and_length_are_limited(api, new, tmp_path):
    wide = write_clip(tmp_path / "wide.webm", [10, 20], size=(2048, 240))
    token, session_id = new()
    assert send(api, token, session_id, wide).json()["code"] == "bad_video_dimensions"
    long = write_clip(tmp_path / "long.webm", [10] * 320, fps=1)
    token, session_id = new()
    assert send(api, token, session_id, long).json()["code"] == "video_too_long"


def test_length_is_enforced_while_decoding(tmp_path, monkeypatch):
    """The stated length can be missing or false."""
    write_clip(tmp_path / "clip.webm", [10] * 90)
    capture = cv2.VideoCapture(str(tmp_path / "clip.webm"), cv2.CAP_FFMPEG)
    monkeypatch.setattr(video_decoder, "MAX_DURATION_MS", 1000)
    found = list(video_decoder.frames(capture, (WIDTH, HEIGHT), (WIDTH, HEIGHT), 30))
    assert found[-1][0] == video_decoder.TOO_LONG
    assert len(found) < 35


# Permission and limits


def test_only_the_owner_can_reach_a_video(api, new, crossing, detector):
    token, session_id = new()
    stranger = api.workspace()
    assert send(api, stranger, session_id, crossing).status_code == 404
    send(api, token, session_id, crossing)
    for method, path in (("GET", "video"), ("POST", "cancel"), ("GET", "metrics")):
        url = f"/api/v1/sessions/{session_id}/{path}"
        assert api.client.request(method, url, headers=auth(stranger)).status_code == 404
        assert api.client.request(method, url).status_code == 401


def test_states_that_do_not_fit_are_refused(api, new, crossing):
    token, session_id = new()
    for method, path in (("GET", "video"), ("POST", "cancel")):  # nothing uploaded yet
        url = f"/api/v1/sessions/{session_id}/{path}"
        assert api.client.request(method, url, headers=auth(token)).status_code == 409
    camera = api.session(token)
    assert send(api, token, camera, crossing).status_code == 409
    send(api, token, session_id, crossing)
    finished(api, token, session_id)
    assert send(api, token, session_id, crossing).status_code == 409  # one video per session


def test_a_video_session_has_no_live_stream(api, new):
    with api.stream(*new()) as socket:
        assert socket.receive()["code"] == 4404


def test_the_number_of_held_videos_is_bounded(api, crossing, detector, folder):
    detector.gate.clear()
    owners = []
    for ahead in (0, 1, 2):
        token = api.workspace()
        session_id = api.session(token, source="upload")
        assert send(api, token, session_id, crossing).status_code == 202
        owners.append((token, session_id))
        if ahead:
            assert progress(api, token, session_id)["videos_ahead"] == ahead
    assert len(files(folder)) == 3
    for token in (api.workspace(), owners[0][0]):
        body = {"source": "upload"}
        refused = api.client.post("/api/v1/sessions", json=body, headers=auth(token))
        assert refused.status_code == 429
    detector.gate.set()
    for owner in owners:
        assert finished(api, *owner)["status"] == "completed"
    assert files(folder) == []


def test_live_sessions_keep_working_during_a_video(api, new, crossing, detector):
    token, session_id = new(lines=[LINE])
    camera = api.session(token)
    with api.stream(token, camera) as socket:
        assert socket.receive_json()["type"] == "ready"
        send(api, token, session_id, crossing)
        for frame_id in range(20):
            socket.send_bytes(packet(frame_id))
            result = socket.receive_json()
            assert (result["type"], result["frame_id"]) == ("result", frame_id)
            assert result["counting"]["total"] == 0  # the video's crossings stay with the video
    assert finished(api, token, session_id)["counting"]["total"] == 2


def test_a_video_gives_way_only_while_someone_is_live(api, new, crossing, monkeypatch):
    pauses = []
    sleep = asyncio.sleep

    async def record(seconds, *rest):
        if seconds < 0.5:  # not the sweeper's
            pauses.append(seconds)
        await sleep(0, *rest)

    monkeypatch.setattr(module.asyncio, "sleep", record)
    token, session_id = new(lines=[LINE])
    send(api, token, session_id, crossing)
    finished(api, token, session_id)
    assert pauses == []
    api.client.app.state.processor._last_live = time.monotonic() + 60
    token, session_id = new(lines=[LINE])
    send(api, token, session_id, crossing)
    assert finished(api, token, session_id)["counting"]["total"] == 2
    assert len(pauses) == 165


def test_names_paths_and_tokens_are_not_logged(api, new, crossing, folder, capfd):
    token, session_id = new(lines=[LINE])
    send(api, token, session_id, crossing)
    finished(api, token, session_id)
    output = "".join(capfd.readouterr())
    assert "video_finished" in output
    assert token not in output
    assert folder.name not in output
    assert "video-" not in output


# The decoder process


def read_all(name, max_fps=30):
    reader = VideoReader(FIXTURES / name, max_fps)
    try:
        info, found = reader.open(), []
        while (item := reader.read()) is not None:
            found.append(item)
        return info, found
    finally:
        reader.close()


def test_times_come_from_the_file_when_the_rate_varies():
    _, found = read_all("variable-rate.mp4")
    times = [round(time_ms) for _, time_ms in found]
    assert times[:3] == [0, 33, 67]
    assert times[-3:] == [1700, 1800, 1900]
    assert times == sorted(times)
    assert len(times) == 40


def test_stored_rotation_is_applied():
    info, found = read_all("rotated.mov")
    assert (info.width, info.height) == (96, 128)
    assert found[0][0].shape == (128, 96, 3)


def test_h265_is_accepted():
    assert len(read_all("hevc.mp4")[1]) == 10


@pytest.mark.parametrize(("max_fps", "count"), [(30, 30), (15, 15), (10, 10)])
def test_fast_video_is_thinned_evenly(max_fps, count):
    _, found = read_all("sixty.mp4", max_fps)
    times = np.array([time_ms for _, time_ms in found])
    assert len(times) == count
    assert np.diff(times) == pytest.approx(1000 / max_fps, abs=1)


@pytest.mark.parametrize(("source", "limit", "kept"), [(25, 30, 250), (30, 30, 300), (50, 30, 300)])
def test_sampler_keeps_slow_video_whole_and_bounds_fast_video(source, limit, kept):
    sampler = FrameSampler(limit)
    found = sum(sampler.keep(round(i * 1000 / source)) for i in range(source * 10))
    assert found == pytest.approx(kept, abs=1)


def test_a_killed_decoder_frees_its_reader():
    reader = VideoReader(FIXTURES / "variable-rate.mp4", 30)
    reader.open()
    reader.kill()
    with pytest.raises(VideoError):
        while reader.read() is not None:
            pass
    reader.close()
    assert reader._process.poll() is not None


def test_the_decoder_gets_no_settings(monkeypatch):
    seen = {}

    def popen(*_, env, **__):
        seen.update(env)
        raise OSError

    monkeypatch.setenv("ROADLENS_DATABASE_URL", "secret")
    monkeypatch.setattr(subprocess, "Popen", popen)
    with pytest.raises(OSError):
        VideoReader(FIXTURES / "sixty.mp4", 30)
    assert seen
    assert "ROADLENS_DATABASE_URL" not in seen


def test_large_video_is_reduced_like_a_live_picture(tmp_path):
    write_clip(tmp_path / "large.webm", [10, 20], size=(1080, 1920))
    reader = VideoReader(tmp_path / "large.webm", 30)
    info = reader.open()
    item = reader.read()
    reader.close()
    assert (info.width, info.height) == (1080, 1920)
    assert item is not None
    assert item[0].shape == (1280, 720, 3)


def test_a_video_is_saved_by_its_own_time_and_not_by_the_clock(saved_api, crossing):
    token = saved_api.workspace()
    session_id = saved_api.session(token, source="upload", lines=[LINE])
    assert send(saved_api, token, session_id, crossing).status_code == 202
    assert finished(saved_api, token, session_id)["counting"]["total"] == 2
    path = f"/api/v1/history/sessions/{session_id}"

    def get(end, **params):
        return saved_api.client.get(path + end, params=params, headers=auth(token))

    until(lambda: get("").status_code == 200 and get("").json()["status"] == "completed")
    (point,) = get("/volume", interval="1m").json()["points"]
    assert (point["start"], point["position_ms"], point["crossings"]) == (None, 0, 2)
    refused = get("/summary", **{"from": "2026-01-01T00:00:00Z"})
    assert (refused.status_code, refused.json()["code"]) == (422, "no_clock_time")
