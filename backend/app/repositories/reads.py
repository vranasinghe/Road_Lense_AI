"""Reading monitoring history. Every query names the workspace, so nobody reads another's data."""

import uuid
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any, cast
from zoneinfo import ZoneInfo

from sqlalchemy import ColumnElement, Engine, Row, func, select, tuple_

from app.analytics.congestion import LEVELS, Level
from app.analytics.counting.counter import Direction
from app.models.tables import (
    CalibrationRecord,
    CongestionAlert,
    CrossingEvent,
    ModelVersion,
    MonitoringSession,
    SourceConfiguration,
    TrafficAggregate,
)
from app.repositories.history import EPOCH, MINUTE
from app.vision.types import VehicleClass

MAX_BUCKETS = 1500
MAX_EXPORT_BUCKETS = 50_000
COMPLETE_SHARE = 0.9  # of an interval; anything less is shown as partly observed
MINUTE_MS = 60_000
A = TrafficAggregate


class Interval(StrEnum):
    MINUTE = "1m"
    FIVE_MINUTES = "5m"
    HOUR = "1h"

    @property
    def minutes(self) -> int:
        return {"1m": 1, "5m": 5, "1h": 60}[self.value]


class TooManyBucketsError(Exception):
    """The range holds too many intervals for one answer."""


class NoClockError(Exception):
    """A date range was asked of a video file, whose recording time is unknown."""


@dataclass(frozen=True, slots=True)
class DateRange:
    """Start included, end excluded."""

    start: datetime | None = None
    end: datetime | None = None

    def __bool__(self) -> bool:
        return self.start is not None or self.end is not None


@dataclass(slots=True)
class Bucket:
    """One interval. Time without observation is missing, which is not the same as no traffic."""

    minute: int  # since 1970 in UTC, or since the start of the video
    length: int  # minutes
    observed_ms: int = 0
    counted_ms: int = 0  # observed while a counting line existed
    vehicle_ms: int = 0
    max_visible: int = 0
    crossings: int = 0
    directions: dict[Direction, int] = field(default_factory=lambda: dict.fromkeys(Direction, 0))
    classes: dict[VehicleClass, int] = field(default_factory=lambda: dict.fromkeys(VehicleClass, 0))
    level_ms: dict[Level, int] = field(default_factory=lambda: dict.fromkeys(LEVELS, 0))
    score_ms: int = 0
    flags: set[str] = field(default_factory=set)

    @property
    def counted(self) -> bool:
        return self.counted_ms > 0 or self.crossings > 0

    @property
    def coverage(self) -> str:
        """Of the counts: missing, partial or complete."""
        if not self.counted:
            return "missing"
        share = self.counted_ms / (self.length * MINUTE_MS)
        return "complete" if share >= COMPLETE_SHARE else "partial"

    @property
    def known_ms(self) -> int:
        return sum(self.level_ms.values())

    @property
    def level(self) -> Level | None:
        """The level that held longest. On a tie, the more congested one."""
        if not self.known_ms:
            return None
        return max(LEVELS, key=lambda level: (self.level_ms[level], LEVELS.index(level)))

    @property
    def score(self) -> float | None:
        return self.score_ms / self.known_ms if self.known_ms else None

    @property
    def average_visible(self) -> float | None:
        return self.vehicle_ms / self.observed_ms if self.observed_ms else None


@dataclass(frozen=True, slots=True)
class StoredSession:
    row: MonitoringSession
    model: ModelVersion | None

    @property
    def on_clock(self) -> bool:
        return self.row.source != "upload"


@dataclass(frozen=True, slots=True)
class LineCount:
    revision: int
    line: int
    direction: str
    vehicle_class: str
    count: int


