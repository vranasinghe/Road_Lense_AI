"""Shared fixtures. FakeDetector is MOCKED inference.

test_model_inference.py uses the real model.
"""

import threading
from contextlib import contextmanager
from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.api import create_app, stream
from app.core.config import Settings
from app.services.frames import HEADER
from app.vision.interface import DETECTION_FLOOR, Inference, StageTimes
from app.vision.models import DEFAULT_CLASSES, YOLO26N, describe, map_classes
from app.vision.types import Detection, VehicleClass

COCO_NAMES = {0: "person", 1: "bicycle", 2: "car", 3: "motorcycle", 5: "bus", 7: "truck"}


class FakeDetector:
    device = "cpu"
    details = describe(
        Path("yolo26n.pt"),
        YOLO26N.sha256,
        map_classes(COCO_NAMES, DEFAULT_CLASSES),
    )

    def __init__(self):
        self.detections = [Detection((64, 48, 128, 96), 0.9, VehicleClass.CAR, 2)]
        self.sizes = []
        self.error = None
        self.entered = threading.Semaphore(0)
        self.gate = threading.Event()
        self.gate.set()

    def detect(self, frame, image_size=None):
        self.sizes.append(image_size)
        self.entered.release()
        assert self.gate.wait(5)
        if self.error:
            raise self.error
        return self.detections

    def infer(self, frame, image_size=None, confidence=DETECTION_FLOOR, classes=None):
        self.shape = frame.shape
        found = [
            d
            for d in self.detect(frame, image_size)
            if d.confidence >= confidence and (classes is None or d.vehicle_class in classes)
        ]
        return Inference(found, StageTimes(1.0, 2.0, 0.5))


def make_jpeg(width=640, height=480):
    ok, data = cv2.imencode(".jpg", np.full((height, width, 3), 90, np.uint8))
    assert ok
    return data.tobytes()


JPEG = make_jpeg()


def packet(frame_id, captured_ms=None, jpeg=JPEG):
    return HEADER.pack(frame_id, frame_id * 100.0 if captured_ms is None else captured_ms) + jpeg


class Api:
    """Small client for the public API."""

    def __init__(self, client):
        self.client = client
        self.registry = client.app.state.registry

    def workspace(self):
        return self.client.post("/api/v1/workspaces").json()["token"]

    def session(self, token, **body):
        response = self.client.post("/api/v1/sessions", json=body, headers=auth(token))
        assert response.status_code == 201, response.text
        return response.json()["id"]

    @contextmanager
    def stream(self, token, session_id):
        with self.client.websocket_connect(f"/api/v1/ws/live/{session_id}") as socket:
            socket.send_json({"type": "start", "version": 2, "token": token})
            yield socket


def auth(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def detector():
    return FakeDetector()


@pytest.fixture
def settings(tmp_path):
    return Settings(
        reconnect_grace_s=30, workspaces_per_minute=1000, upload_dir=tmp_path / "uploads"
    )


@pytest.fixture(autouse=True)
def faster_than_real_time(monkeypatch):
    """Scripted drives send minutes of video in moments. test_stream.py tests the real limit."""
    monkeypatch.setattr(stream, "FRAME_BURST_S", 1000)


@pytest.fixture
def api(detector, settings):
    with TestClient(create_app(settings, lambda _: detector)) as client:
        yield Api(client)
        detector.gate.set()
