"""PostgreSQL tables. docs/DATA_MODEL.md explains them; migrations/ creates them.

Every time is UTC. A video file does not say when it was filmed, so its rows have no clock time,
only a position in the video.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    LargeBinary,
    MetaData,
    SmallInteger,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.analytics.congestion import LEVELS
from app.analytics.counting.counter import Direction
from app.vision.types import VehicleClass

SOURCES = ("camera", "upload", "sample")
STATUSES = ("running", "completed", "interrupted", "cancelled", "failed")


def _one_of(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(str(v)) for v in values)})"


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )
    type_annotation_map = {  # noqa: RUF012
        datetime: DateTime(timezone=True),
        dict[str, Any]: JSONB,
        list[dict[str, Any]]: JSONB,
        str: Text,
    }


class Workspace(Base):
    """An anonymous visitor. Everything else belongs to one, which is what access checks use."""

    __tablename__ = "workspaces"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    token_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Deletion(Base):
    """What a visitor deleted: a session or a workspace, by its random ID and nothing else.

    Restoring a backup applies these again. They are kept as long as a session can be.
    """

    __tablename__ = "deletions"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    deleted_at: Mapped[datetime] = mapped_column(server_default=func.now())


class ModelVersion(Base):
    __tablename__ = "model_versions"
    __table_args__ = (UniqueConstraint("version", "weights_sha256"),)
    id: Mapped[int] = mapped_column(Identity(always=True), primary_key=True)
    name: Mapped[str]
    version: Mapped[str]
    weights_sha256: Mapped[str]
    license: Mapped[str | None]
    first_used_at: Mapped[datetime] = mapped_column(server_default=func.now())


class MonitoringSession(Base):
    __tablename__ = "monitoring_sessions"
    __table_args__ = (
        CheckConstraint(_one_of("source", SOURCES), "source"),
        CheckConstraint(_one_of("status", STATUSES), "status"),
        CheckConstraint("(status = 'running') = (ended_at IS NULL)", "ended"),
        CheckConstraint("processed_frames >= 0 AND dropped_frames >= 0", "frames"),
        CheckConstraint("lost_records >= 0", "lost"),
        Index("ix_monitoring_sessions_list", "workspace_id", "started_at", "id"),
        Index("ix_monitoring_sessions_ended_at", "ended_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Workspace.id, ondelete="CASCADE"))
    model_version_id: Mapped[int | None] = mapped_column(ForeignKey(ModelVersion.id), index=True)
    name: Mapped[str]
    source: Mapped[str]
    status: Mapped[str]
    image_size: Mapped[int]
    max_fps: Mapped[int]
    app_version: Mapped[str]
    processed_frames: Mapped[int] = mapped_column(BigInteger)
    dropped_frames: Mapped[int] = mapped_column(BigInteger)
    duration_ms: Mapped[int] = mapped_column(BigInteger)
    # Events and minutes that could not be kept while the database was away. Normally 0.
    lost_records: Mapped[int]
    created_at: Mapped[datetime]
    started_at: Mapped[datetime]
    ended_at: Mapped[datetime | None]
    saved_at: Mapped[datetime]
    save_number: Mapped[int] = mapped_column(BigInteger)  # a late, older save changes nothing


class SourceConfiguration(Base):
    """One counting period: the setup that its counts refer to."""

    __tablename__ = "source_configurations"
    __table_args__ = (CheckConstraint("revision > 0", "revision"),)
    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(MonitoringSession.id, ondelete="CASCADE"), primary_key=True
    )
    revision: Mapped[int] = mapped_column(primary_key=True)
    lines: Mapped[list[dict[str, Any]]]
    regions: Mapped[list[dict[str, Any]]]
    line_count: Mapped[int] = mapped_column(SmallInteger)  # 0 means that nothing could be counted
    settings: Mapped[dict[str, Any]]
    started_ms: Mapped[int] = mapped_column(BigInteger)  # since the session's first frame


def _period() -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["session_id", "revision"],
        ["source_configurations.session_id", "source_configurations.revision"],
        ondelete="CASCADE",
    )


class CalibrationRecord(Base):
    """The road distance someone entered for a counting period. At most one for each."""

    __tablename__ = "calibration_records"
    __table_args__ = (
        _period(),
        CheckConstraint("distance_m > 0", "distance"),
        CheckConstraint("first_line <> second_line", "lines"),
    )
    session_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    revision: Mapped[int] = mapped_column(primary_key=True)
    first_line: Mapped[int] = mapped_column(SmallInteger)
    second_line: Mapped[int] = mapped_column(SmallInteger)
    distance_m: Mapped[float]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class CrossingEvent(Base):
    __tablename__ = "crossing_events"
    __table_args__ = (
        _period(),
        UniqueConstraint("session_id", "revision", "number"),
        CheckConstraint(_one_of("direction", tuple(Direction)), "direction"),
        CheckConstraint(_one_of("vehicle_class", tuple(VehicleClass)), "vehicle_class"),
        CheckConstraint("class_share BETWEEN 0 AND 1", "class_share"),
    )
    event_id: Mapped[str] = mapped_column(primary_key=True)  # session:revision:number
    session_id: Mapped[uuid.UUID]
    revision: Mapped[int]
    number: Mapped[int]
    model_version_id: Mapped[int | None] = mapped_column(ForeignKey(ModelVersion.id), index=True)
    line: Mapped[int] = mapped_column(SmallInteger)
    direction: Mapped[str]
    vehicle_class: Mapped[str]
    class_share: Mapped[float]
    position_ms: Mapped[int] = mapped_column(BigInteger)  # see DATA_MODEL.md, Times
    crossed_at: Mapped[datetime | None]  # null for a video file
    # Means something only inside this session, and is erased when the session ends.
    track_id: Mapped[int | None]


class TrafficAggregate(Base):
    """One minute. Longer intervals are added up from these, so they can never disagree."""

    __tablename__ = "traffic_aggregates"
    __table_args__ = (
        _period(),
        CheckConstraint("observed_ms BETWEEN 0 AND 60000", "observed"),
        CheckConstraint("crossings = forward + reverse", "directions"),
        CheckConstraint(f"crossings = {' + '.join(VehicleClass)}", "classes"),
        CheckConstraint(
            f"{' + '.join(f'{level}_ms' for level in LEVELS)} <= observed_ms + 5", "levels"
        ),
        Index("ix_traffic_aggregates_time", "session_id", "bucket_start"),
    )
    session_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    revision: Mapped[int] = mapped_column(primary_key=True)
    # Whole minutes since 1970 in UTC, or since the start of the video.
    minute: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    bucket_start: Mapped[datetime | None]  # null for a video file
    observed_ms: Mapped[int]
    processed_frames: Mapped[int]
    vehicle_ms: Mapped[int] = mapped_column(BigInteger)
    max_visible: Mapped[int]
    crossings: Mapped[int]
    forward: Mapped[int]
    reverse: Mapped[int]
    bicycle: Mapped[int]
    car: Mapped[int]
    motorcycle: Mapped[int]
    bus: Mapped[int]
    truck: Mapped[int]
    three_wheeler: Mapped[int]
    van: Mapped[int]
    free_flow_ms: Mapped[int]
    light_ms: Mapped[int]
    moderate_ms: Mapped[int]
    heavy_ms: Mapped[int]
    severe_ms: Mapped[int]
    score_ms: Mapped[int] = mapped_column(BigInteger)  # score x time, for a weighted average
    quality_flags: Mapped[list[str]] = mapped_column(ARRAY(Text))


class CongestionAlert(Base):
    __tablename__ = "congestion_alerts"
    __table_args__ = (
        _period(),
        CheckConstraint(_one_of("peak", LEVELS[1:]), "peak"),
        CheckConstraint("(ended_ms IS NULL) = (end_reason IS NULL)", "ended"),
    )
    session_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    revision: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[int] = mapped_column(primary_key=True)
    peak: Mapped[str]
    began_ms: Mapped[int] = mapped_column(BigInteger)  # since the session's first frame
    raised_ms: Mapped[int] = mapped_column(BigInteger)
    ended_ms: Mapped[int | None] = mapped_column(BigInteger)
    began_at: Mapped[datetime | None]
    raised_at: Mapped[datetime | None]
    ended_at: Mapped[datetime | None]
    end_reason: Mapped[str | None]
