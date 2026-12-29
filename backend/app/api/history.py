"""Saved history: what was observed in earlier sessions, and in running ones up to the last save."""

import asyncio
import base64
import binascii
import json
import re
from datetime import UTC, datetime
from functools import lru_cache
from typing import Annotated, Any, Literal
from uuid import UUID
from zoneinfo import ZoneInfo, available_timezones

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import AfterValidator, AwareDatetime, BaseModel, Field

from app.analytics.congestion import LEVELS, Level
from app.analytics.counting.counter import Direction
from app.api.http import CurrentWorkspace, OptionalRecorder
from app.api.schemas import CalibrationModel, LineModel, RegionModel
from app.repositories.reads import (
    MAX_EXPORT_BUCKETS,
    Bucket,
    DateRange,
    HistoryReader,
    Interval,
    StoredSession,
    bucket_start,
)
from app.services.export import to_csv
from app.services.recorder import HistoryUnavailableError, Recorder
from app.services.registry import SessionNotFoundError
from app.services.sample import make_sample, sample_id
from app.vision.types import VehicleClass

router = APIRouter(prefix="/api/v1/history")

HistorySource = Literal["camera", "upload", "sample"]
Coverage = Literal["missing", "partial", "complete"]
MAX_ALERTS = 1000


def get_history(recorder: OptionalRecorder) -> Recorder:
    if recorder is None:
        raise HistoryUnavailableError
    return recorder


History = Annotated[Recorder, Depends(get_history)]


def get_reader(history: History) -> HistoryReader:
    return HistoryReader(history.store.engine)


Reader = Annotated[HistoryReader, Depends(get_reader)]


@lru_cache(maxsize=1)
def _zones() -> frozenset[str]:
    return frozenset(available_timezones())


def _known_zone(name: str) -> str:
    if name not in _zones():
        raise ValueError("unknown time zone")
    return name


TimeZone = Annotated[
    str,
    Query(max_length=64, description="IANA name, such as Asia/Colombo"),
    AfterValidator(_known_zone),
]


def get_range(
    start: Annotated[
        AwareDatetime | None, Query(alias="from", description="Included; needs a UTC offset")
    ] = None,
    end: Annotated[AwareDatetime | None, Query(alias="to", description="Not included")] = None,
) -> DateRange:
    bounds = []
    for name, value in (("from", start), ("to", end)):
        if value is not None and not 1970 < value.year < 2200:
            raise HTTPException(422, f"{name} is out of range")
        bounds.append(None if value is None else value.astimezone(UTC))
    if bounds[0] is not None and bounds[1] is not None and bounds[0] >= bounds[1]:
        raise HTTPException(422, "from must be earlier than to")
    return DateRange(*bounds)


Range = Annotated[DateRange, Depends(get_range)]


async def get_session(
    session_id: UUID, history: History, reader: Reader, workspace: CurrentWorkspace
) -> StoredSession:
    """Access control for everything below: another visitor's session does not exist."""
    stored = await history.read(reader.session, workspace.id, str(session_id))
    if stored is None:
        raise SessionNotFoundError
    return stored


Stored = Annotated[StoredSession, Depends(get_session)]


# Answers


class HistorySession(BaseModel):
    id: UUID
    name: str
    source: HistorySource
    synthetic: bool = Field(description="Invented sample data, not real traffic")
    status: Literal["running", "completed", "interrupted", "cancelled", "failed"]
    started_at: datetime
    ended_at: datetime | None
    saved_at: datetime
    duration_ms: int
    model_version: str | None

    @classmethod
    def fields(cls, stored: StoredSession) -> dict[str, Any]:
        row = stored.row
        return {
            "id": row.id,
            "name": row.name,
            "source": row.source,
            "synthetic": row.source == "sample",
            "status": row.status,
            "started_at": row.started_at,
            "ended_at": row.ended_at,
            "saved_at": row.saved_at,
            "duration_ms": row.duration_ms,
            "model_version": stored.model.version if stored.model else None,
        }


class HistoryItem(HistorySession):
    crossings: int | None = Field(description="Null if nothing could be counted")


class HistoryList(BaseModel):
    sessions: list[HistoryItem]
    next_cursor: str | None = Field(description="Pass it as cursor for the next page")
    retention_days: int = Field(description="A session is deleted this long after it ended")


