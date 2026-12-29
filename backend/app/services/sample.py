"""One invented session, so that the history page can be tried without a camera.

It is stored with the source "sample", which every screen and every CSV row shows. No model is
named, because none saw it.
"""

import math
import random
import uuid
from datetime import UTC, datetime, timedelta

from app.analytics.alerts import Alert
from app.analytics.congestion import Level
from app.analytics.counting.counter import Crossing, Direction
from app.analytics.minutes import MinuteRecord
from app.analytics.quality import Issue
from app.analytics.traffic import MINUTE_MS
from app.repositories.records import EventRecord, PeriodRecord, SessionBatch
from app.vision.types import VehicleClass

LENGTH = 180  # minutes
GAP = range(95, 110)  # nothing observed
QUIET = range(20, 27)  # observed, and no vehicle crossed
FPS = 10
CLASSES = {
    VehicleClass.CAR: 70,
    VehicleClass.MOTORCYCLE: 14,
    VehicleClass.TRUCK: 8,
    VehicleClass.BUS: 5,
    VehicleClass.BICYCLE: 3,
}


def sample_id(workspace_id: str) -> str:
    """One for each workspace, so asking twice adds nothing."""
    return str(uuid.uuid5(uuid.UUID(workspace_id), "roadlens-sample"))


def make_sample(workspace_id: str, token_hash: bytes, now: datetime) -> SessionBatch:
    dice = random.Random(7)  # noqa: S311 - the same data every time
    session_id = sample_id(workspace_id)
    start = now.astimezone(UTC).replace(second=0, microsecond=0) - timedelta(minutes=LENGTH)
    first = round(start.timestamp() / 60)
    minutes: list[MinuteRecord] = []
    events: list[EventRecord] = []
    for n in range(LENGTH):
        if n in GAP:
            continue
        busy = math.exp(-(((n - 140) / 18) ** 2))
        amount = 0 if n in QUIET else round(dice.gauss(6 + 14 * busy, 1.5))
        minute = MinuteRecord(first + n, MINUTE_MS, round(FPS * 60))
        times = sorted(dice.uniform(0, MINUTE_MS) for _ in range(max(0, amount)))
        for at in times:
            clock = minute.index * MINUTE_MS + at
            crossing = Crossing(
                number=len(events) + 1,
                captured_ms=n * MINUTE_MS + at,
                line=0,
                direction=dice.choices(tuple(Direction), (55, 45))[0],
                vehicle_class=dice.choices(tuple(CLASSES), tuple(CLASSES.values()))[0],
                class_share=round(dice.uniform(0.7, 1), 3),
                crossed_ms=n * MINUTE_MS + at,
                within_ms=100,
                track_id=0,
            )
            minute.directions[crossing.direction] += 1
            minute.classes[crossing.vehicle_class] += 1
            event_id = f"{session_id}:1:{crossing.number}"
            events.append(EventRecord(event_id, 1, crossing, clock))
        visible = 0 if n in QUIET else 1 + 7 * busy
        minute.vehicle_ms = visible * MINUTE_MS
        minute.max_visible = math.ceil(visible)
        level = (
            Level.HEAVY
            if busy > 0.75
            else Level.MODERATE
            if busy > 0.45
            else Level.LIGHT
            if busy > 0.15
            else Level.FREE_FLOW
        )
        minute.level_ms[level] = MINUTE_MS  # type: ignore[assignment]
        minute.score_ms = 0.8 * busy * MINUTE_MS
        if 60 <= n < 66:
            minute.issue_ms[Issue.LOW_FPS] = MINUTE_MS  # type: ignore[assignment]
        minutes.append(minute)
    heavy = [m.index - first for m in minutes if m.level_ms[Level.HEAVY]]
    began = heavy[0] * MINUTE_MS
    alert = Alert(
        1, began + 30_000, began, Level.HEAVY, (heavy[-1] + 1) * MINUTE_MS + 15_000, "recovered"
    )
    line = {
        "a": {"x": 0.1, "y": 0.6},
        "b": {"x": 0.9, "y": 0.6},
        "name": "Sample line",
        "forward_name": "Northbound",
        "reverse_name": "Southbound",
    }
    region = {
        "points": [{"x": x, "y": y} for x, y in ((0.1, 0.3), (0.9, 0.3), (0.9, 0.95), (0.1, 0.95))],
        "name": "Sample road",
    }
    period = PeriodRecord(1, [line], [region], {}, None, 0, minutes, [alert])
    return SessionBatch(
        id=session_id,
        workspace_id=workspace_id,
        token_hash=token_hash,
        name="Sample session",
        source="sample",
        status="completed",
        image_size=640,
        max_fps=FPS,
        processed_frames=sum(m.processed_frames for m in minutes),
        dropped_frames=0,
        duration_ms=round(LENGTH * MINUTE_MS),
        lost_records=0,
        created_at=start,
        started_at=start,
        ended_at=start + timedelta(minutes=LENGTH),
        save_number=1,
        origin_ms=0.0,
        clock_offset_ms=start.timestamp() * 1000,
        periods=[period],
        events=events,
    )
