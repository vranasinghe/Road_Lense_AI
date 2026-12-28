"""The single-image endpoint with MOCKED inference. Real inference: test_real_images.py."""

import threading

import pytest
from conftest import FakeDetector, auth, make_jpeg
from fastapi.testclient import TestClient

from app.api import create_app, detections
from app.core.config import Settings
from app.vision.preprocessing import MAX_IMAGE_BYTES
from app.vision.types import Detection, VehicleClass

URL = "/api/v1/detections"
JPEG = make_jpeg(640, 480)


@pytest.fixture
def post(api):
    token = api.workspace()

    def send(data=JPEG, kind="image/jpeg", **params):
        headers = {**auth(token), "Content-Type": kind}
        return api.client.post(URL, content=data, headers=headers, params=params)

    return send


def test_result_has_every_field(post):
    captured = "2026-12-29T08:30:00Z"
    response = post(frame_id="cam-1.42", captured_at=captured)
    assert response.status_code == 200
    body = response.json()
    assert body["detections"] == [
        {
            "frame_id": "cam-1.42",
            "class_id": 2,
            "class_name": "car",
            "confidence": 0.9,
            "box": [0.1, 0.1, 0.2, 0.2],
            "captured_at": captured,
            "model_version": "yolo26n-v8.4.0",
        }
    ]
    assert (body["width"], body["height"], body["image_size"]) == (640, 480, 640)
    times = body["times_ms"]
    assert (times["preprocess"], times["inference"], times["postprocess"]) == (1.0, 2.0, 0.5)
    assert times["total"] >= times["decode"] > 0


def test_frame_id_is_made_and_unknown_time_stays_null(post):
    first, second = post().json(), post().json()
    assert first["frame_id"] != second["frame_id"]
    assert first["frame_id"] == first["detections"][0]["frame_id"]
    assert first["captured_at"] is None is first["detections"][0]["captured_at"]


def test_no_vehicles_is_an_empty_list(post, detector):
    detector.detections = []
    response = post()
    assert (response.status_code, response.json()["detections"]) == (200, [])


def test_several_classes_and_filters(post, detector):
    box = (64, 48, 128, 96)
    detector.detections = [
        Detection(box, 0.9, VehicleClass.CAR, 2),
        Detection(box, 0.6, VehicleClass.BUS, 5),
        Detection(box, 0.3, VehicleClass.BICYCLE, 1),
        Detection(box, 0.2, VehicleClass.TRUCK, 7),
    ]

    def names(**params):
        return [d["class_name"] for d in post(**params).json()["detections"]]

    assert names() == ["car", "bus", "bicycle"]  # default threshold 0.25
    assert names(confidence=0.5) == ["car", "bus"]
    assert names(confidence=0.1) == ["car", "bus", "bicycle", "truck"]
    assert names(classes=["bus", "truck"], confidence=0.1) == ["bus", "truck"]


def test_default_threshold_can_be_configured(detector):
    with TestClient(create_app(Settings(image_confidence=0.95), lambda _: detector)) as client:
        token = client.post("/api/v1/workspaces").json()["token"]
        headers = {**auth(token), "Content-Type": "image/jpeg"}
        body = client.post(URL, content=JPEG, headers=headers).json()
    assert (body["confidence_threshold"], body["detections"]) == (0.95, [])