class ModelOut(BaseModel):
    name: str
    version: str
    sha256: str
    license: str | None


class PeriodOut(BaseModel):
    """One setup. Its counts are never compared with those of another line silently."""

    revision: int
    started_ms: int
    lines: list[LineModel]
    regions: list[RegionModel]
    speed: CalibrationModel | None
    settings: dict[str, Any]


class HistoryDetails(HistorySession):
    image_size: int
    max_fps: int
    app_version: str
    processed_frames: int
    dropped_frames: int
    lost_records: int = Field(description="Records that could not be saved. The counts lack them")
    created_at: datetime
    model: ModelOut | None
    periods: list[PeriodOut]


class Counts(BaseModel):
    coverage: Coverage = Field(description="missing: nothing was counted. It does not mean zero")
    observed_ms: int
    counted_ms: int = Field(description="Observed while a counting line existed")
    crossings: int | None
    forward: int | None
    reverse: int | None

    @classmethod
    def fields(cls, bucket: Bucket) -> dict[str, Any]:
        counted = bucket.counted
        return {
            "coverage": bucket.coverage,
            "observed_ms": bucket.observed_ms,
            "counted_ms": bucket.counted_ms,
            "crossings": bucket.crossings if counted else None,
            "forward": bucket.directions[Direction.FORWARD] if counted else None,
            "reverse": bucket.directions[Direction.REVERSE] if counted else None,
        }


class Summary(BaseModel):
    synthetic: bool
    observed_ms: int
    counted_ms: int
    crossings: int | None
    per_hour: float | None = Field(description="Null below one counted minute")
    average_visible: float | None
    max_visible: int
    congestion_level: Level | None = Field(description="The level that held longest")
    congestion_known_ms: int
    alerts: int
    quality_flags: list[str]
    lost_records: int


class SeriesPoint(Counts):
    start: datetime | None = Field(description="In the chosen time zone; null for a video file")
    position_ms: int | None = Field(description="In the video; null for a camera")


class Series(BaseModel):
    synthetic: bool
    interval: Interval
    timezone: str


class VolumePoint(SeriesPoint):
    classes: dict[VehicleClass, int] | None
    average_visible: float | None
    quality_flags: list[str]


class Volume(Series):
    points: list[VolumePoint]


class Share(BaseModel):
    count: int
    share: float | None


class VehicleDistribution(BaseModel):
    synthetic: bool
    crossings: int | None
    classes: dict[VehicleClass, Share] | None


class LineDirections(BaseModel):
    revision: int
    line: int
    name: str
    forward_name: str
    reverse_name: str
    forward: int
    reverse: int


class DirectionDistribution(BaseModel):
    synthetic: bool
    crossings: int | None
    directions: dict[Direction, Share] | None
    lines: list[LineDirections] = Field(description="Each line of each counting period")


class CongestionPoint(BaseModel):
    start: datetime | None
    position_ms: int | None
    level: Level | None = Field(description="Longest-held level; null if there was no estimate")
    score: float | None
    observed_ms: int
    known_ms: int = Field(description="Time with an estimate")
    level_ms: dict[Level, int]
    quality_flags: list[str]


class HistoryAlert(BaseModel):
    revision: int
    number: int
    peak: Level
    began_at: datetime | None
    raised_at: datetime | None
    ended_at: datetime | None
    began_ms: int
    raised_ms: int
    ended_ms: int | None
    end_reason: str | None


class CongestionHistory(Series):
    points: list[CongestionPoint]
    alerts: list[HistoryAlert]


# Lists


def _encode(stored: StoredSession) -> str:
    text = json.dumps([stored.row.started_at.isoformat(), str(stored.row.id)])
    return base64.urlsafe_b64encode(text.encode()).decode()


def _decode(cursor: str) -> tuple[datetime, str]:
    try:
        at, last_id = json.loads(base64.b64decode(cursor.encode(), b"-_", validate=True))
        started = datetime.fromisoformat(at)
        if started.tzinfo is None:
            raise ValueError
        return started.astimezone(UTC), str(UUID(last_id))
    except (ValueError, TypeError, AttributeError, OverflowError, binascii.Error) as error:
        raise HTTPException(422, "The cursor is not valid") from error