class HistoryReader:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def sessions(
        self,
        workspace_id: str,
        period: DateRange,
        source: str | None,
        limit: int,
        after: tuple[datetime, str] | None,
    ) -> list[tuple[StoredSession, int, int]]:
        """Newest first, with crossings and counted time. after is the last one already seen."""
        s = MonitoringSession
        query = select(s, ModelVersion).outerjoin(ModelVersion)
        query = query.where(s.workspace_id == uuid.UUID(workspace_id))
        if period.start is not None:
            query = query.where(s.started_at >= period.start)
        if period.end is not None:
            query = query.where(s.started_at < period.end)
        if source is not None:
            query = query.where(s.source == source)
        if after is not None:
            query = query.where(tuple_(s.started_at, s.id) < tuple_(after[0], uuid.UUID(after[1])))
        query = query.order_by(s.started_at.desc(), s.id.desc()).limit(limit)
        with self._engine.connect() as connection:
            found = [_session(row) for row in connection.execute(query)]
            sums = select(
                A.session_id,
                func.sum(A.crossings),
                func.coalesce(func.sum(A.observed_ms).filter(_counting()), 0),
            )
            sums = sums.join(SourceConfiguration).where(A.session_id.in_([x.row.id for x in found]))
            totals = {
                row[0]: (int(row[1]), int(row[2]))
                for row in connection.execute(sums.group_by(A.session_id))
            }
        return [(x, *totals.get(x.row.id, (0, 0))) for x in found]

    def session(self, workspace_id: str, session_id: str) -> StoredSession | None:
        s = MonitoringSession
        with self._engine.connect() as connection:
            row = connection.execute(
                select(s, ModelVersion)
                .outerjoin(ModelVersion)
                .where(s.id == uuid.UUID(session_id), s.workspace_id == uuid.UUID(workspace_id))
            ).first()
        return None if row is None else _session(row)

    # The methods below take a session that session() has already checked.

    def periods(self, stored: StoredSession) -> list[tuple[Row[Any], Row[Any] | None]]:
        """Each counting period, with its calibration."""
        c = CalibrationRecord.__table__
        with self._engine.connect() as connection:
            periods = connection.execute(
                select(SourceConfiguration.__table__)
                .where(SourceConfiguration.session_id == stored.row.id)
                .order_by(SourceConfiguration.revision)
            ).all()
            calibrations = {
                row.revision: row
                for row in connection.execute(select(c).where(c.c.session_id == stored.row.id))
            }
        return [(row, calibrations.get(row.revision)) for row in periods]

    def alerts(self, stored: StoredSession) -> list[Row[Any]]:
        a = CongestionAlert.__table__
        with self._engine.connect() as connection:
            query = select(a).where(a.c.session_id == stored.row.id)
            return list(connection.execute(query.order_by(a.c.revision, a.c.number).limit(1000)))

    def line_counts(self, stored: StoredSession, period: DateRange) -> list[LineCount]:
        """From the events themselves: the totals of a minute do not say which line."""
        e = CrossingEvent
        keys = (e.revision, e.line, e.direction, e.vehicle_class)
        query = select(*keys, func.count()).where(e.session_id == stored.row.id)
        if period and not stored.on_clock:
            raise NoClockError
        if period.start is not None:
            query = query.where(e.crossed_at >= _floor(period.start))
        if period.end is not None:
            query = query.where(e.crossed_at < _floor(period.end))
        with self._engine.connect() as connection:
            return [LineCount(*row) for row in connection.execute(query.group_by(*keys))]

    def total(self, stored: StoredSession, period: DateRange) -> Bucket:
        """Everything in the range as one bucket. Its length is that of the whole session."""
        total = Bucket(0, 0)
        for row in self._rows(stored, period, None):
            _add(total, row)
        return total

    def series(
        self,
        stored: StoredSession,
        interval: Interval,
        timezone: ZoneInfo,
        period: DateRange,
        limit: int = MAX_BUCKETS,
    ) -> list[Bucket]:
        """Every interval from the first to the last, including those with nothing observed."""
        # Clock hours begin at different minutes in zones such as UTC+5:30, and may change with the
        # season. Every present-day offset is a whole number of quarter hours.
        hours = interval is Interval.HOUR and stored.on_clock
        step = 15 if hours else interval.minutes

        def start_of(minute: int) -> int:
            if not hours:
                return minute - minute % step
            return minute - (EPOCH + minute * MINUTE).astimezone(timezone).minute

        first, last = self._bounds(stored, period)
        if first is None or last is None:
            return []
        if (last - first) // interval.minutes + 1 > limit:
            raise TooManyBucketsError
        slots, minute = {}, start_of(first)
        while minute <= last:
            slots[minute] = Bucket(minute, interval.minutes)
            minute = max(start_of(minute + interval.minutes), minute + step)
        for row in self._rows(stored, period, step):
            key = start_of(int(row.start))
            _add(slots.setdefault(key, Bucket(key, interval.minutes)), row)
        return [slots[key] for key in sorted(slots)]

    def _bounds(
        self, stored: StoredSession, period: DateRange
    ) -> tuple[int, int] | tuple[None, None]:
        """The first and last minute to show: the session, cut to the range asked for."""
        if period and not stored.on_clock:
            raise NoClockError
        with self._engine.connect() as connection:
            first, last = connection.execute(
                select(func.min(A.minute), func.max(A.minute)).where(A.session_id == stored.row.id)
            ).one()
        if first is None:
            return None, None
        if period.start is not None:
            first = max(first, (_floor(period.start) - EPOCH) // MINUTE)
        if period.end is not None:
            last = min(last, (_floor(period.end) - EPOCH) // MINUTE - 1)
        return (None, None) if first > last else (int(first), int(last))

    def _rows(
        self, stored: StoredSession, period: DateRange, step: int | None
    ) -> Iterator[Row[Any]]:
        names = ("observed_ms", "vehicle_ms", "crossings", "score_ms", *Direction, *VehicleClass)
        names += tuple(f"{level}_ms" for level in LEVELS)
        start = (A.minute - A.minute % step if step else func.min(0)).label("start")
        # 'a,b' joined and split again: PostgreSQL cannot add arrays of different lengths together.
        flags = func.string_agg(func.array_to_string(A.quality_flags, ","), ",")
        query = (
            select(
                start,
                *(func.coalesce(func.sum(getattr(A, name)), 0).label(name) for name in names),
                func.coalesce(func.max(A.max_visible), 0).label("max_visible"),
                func.coalesce(func.sum(A.observed_ms).filter(_counting()), 0).label("counted_ms"),
                flags.label("flags"),
            )
            .join(SourceConfiguration)
            .where(A.session_id == stored.row.id, *_within(stored, period))
        )
        if step:
            query = query.group_by(start).order_by(start)
        with self._engine.connect() as connection:
            yield from cast("list[Row[Any]]", connection.execute(query).all())


def _counting() -> ColumnElement[bool]:
    return SourceConfiguration.line_count > 0


def _floor(at: datetime) -> datetime:
    """Counts are kept by the minute, so a range means whole minutes for them all."""
    return at.replace(second=0, microsecond=0)


def _within(stored: StoredSession, period: DateRange) -> list[ColumnElement[bool]]:
    if period and not stored.on_clock:
        raise NoClockError
    start, end = period.start, period.end
    found = []
    if start is not None:
        found.append(A.minute >= (_floor(start) - EPOCH) // MINUTE)
    if end is not None:
        found.append(A.minute < (_floor(end) - EPOCH) // MINUTE)
    return found


def _add(bucket: Bucket, row: Row[Any]) -> None:
    bucket.observed_ms += int(row.observed_ms)
    bucket.counted_ms += int(row.counted_ms)
    bucket.vehicle_ms += int(row.vehicle_ms)
    bucket.score_ms += int(row.score_ms)
    bucket.crossings += int(row.crossings)
    bucket.max_visible = max(bucket.max_visible, row.max_visible)
    values = row._mapping
    for direction in Direction:
        bucket.directions[direction] += int(values[direction.value])
    for kind in VehicleClass:
        bucket.classes[kind] += int(values[kind.value])
    for level in LEVELS:
        bucket.level_ms[level] += int(values[f"{level}_ms"])
    bucket.flags.update(flag for flag in (row.flags or "").split(",") if flag)


def _session(row: Sequence[Any]) -> StoredSession:
    """The query selects whole classes, but a Core connection returns their columns."""
    values = tuple(row)
    size = len(MonitoringSession.__table__.columns)
    session = MonitoringSession(**_named(MonitoringSession, values[:size]))
    model = values[size:]
    return StoredSession(
        session, None if model[0] is None else ModelVersion(**_named(ModelVersion, model))
    )


def _named(model: Any, values: tuple[Any, ...]) -> dict[str, Any]:
    return dict(zip(cast(list[str], model.__table__.columns.keys()), values, strict=True))


def bucket_start(bucket: Bucket) -> datetime:
    return EPOCH + timedelta(minutes=bucket.minute)
