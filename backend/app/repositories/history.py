"""Writing monitoring history. Each save is one transaction: all of it is stored, or none of it.

Every write can be repeated safely. Events are inserted once by their ID, and everything else is a
total so far that replaces the earlier total.
"""

import uuid
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import Connection, Table, delete, exists, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import DBAPIError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError

from app.analytics.congestion import LEVELS
from app.analytics.counting.counter import Direction
from app.analytics.minutes import MinuteRecord
from app.models.tables import (
    CalibrationRecord,
    CongestionAlert,
    CrossingEvent,
    Deletion,
    ModelVersion,
    MonitoringSession,
    SourceConfiguration,
    TrafficAggregate,
    Workspace,
)
from app.repositories.database import is_current, make_engine
from app.repositories.records import SessionBatch
from app.vision.types import VehicleClass

MINUTE = timedelta(minutes=1)
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def is_outage(error: Exception) -> bool:
    """Whether the database, not the data, is the problem."""
    lost = isinstance(error, DBAPIError) and error.connection_invalidated
    return lost or isinstance(error, OperationalError | PoolTimeoutError)


def from_ms(ms: float) -> datetime:
    return EPOCH + timedelta(milliseconds=round(ms))


def _upsert(
    connection: Connection, table: Table, rows: Sequence[Mapping[str, Any]], update: bool = True
) -> None:
    if not rows:
        return
    statement = insert(table)
    keys = [c.name for c in table.primary_key]
    if update:
        statement = statement.on_conflict_do_update(
            index_elements=keys,
            set_={name: statement.excluded[name] for name in rows[0] if name not in keys},
        )
    else:
        statement = statement.on_conflict_do_nothing(index_elements=keys)
    connection.execute(statement, rows)


def _table(model: Any) -> Table:
    table: Table = model.__table__
    return table