@router.get("/sessions")
async def list_sessions(
    history: History,
    reader: Reader,
    workspace: CurrentWorkspace,
    period: Range,
    source: HistorySource | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: Annotated[str | None, Query(max_length=200)] = None,
) -> HistoryList:
    """Newest first. A date range refers to the start of a session."""
    after = None if cursor is None else _decode(cursor)
    # One more than asked for shows whether there is a next page.
    found = await history.read(reader.sessions, workspace.id, period, source, limit + 1, after)
    page = found[:limit]
    return HistoryList(
        sessions=[
            HistoryItem(**HistoryItem.fields(x), crossings=total if counted or total else None)
            for x, total, counted in page
        ],
        next_cursor=_encode(page[-1][0]) if len(found) > limit else None,
        retention_days=history.retention_days,
    )


@router.post("/sample", status_code=201)
async def add_sample(history: History, reader: Reader, workspace: CurrentWorkspace) -> HistoryItem:
    """Add one invented session to try the page with. Asking again adds nothing."""
    batch = make_sample(workspace.id, workspace.token_hash, datetime.now(UTC))
    await history.save_now(batch)
    stored = await history.read(reader.session, workspace.id, sample_id(workspace.id))
    if stored is None:
        raise SessionNotFoundError
    total = await history.read(reader.total, stored, DateRange())
    return HistoryItem(**HistoryItem.fields(stored), crossings=total.crossings)


# One session


@router.get("/sessions/{session_id}")
async def details(stored: Stored, history: History, reader: Reader) -> HistoryDetails:
    row, model = stored.row, stored.model
    periods = await history.read(reader.periods, stored)
    return HistoryDetails(
        **HistoryDetails.fields(stored),
        image_size=row.image_size,
        max_fps=row.max_fps,
        app_version=row.app_version,
        processed_frames=row.processed_frames,
        dropped_frames=row.dropped_frames,
        lost_records=row.lost_records,
        created_at=row.created_at,
        model=None
        if model is None
        else ModelOut(
            name=model.name,
            version=model.version,
            sha256=model.weights_sha256,
            license=model.license,
        ),
        periods=[
            PeriodOut(
                revision=p.revision,
                started_ms=p.started_ms,
                lines=p.lines,
                regions=p.regions,
                settings=p.settings,
                speed=c
                and CalibrationModel(
                    first=c.first_line, second=c.second_line, distance_m=c.distance_m
                ),
            )
            for p, c in periods
        ],
    )


@router.get("/sessions/{session_id}/summary")
async def summary(stored: Stored, history: History, reader: Reader, period: Range) -> Summary:
    total, alerts = await asyncio.gather(
        history.read(reader.total, stored, period), history.read(reader.alerts, stored)
    )
    raised = [a for a in alerts if _in_range(a.raised_at, period)]
    enough = total.counted_ms >= 60_000
    return Summary(
        synthetic=stored.row.source == "sample",
        observed_ms=total.observed_ms,
        counted_ms=total.counted_ms,
        crossings=total.crossings if total.counted else None,
        per_hour=total.crossings * 3_600_000 / total.counted_ms if enough else None,
        average_visible=total.average_visible,
        max_visible=total.max_visible,
        congestion_level=total.level,
        congestion_known_ms=total.known_ms,
        alerts=len(raised),
        quality_flags=sorted(total.flags),
        lost_records=stored.row.lost_records,
    )


def _in_range(at: datetime | None, period: DateRange) -> bool:
    if at is None:
        return not period
    return (period.start is None or at >= period.start) and (period.end is None or at < period.end)


def _place(stored: StoredSession, bucket: Bucket, zone: ZoneInfo) -> dict[str, Any]:
    if stored.on_clock:
        return {"start": bucket_start(bucket).astimezone(zone), "position_ms": None}
    return {"start": None, "position_ms": bucket.minute * 60_000}


@router.get("/sessions/{session_id}/volume")
async def volume(
    stored: Stored,
    history: History,
    reader: Reader,
    period: Range,
    interval: Interval = Interval.FIVE_MINUTES,
    timezone: TimeZone = "UTC",
) -> Volume:
    """Crossings in each interval. Intervals without observation are included, as missing."""
    zone = ZoneInfo(timezone)
    buckets = await history.read(reader.series, stored, interval, zone, period)
    return Volume(
        synthetic=stored.row.source == "sample",
        interval=interval,
        timezone=timezone,
        points=[
            VolumePoint(
                **VolumePoint.fields(b),
                **_place(stored, b, zone),
                classes=b.classes if b.counted else None,
                average_visible=b.average_visible,
                quality_flags=sorted(b.flags),
            )
            for b in buckets
        ],
    )


