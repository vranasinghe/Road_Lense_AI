"""Shared fixtures. FakeDetector is MOCKED inference.

test_model_inference.py uses the real model.
"""

import os
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import cv2
import numpy as np
import pytest
from alembic import command
from fastapi.testclient import TestClient
from private_postgres import private_postgres
from pydantic import SecretStr
from sqlalchemy import text

from app.api import create_app, stream
from app.core.config import Settings
from app.repositories.database import alembic_config, make_engine
from app.repositories.history import HistoryStore
from app.services.frames import HEADER
from app.vision.interface import DETECTION_FLOOR, Inference, StageTimes
from app.vision.models import BASELINE, DEFAULT_CLASSES, describe, map_classes
from app.vision.types import Detection, VehicleClass

COCO_NAMES = {0: "person", 1: "bicycle", 2: "car", 3: "motorcycle", 5: "bus", 7: "truck"}


class FakeDetector:
    device = "cpu"
    details = describe(
        Path("yolo26n.pt"),
        BASELINE.sha256,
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
        reconnect_grace_s=30,
        workspaces_per_minute=1000,
        connections_per_minute=1000,
        requests_per_minute=100_000,
        upload_dir=tmp_path / "uploads",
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


@pytest.fixture(scope="session")
def database():
    """An empty PostgreSQL of our own, with every migration applied."""
    try:
        with private_postgres() as url:
            migrate(url, "head")
            yield url
    except FileNotFoundError:
        if os.environ.get("CI"):
            raise
        pytest.skip("PostgreSQL is not installed")


def migrate(url, revision):
    engine = make_engine(url)
    config = alembic_config()
    with engine.connect() as connection:
        config.attributes["connection"] = connection
        (command.downgrade if revision == "base" else command.upgrade)(config, revision)
        connection.commit()
    engine.dispose()


@pytest.fixture
def store(database):
    store = HistoryStore(database)
    yield store
    with store.engine.begin() as connection:
        for table in ("workspaces", "model_versions", "deletions"):
            connection.execute(text(f"TRUNCATE {table} CASCADE"))
    store.close()


@pytest.fixture
def saved_api(detector, settings, database, store):
    """The whole server with a database. It saves every 0.1 s."""
    settings = settings.model_copy(
        update={"database_url": SecretStr(database), "save_interval_s": 0.1}
    )
    with TestClient(create_app(settings, lambda _: detector)) as client:
        until(lambda: client.app.state.recorder.available)
        yield Api(client)
        detector.gate.set()


def until(check, seconds=10):
    deadline = time.monotonic() + seconds
    while not (value := check()):
        assert time.monotonic() < deadline, "it never happened"
        time.sleep(0.02)
    return value