class HistoryStore:
    def __init__(self, url: str) -> None:
        self.engine = make_engine(url)

    def close(self) -> None:
        self.engine.dispose()

    def prepare(self) -> bool:
        """Check the schema, then end what a crash left running. False if it is not migrated."""
        if not is_current(self.engine):
            return False
        with self.engine.begin() as connection:
            connection.execute(
                update(MonitoringSession)
                .where(MonitoringSession.status == "running")
                .values(status="interrupted", ended_at=MonitoringSession.saved_at)
            )
            connection.execute(
                update(CrossingEvent)
                .where(CrossingEvent.track_id.is_not(None))
                .values(track_id=None)
            )
        return True

    def find_workspace(self, token_hash: bytes) -> str | None:
        with self.engine.connect() as connection:
            found = connection.scalar(
                select(Workspace.id).where(Workspace.token_hash == token_hash)
            )
        return None if found is None else str(found)

    def save(self, batch: SessionBatch) -> bool:
        """False if a newer save was already stored. That one then holds all of this."""
        with self.engine.begin() as connection:
            connection.execute(
                insert(Workspace)
                .values(id=uuid.UUID(batch.workspace_id), token_hash=batch.token_hash)
                .on_conflict_do_nothing()
            )
            model_id = self._model(connection, batch)
            if not self._session(connection, batch, model_id):
                return False
            self._periods(connection, batch)
            self._events(connection, batch, model_id)
        return True

    def _model(self, connection: Connection, batch: SessionBatch) -> int | None:
        model = batch.model
        if model is None:
            return None
        find = select(ModelVersion.id).where(
            ModelVersion.version == model.version, ModelVersion.weights_sha256 == model.sha256
        )
        found = connection.scalar(find)
        if found is None:
            connection.execute(
                insert(ModelVersion)
                .values(
                    name=model.name,
                    version=model.version,
                    weights_sha256=model.sha256,
                    license=model.license,
                )
                .on_conflict_do_nothing()
            )
            found = connection.scalar(find)
        return found

    def _session(self, connection: Connection, batch: SessionBatch, model_id: int | None) -> bool:
        from app import __version__

        progress = {
            "status": batch.status,
            "processed_frames": batch.processed_frames,
            "dropped_frames": batch.dropped_frames,
            "duration_ms": batch.duration_ms,
            "lost_records": batch.lost_records,
            "ended_at": batch.ended_at,
            "saved_at": datetime.now(UTC),
            "save_number": batch.save_number,
        }
        # This row is locked until the end, so two saves of one session take turns.
        saved = connection.scalar(
            insert(MonitoringSession)
            .values(
                id=uuid.UUID(batch.id),
                workspace_id=uuid.UUID(batch.workspace_id),
                model_version_id=model_id,
                name=batch.name,
                source=batch.source,
                image_size=batch.image_size,
                max_fps=batch.max_fps,
                app_version=__version__,
                created_at=batch.created_at,
                started_at=batch.started_at,
                **progress,
            )
            .on_conflict_do_update(
                index_elements=[MonitoringSession.id],
                set_=progress,
                where=(MonitoringSession.save_number < batch.save_number)
                & (MonitoringSession.workspace_id == uuid.UUID(batch.workspace_id)),
            )
            .returning(MonitoringSession.id)
        )
        return saved is not None

    def _periods(self, connection: Connection, batch: SessionBatch) -> None:
        session_id = uuid.UUID(batch.id)
        periods, calibrations, minutes, alerts = [], [], [], []
        for period in batch.periods:
            key = {"session_id": session_id, "revision": period.revision}
            periods.append(
                {
                    **key,
                    "lines": period.lines,
                    "regions": period.regions,
                    "line_count": len(period.lines),
                    "settings": period.settings,
                    "started_ms": period.started_ms,
                }
            )
            if period.calibration is not None:
                first, second, distance = period.calibration
                calibrations.append(
                    {**key, "first_line": first, "second_line": second, "distance_m": distance}
                )
            on_clock = batch.clock_offset_ms is not None
            minutes += [{**key, **_minute_row(m, on_clock)} for m in period.minutes]
            for alert in period.alerts:
                row: dict[str, Any] = {**key, "number": alert.number, "peak": str(alert.peak)}
                for name in ("began", "raised", "ended"):
                    at: float | None = getattr(alert, f"{name}_ms")
                    row[f"{name}_ms"] = None if at is None else round(at - batch.origin_ms)
                    row[f"{name}_at"] = (
                        None
                        if at is None or batch.clock_offset_ms is None
                        else from_ms(at + batch.clock_offset_ms)
                    )
                alerts.append({**row, "end_reason": alert.end_reason})
        _upsert(connection, _table(SourceConfiguration), periods)
        _upsert(connection, _table(CalibrationRecord), calibrations, update=False)
        _upsert(connection, _table(TrafficAggregate), minutes)
        _upsert(connection, _table(CongestionAlert), alerts)

    def _events(self, connection: Connection, batch: SessionBatch, model_id: int | None) -> None:
        session_id = uuid.UUID(batch.id)
        rows = [
            {
                "event_id": event.event_id,
                "session_id": session_id,
                "revision": event.revision,
                "number": event.crossing.number,
                "model_version_id": model_id,
                "line": event.crossing.line,
                "direction": str(event.crossing.direction),
                "vehicle_class": str(event.crossing.vehicle_class),
                "class_share": event.crossing.class_share,
                "position_ms": round(event.crossing.captured_ms - batch.origin_ms),
                "crossed_at": None if batch.clock_offset_ms is None else from_ms(event.clock_ms),
                "track_id": None if batch.final else event.crossing.track_id,
            }
            for event in batch.events
        ]
        _upsert(connection, _table(CrossingEvent), rows, update=False)
        if batch.final:
            connection.execute(
                update(CrossingEvent)
                .where(CrossingEvent.session_id == session_id, CrossingEvent.track_id.is_not(None))
                .values(track_id=None)
            )

    def delete_session(self, workspace_id: str, session_id: str) -> bool:
        with self.engine.begin() as connection:
            found = connection.scalar(
                delete(MonitoringSession)
                .where(
                    MonitoringSession.id == uuid.UUID(session_id),
                    MonitoringSession.workspace_id == uuid.UUID(workspace_id),
                )
                .returning(MonitoringSession.id)
            )
            if found is not None:
                _remember_deletion(connection, found)
        return found is not None

    def delete_workspace(self, workspace_id: str) -> None:
        with self.engine.begin() as connection:
            found = connection.scalar(
                delete(Workspace)
                .where(Workspace.id == uuid.UUID(workspace_id))
                .returning(Workspace.id)
            )
            if found is not None:  # its sessions went with it, and will again
                _remember_deletion(connection, found)

    def expire(self, days: int) -> int:
        """Remove sessions that ended long ago, then visitors with nothing left."""
        old = func.now() - timedelta(days=days)
        with self.engine.begin() as connection:
            removed = connection.execute(
                delete(MonitoringSession).where(MonitoringSession.ended_at < old)
            ).rowcount
            connection.execute(
                delete(Workspace).where(
                    Workspace.created_at < old,
                    ~exists().where(MonitoringSession.workspace_id == Workspace.id),
                )
            )
            connection.execute(delete(Deletion).where(Deletion.deleted_at < old))
        return removed


def _remember_deletion(connection: Connection, deleted: uuid.UUID) -> None:
    """In the same transaction, so that nothing is deleted without being remembered."""
    connection.execute(insert(Deletion).values(id=deleted).on_conflict_do_nothing())


def _minute_row(minute: MinuteRecord, on_clock: bool) -> dict[str, Any]:
    return {
        "minute": minute.index,
        "bucket_start": EPOCH + minute.index * MINUTE if on_clock else None,
        "observed_ms": min(round(minute.observed_ms), 60_000),
        "processed_frames": minute.processed_frames,
        "vehicle_ms": round(minute.vehicle_ms),
        "max_visible": minute.max_visible,
        "crossings": minute.crossings,
        **{str(d): minute.directions[d] for d in Direction},
        **{str(c): minute.classes[c] for c in VehicleClass},
        **{f"{level}_ms": round(minute.level_ms[level]) for level in LEVELS},
        "score_ms": round(minute.score_ms),
        "quality_flags": [str(flag) for flag in minute.flags],
    }
