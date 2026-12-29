"""Real YOLO26n inference on real, openly licensed photos, through the real endpoint.

The vehicles below were marked by hand on the photos, so these tests show that boxes land on real
vehicles. A few chosen vehicles in six photos are NOT a measure of accuracy.
"""

import json
from io import BytesIO
from pathlib import Path

import cv2
import numpy as np
import pytest
from conftest import auth
from fastapi.testclient import TestClient
from PIL import Image

from app.api import create_app
from app.core.config import Settings
from app.vision.detector import DeviceUnavailableError, VehicleDetector, load_detector
from app.vision.models import BASELINE, ClassMappingError
from app.vision.types import VehicleClass

SAMPLES = Path(__file__).parents[2] / "data" / "samples"
NAMES = [
    s["name"]
    for s in json.loads((Path(__file__).parent / "samples.json").read_text("utf-8"))["samples"]
]
settings = Settings()
pytestmark = [
    pytest.mark.model,
    pytest.mark.skipif(not settings.weights_path.is_file(), reason="run scripts/fetch_weights.py"),
]
needs_samples = pytest.mark.skipif(
    not all((SAMPLES / f"{name}.jpg").is_file() for name in NAMES),
    reason="run scripts/fetch_samples.py",
)

# photo, input size, class, box marked by hand (left, top, right, bottom; 0 to 1)
MARKED = [
    ("chiangmai", 640, "car", (0.18, 0.78, 0.29, 0.95)),
    ("chiangmai", 640, "motorcycle", (0.73, 0.79, 0.766, 0.90)),
    ("taipei", 640, "bus", (0.18, 0.71, 0.33, 0.88)),
    ("taipei", 640, "car", (0.60, 0.865, 0.68, 0.96)),
    ("cyclists", 640, "bicycle", (0.29, 0.54, 0.39, 0.825)),
    ("bangkok", 1280, "car", (0.07, 0.83, 0.25, 1.0)),
    ("motorway", 1280, "truck", (0.205, 0.80, 0.433, 0.93)),
]


@pytest.fixture(scope="module")
def detector():
    return VehicleDetector(settings.weights_path, settings.weights_sha256, "cpu", 640)


@pytest.fixture(scope="module")
def post(detector):
    with TestClient(create_app(settings, lambda _: detector)) as client:
        token = client.post("/api/v1/workspaces").json()["token"]

        def send(data, **params):
            headers = {**auth(token), "Content-Type": "image/jpeg"}
            response = client.post(
                "/api/v1/detections", content=data, headers=headers, params=params
            )
            assert response.status_code == 200, response.text
            return response.json()

        yield send


def encode(frame):
    ok, data = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 95])
    assert ok
    return data.tobytes()


def photo(name, longest=1920):
    frame = cv2.imread(str(SAMPLES / f"{name}.jpg"))
    scale = longest / max(frame.shape[:2])
    return cv2.resize(frame, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)


def bus_photo():
    from ultralytics.utils import ASSETS

    return cv2.imread(str(ASSETS / "bus.jpg"))


def overlap(a, b):
    """Intersection over union."""
    width = min(a[2], b[2]) - max(a[0], b[0])
    height = min(a[3], b[3]) - max(a[1], b[1])
    if width <= 0 or height <= 0:
        return 0.0
    shared = width * height
    areas = sum((x[2] - x[0]) * (x[3] - x[1]) for x in (a, b))
    return shared / (areas - shared)


@needs_samples
@pytest.mark.parametrize(("name", "size", "kind", "marked"), MARKED)
def test_boxes_land_on_vehicles_marked_by_hand(post, name, size, kind, marked):
    found = post(encode(photo(name)), image_size=size)["detections"]
    best = max((overlap(d["box"], marked) for d in found if d["class_name"] == kind), default=0)
    assert best > 0.65


@needs_samples
def test_one_photo_with_several_classes(post):
    found = post(encode(photo("chiangmai")))["detections"]
    assert {d["class_name"] for d in found} == {"car", "motorcycle"}
    assert {(d["class_name"], d["class_id"]) for d in found} == {("car", 2), ("motorcycle", 3)}
    only = post(encode(photo("chiangmai")), classes="motorcycle")["detections"]
    assert only == [
        {**d, "frame_id": only[0]["frame_id"]} for d in found if d["class_name"] == "motorcycle"
    ]


@needs_samples
@pytest.mark.parametrize("name", ["arusha", "bangkok", "chiangmai", "taipei"])
def test_original_camera_files_are_accepted(post, name):
    data = (SAMPLES / f"{name}.jpg").read_bytes()
    body = post(data)
    assert body["detections"]
    with Image.open(BytesIO(data)) as original:
        assert (body["width"], body["height"]) == original.size