def _share(count: int, total: int) -> Share:
    return Share(count=count, share=count / total if total else None)


@router.get("/sessions/{session_id}/vehicles")
async def vehicles(
    stored: Stored, history: History, reader: Reader, period: Range
) -> VehicleDistribution:
    total = await history.read(reader.total, stored, period)
    return VehicleDistribution(
        synthetic=stored.row.source == "sample",
        crossings=total.crossings if total.counted else None,
        classes={k: _share(n, total.crossings) for k, n in total.classes.items()}
        if total.counted
        else None,
    )


@router.get("/sessions/{session_id}/directions")
async def directions(
    stored: Stored, history: History, reader: Reader, period: Range
) -> DirectionDistribution:
    total, counts, periods = await asyncio.gather(
        history.read(reader.total, stored, period),
        history.read(reader.line_counts, stored, period),
        history.read(reader.periods, stored),
    )
    sums: dict[tuple[int, int, str], int] = {}
    for c in counts:
        key = (c.revision, c.line, c.direction)
        sums[key] = sums.get(key, 0) + c.count
    return DirectionDistribution(
        synthetic=stored.row.source == "sample",
        crossings=total.crossings if total.counted else None,
        directions={k: _share(n, total.crossings) for k, n in total.directions.items()}
        if total.counted
        else None,
        lines=[
            LineDirections(
                revision=p.revision,
                line=i,
                name=line["name"],
                forward_name=line["forward_name"],
                reverse_name=line["reverse_name"],
                forward=sums.get((p.revision, i, "forward"), 0),
                reverse=sums.get((p.revision, i, "reverse"), 0),
            )
            for p, _ in periods
            for i, line in enumerate(p.lines)
        ],
    )


@router.get("/sessions/{session_id}/congestion")
async def congestion(
    stored: Stored,
    history: History,
    reader: Reader,
    period: Range,
    interval: Interval = Interval.FIVE_MINUTES,
    timezone: TimeZone = "UTC",
) -> CongestionHistory:
    zone = ZoneInfo(timezone)
    buckets, alerts = await asyncio.gather(
        history.read(reader.series, stored, interval, zone, period),
        history.read(reader.alerts, stored),
    )

    def local(at: datetime | None) -> datetime | None:
        return None if at is None else at.astimezone(zone)

    return CongestionHistory(
        synthetic=stored.row.source == "sample",
        interval=interval,
        timezone=timezone,
        points=[
            CongestionPoint(
                **_place(stored, b, zone),
                level=b.level,
                score=b.score,
                observed_ms=b.observed_ms,
                known_ms=b.known_ms,
                level_ms={level: b.level_ms[level] for level in LEVELS},
                quality_flags=sorted(b.flags),
            )
            for b in buckets
        ],
        alerts=[
            HistoryAlert(
                revision=a.revision,
                number=a.number,
                peak=a.peak,
                began_at=local(a.began_at),
                raised_at=local(a.raised_at),
                ended_at=local(a.ended_at),
                began_ms=a.began_ms,
                raised_ms=a.raised_ms,
                ended_ms=a.ended_ms,
                end_reason=a.end_reason,
            )
            for a in alerts
            if _in_range(a.raised_at, period)
        ],
    )


@router.get(
    "/sessions/{session_id}/export.csv",
    response_class=Response,
    responses={200: {"content": {"text/csv": {}}}},
)
async def export(
    stored: Stored,
    history: History,
    reader: Reader,
    period: Range,
    interval: Interval = Interval.MINUTE,
    timezone: TimeZone = "UTC",
) -> Response:
    """One row for each interval, missing ones included."""
    zone = ZoneInfo(timezone)

    def build() -> str:
        buckets = reader.series(stored, interval, zone, period, MAX_EXPORT_BUCKETS)
        return to_csv(stored, buckets, zone)

    text = await history.read(build)
    kind = "sample-" if stored.row.source == "sample" else ""
    name = f"roadlens-{kind}{re.sub('[^0-9a-f]', '', str(stored.row.id))[:8]}-{interval}.csv"
    return Response(
        text.encode(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{name}"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
