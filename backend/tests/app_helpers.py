"""Sessions for tests that need no server. The crossings are invented."""

import dataclasses
import uuid
from datetime import UTC, datetime

from app.analytics.counting.counter import Crossing, Direction
from app.analytics.counting.geometry import Line, Point
from app.repositories.records import ModelRef
from app.services.journal import Journal
from app.services.registry import Session, SessionStatus, Source
from app.vision.types import VehicleClass

MODEL = ModelRef("yolo26n", "yolo26n-v8.4.0", "ab" * 32, "AGPL-3.0")
LINE = Line(Point(0.1, 0.5), Point(0.9, 0.5), "Main road", "Toward town", "Away")
START = datetime(2026, 3, 1, 10, 0, tzinfo=UTC)


def crossing(number, captured_ms=0.0, direction=Direction.FORWARD, kind=VehicleClass.CAR, line=0):
    return Crossing(number, captured_ms, line, direction, kind, 1.0, captured_ms, 0.0, 40 + number)


class Scripted(Session):
    def end(self):
        self.status = SessionStatus.COMPLETED
        self.ended_at = datetime.now(UTC)


def new_session(
    workspace_id=None, token_hash=b"t" * 32, uses_clock=True, clock=None, start=START, **fields
):
    fields = {"name": "Test", "image_size": 640, "lines": (LINE,), **fields}
    session = Scripted(workspace_id or str(uuid.uuid4()), **fields)
    if not uses_clock:
        session.source = Source.UPLOAD
    session.begin()
    session.started_at = session.created_at = start
    session.journal = Journal(token_hash, uses_clock, MODEL, clock or start.timestamp)
    session.numbers = 0
    return session


def play(session, first, last, crossings=0, **details):
    """Ten frames a second from one second to another, with crossings spread over them."""
    frames = range(round(first * 10), round(last * 10))
    due = {frames[(i * len(frames)) // crossings] for i in range(crossings)}
    if session.numbers and session.journal._periods.get(session.revision) is None:
        session.numbers = 0  # numbers start again with each counting period
    for frame in frames:
        found = []
        if frame in due:
            session.numbers += 1
            found = [crossing(session.numbers, frame * 100.0, **details)]
        session.processed_frames += 1
        session.journal.record(session, frame * 100.0, found)
    session.duration_ms = last * 1000


def saved(store, session):
    batch = session.journal.take(session)
    assert store.save(batch)
    return batch


def renumbered(batch, **changes):
    return dataclasses.replace(batch, **changes)