@needs_samples
def test_empty_road(post):
    road = photo("cyclists")
    empty = road[:, int(road.shape[1] * 0.56) :]  # the road beyond the riders
    assert post(encode(empty))["detections"] == []


def test_photo_of_people_has_no_vehicles(post):
    from ultralytics.utils import ASSETS

    assert post((ASSETS / "zidane.jpg").read_bytes())["detections"] == []


@pytest.mark.parametrize(
    ("height", "width", "top", "left"),
    [(1080, 810, 0, 0), (1080, 2400, 0, 1500), (2400, 810, 1200, 0), (1300, 1700, 57, 333)],
)
def test_coordinates_follow_the_picture_whatever_its_shape(post, height, width, top, left):
    """The same bus on a wide, tall or offset canvas must be found at the matching pixels."""
    bus = bus_photo()
    [alone] = post(encode(bus), confidence=0.5)["detections"]
    canvas = np.full((height, width, 3), 114, np.uint8)
    canvas[top : top + 1080, left : left + 810] = bus
    body = post(encode(canvas), confidence=0.5)
    assert (body["width"], body["height"]) == (width, height)
    [found] = body["detections"]
    pixels = np.array(found["box"]) * [width, height, width, height]
    expected = np.array(alone["box"]) * [810, 1080, 810, 1080] + [left, top, left, top]
    assert np.abs(pixels - expected).max() < 20  # the model itself moves edges by a few pixels


def test_rotated_phone_photo_gives_upright_boxes(post):
    upright = Image.fromarray(cv2.cvtColor(bus_photo(), cv2.COLOR_BGR2RGB))
    exif = Image.Exif()
    exif[274] = 6  # stored on its side; viewers turn it clockwise
    out = BytesIO()
    upright.rotate(90, expand=True).save(out, "JPEG", quality=95, exif=exif)
    body = post(out.getvalue(), confidence=0.5)
    assert (body["width"], body["height"]) == (810, 1080)
    [expected] = post(encode(bus_photo()), confidence=0.5)["detections"]
    [found] = body["detections"]
    assert found["class_name"] == "bus" and overlap(found["box"], expected["box"]) > 0.95


def test_resizing_keeps_the_aspect_ratio(detector):
    seen = []
    handle = detector._model.predictor.model.register_forward_pre_hook(
        lambda _, args: seen.append(tuple(args[0].shape))
    )
    try:
        detector.infer(np.zeros((720, 1280, 3), np.uint8), 640)
        detector.infer(np.zeros((1280, 720, 3), np.uint8), 640)
    finally:
        handle.remove()
    # 640 x 360 and 360 x 640, padded to a multiple of 32
    assert seen == [(1, 3, 384, 640), (1, 3, 640, 384)]


def test_stage_times_are_measured(detector):
    result = detector.infer(bus_photo())
    assert min(result.times.preprocess, result.times.inference, result.times.postprocess) > 0
    assert result.times.inference > result.times.preprocess


def test_threshold_is_applied(detector):
    frame = bus_photo()
    [bus] = detector.infer(frame, confidence=0.5).detections
    assert detector.infer(frame, confidence=min(bus.confidence + 0.01, 0.99)).detections == []


def test_mapping_is_checked_against_the_loaded_model():
    def load(classes):
        return load_detector(settings.weights_path, BASELINE.sha256, "cpu", 320, classes)

    with pytest.raises(ClassMappingError, match="van"):
        load({"van": VehicleClass.CAR})
    cars_only = load({"car": VehicleClass.CAR})
    assert cars_only.infer(bus_photo(), 640).detections == []
    with pytest.raises(ValueError, match="none of these"):
        cars_only.infer(bus_photo(), classes=[VehicleClass.BUS])


def test_without_a_gpu_auto_uses_the_cpu_and_cuda_is_refused(monkeypatch):
    monkeypatch.setattr("torch.cuda.is_available", lambda: False)
    assert load_detector(settings.weights_path, BASELINE.sha256, "auto", 320).device == "cpu"
    with pytest.raises(DeviceUnavailableError):
        load_detector(settings.weights_path, BASELINE.sha256, "cuda", 320)


def test_a_file_that_is_not_a_model_fails_to_load(tmp_path):
    import hashlib

    path = tmp_path / "broken.pt"
    path.write_bytes(b"not a model")
    with TestClient(
        create_app(
            Settings(
                weights_path=path,
                weights_sha256=hashlib.sha256(b"not a model").hexdigest(),
                device="cpu",
            )
        )
    ) as client:
        ready = client.get("/health/ready")
        assert (ready.status_code, ready.json()["reason"]) == (503, "load_failed")
        assert client.get("/health/live").status_code == 200
