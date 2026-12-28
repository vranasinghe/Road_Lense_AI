"""Real YOLO26n inference. Skipped, visibly, when weights are not downloaded."""

import cv2
import numpy as np
import pytest
from conftest import Api, packet
from fastapi.testclient import TestClient

from roadlens.api import create_app
from roadlens.config import Settings
from roadlens.vision.detector import VehicleDetector
from roadlens.vision.types import VehicleClass

settings = Settings()
pytestmark = [
    pytest.mark.model,
    pytest.mark.skipif(not settings.weights_path.is_file(), reason="run scripts/fetch_weights.py"),
]


@pytest.fixture(scope="module")
def detector() -> VehicleDetector:
    return VehicleDetector(settings.weights_path, settings.weights_sha256, "cpu", 640)


def test_finds_the_bus_and_ignores_people(detector):
    from ultralytics.utils import ASSETS

    frame = cv2.imread(str(ASSETS / "bus.jpg"))
    confident = [d for d in detector.detect(frame) if d.confidence > 0.5]
    assert [d.vehicle_class for d in confident] == [VehicleClass.BUS]


def test_blank_frame_has_no_vehicles(detector):
    assert detector.detect(np.zeros((480, 640, 3), dtype=np.uint8)) == []


@pytest.mark.parametrize(
    "frame", [np.zeros((10, 10), np.uint8), np.zeros((0, 10, 3), np.uint8), np.zeros((9, 9, 3))]
)
def test_rejects_invalid_frames(detector, frame):
    with pytest.raises(ValueError, match="BGR"):
        detector.detect(frame)


@pytest.mark.parametrize("size", [320, 480, 640])
def test_resolution_can_change_per_call(detector, size):
    from ultralytics.utils import ASSETS

    frame = cv2.imread(str(ASSETS / "bus.jpg"))
    found = {d.vehicle_class for d in detector.detect(frame, size) if d.confidence > 0.5}
    assert found == {VehicleClass.BUS}


def test_real_model_through_the_live_stream(detector):
    """Real JPEG -> WebSocket -> YOLO26n -> ByteTrack -> JSON."""
    from ultralytics.utils import ASSETS

    photo = cv2.resize(cv2.imread(str(ASSETS / "bus.jpg")), (720, 960))
    ok, jpeg = cv2.imencode(".jpg", photo)
    assert ok
    with TestClient(create_app(settings, lambda _: detector)) as client:
        api = Api(client)
        token = api.workspace()
        with api.stream(token, api.session(token)) as socket:
            socket.receive_json()
            results = []
            for sequence in range(5):
                socket.send_bytes(packet(sequence, jpeg=jpeg.tobytes()))
                results.append(socket.receive_json())
    for result in results:
        [bus] = [v for v in result["vehicles"] if v["confidence"] > 0.5]
        assert (bus["class"], bus["id"]) == ("bus", results[0]["vehicles"][0]["id"])
        # The bus spans the photo's width and its upper middle.
        left, top, right, bottom = bus["box"]
        assert left < 0.1 and right > 0.9 and 0.15 < top < 0.3 and 0.6 < bottom < 0.8


def test_gpu_failure_falls_back_to_cpu(monkeypatch):
    from roadlens.vision import detector as module

    monkeypatch.setattr(
        module, "resolve_device", lambda requested: "cpu" if requested == "cpu" else "cuda:0"
    )
    loaded = module.load_detector(settings.weights_path, settings.weights_sha256, "auto", 320)
    assert loaded.device == "cpu"


def test_telemetry_and_auto_install_are_off(detector):
    from ultralytics import utils

    assert utils.ONLINE is False
    assert utils.AUTOINSTALL is False


@pytest.mark.parametrize("size", [320, 640])
def test_real_model_counts_a_moving_picture_of_a_bus(detector, size):
    """Real YOLO26n -> ByteTrack -> counter on SYNTHETIC frames. This is not real-world accuracy."""
    from benchmark import crossing_jpegs

    from roadlens.counting.counter import Direction, LineCounter, observe
    from roadlens.counting.geometry import Line, Point
    from roadlens.vision.tracker import SessionTracker

    counter = LineCounter([Line(Point(0.5, 0.1), Point(0.5, 0.95))], 0.01)
    tracker = SessionTracker()
    crossings = []
    for index, jpeg in list(enumerate(crossing_jpegs()))[::2]:
        frame = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
        now = index * 1000 / 30
        vehicles = tracker.update(detector.detect(frame, size), (720, 1280), now)
        crossings += counter.update(now, observe(vehicles, 1280, 720), 1280 / 720)
    # It drives right first, which is toward the left-hand side of a line drawn downward.
    assert [c.direction for c in crossings] == [Direction.REVERSE, Direction.FORWARD]
    if size == 640:  # at 320 the model takes the bus for a truck while only part of it is in view
        assert {c.vehicle_class for c in crossings} == {VehicleClass.BUS}