@pytest.mark.parametrize(
    ("data", "kind", "status", "code"),
    [
        (b"", "image/jpeg", 415, "unsupported_image"),
        (b"text", "image/jpeg", 415, "unsupported_image"),
        (JPEG, "image/gif", 415, "unsupported_image"),
        (JPEG, "", 415, "unsupported_image"),
        (JPEG[: len(JPEG) // 2], "image/jpeg", 422, "bad_image"),
        (make_jpeg(20, 20), "image/jpeg", 422, "bad_dimensions"),
        (bytes(MAX_IMAGE_BYTES + 1), "image/jpeg", 413, "image_too_large"),
    ],
)
def test_bad_images_never_reach_the_model(post, detector, data, kind, status, code):
    response = post(data, kind)
    assert (response.status_code, response.json()["code"]) == (status, code)
    assert detector.sizes == []


def test_size_limit_holds_without_a_content_length(post):
    response = post(iter([bytes(1024 * 1024)] * 9))
    assert (response.status_code, response.json()["code"]) == (413, "image_too_large")


@pytest.mark.parametrize(
    "params",
    [
        {"confidence": 0.01},
        {"confidence": "nan"},
        {"classes": "van"},
        {"classes": "three-wheeler"},
        {"image_size": 1000},
        {"frame_id": "bad id\n"},
        {"captured_at": "2026-12-29T08:30:00"},  # no time zone
    ],
)
def test_bad_parameters(post, params):
    assert post(**params).status_code == 422


def test_needs_a_workspace(api):
    response = api.client.post(URL, content=JPEG, headers={"Content-Type": "image/jpeg"})
    assert response.status_code == 401


def test_failed_inference_is_reported_and_the_next_image_works(post, detector):
    detector.error = RuntimeError("CUDA out of memory at C:/private")
    response = post()
    assert (response.status_code, response.json()["code"]) == (500, "inference_failed")
    assert "private" not in response.text
    detector.error = None
    assert post().status_code == 200


def test_one_image_at_a_time(post, detector):
    detector.gate.clear()
    replies = []
    first = threading.Thread(target=lambda: replies.append(post()))
    first.start()
    assert detector.entered.acquire(timeout=5)
    assert post().status_code == 429
    detector.gate.set()
    first.join(5)
    assert replies[0].status_code == 200
    assert post().status_code == 200


def test_model_not_loaded():
    def fail(_):
        raise RuntimeError

    with TestClient(create_app(Settings(), fail)) as client:
        token = client.post("/api/v1/workspaces").json()["token"]
        assert client.post(URL, content=JPEG, headers=auth(token)).status_code == 503


def test_endpoint_can_be_turned_off():
    with TestClient(create_app(Settings(image_endpoint=False), lambda _: FakeDetector())) as client:
        assert client.post(URL, content=JPEG).status_code == 404


def test_the_model_loads_once(settings):
    loads = []

    def factory(_):
        loads.append(1)
        return FakeDetector()

    with TestClient(create_app(settings, factory)) as client:
        token = client.post("/api/v1/workspaces").json()["token"]
        for _ in range(3):
            headers = {**auth(token), "Content-Type": "image/jpeg"}
            assert client.post(URL, content=JPEG, headers=headers).status_code == 200
    assert loads == [1]


def test_slow_upload_times_out(monkeypatch):
    import asyncio

    from fastapi import HTTPException
    from starlette.requests import Request

    async def never():
        await asyncio.sleep(10)

    monkeypatch.setattr(detections, "UPLOAD_TIMEOUT_S", 0.05)
    request = Request({"type": "http", "headers": []}, never)
    with pytest.raises(HTTPException) as caught:
        asyncio.run(detections.read_body(request))
    assert caught.value.status_code == 408


def test_model_endpoint_gives_provenance(api):
    body = api.client.get("/api/v1/model").json()
    assert (body["version"], body["license"]) == ("yolo26n-v8.4.0", "AGPL-3.0")
    assert body["source_url"].startswith("https://github.com/ultralytics/assets/")
    assert {"class_id": 7, "model_class": "truck", "vehicle_class": "truck"} in body["class_map"]
    assert body["evaluation"] is None


def test_images_and_tokens_are_never_logged_or_written(
    post, detector, capfd, tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    post(frame_id="private-frame")
    detector.error = RuntimeError("failed")
    post(frame_id="private-frame")
    logged = "".join(capfd.readouterr())
    assert "image_inference_failed" in logged
    assert "private-frame" not in logged and "Bearer" not in logged and "JFIF" not in logged
    assert list(tmp_path.iterdir()) == []
