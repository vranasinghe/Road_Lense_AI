"""Public API and stream message shapes. See docs/API_CONTRACT.md."""

from datetime import datetime
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter, model_validator

from app.analytics.counting.counter import MAX_LINES, Crossing, Direction
from app.analytics.counting.geometry import Line, Point
from app.analytics.traffic import Minute
from app.services.registry import Session, SessionStatus
from app.vision.interface import MappedClass, ModelDetails
from app.vision.types import VehicleClass


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class WorkspaceCreated(BaseModel):
    id: str
    token: str


Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Coordinate = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False, strict=True)]


class PointModel(Request):
    model_config = ConfigDict(from_attributes=True)
    x: Coordinate
    y: Coordinate


class LineModel(Request):
    """Forward means from the left of a->b to its right, as seen on screen."""

    model_config = ConfigDict(from_attributes=True)
    name: Name = "Line 1"
    a: PointModel
    b: PointModel
    forward_name: Name = "Direction A"
    reverse_name: Name = "Direction B"

    @model_validator(mode="after")
    def check(self) -> Self:
        self.to_line()
        return self

    def to_line(self) -> Line:
        return Line(
            Point(self.a.x, self.a.y),
            Point(self.b.x, self.b.y),
            self.name,
            self.forward_name,
            self.reverse_name,
        )


Lines = Annotated[list[LineModel], Field(max_length=MAX_LINES)]


class SessionCreate(Request):
    name: Name = "Live session"
    source: Literal["camera"] = "camera"
    image_size: Literal[320, 480, 640] = 640
    lines: Lines = []


class SessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    source: Literal["camera"] = "camera"
    image_size: int
    lines: list[LineModel]
    status: SessionStatus
    created_at: datetime
    started_at: datetime | None
    ended_at: datetime | None
    processed_frames: int
    dropped_frames: int


class SessionList(BaseModel):
    sessions: list[SessionOut]


class MappedClassOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    class_id: int = Field(description="The model's own class number")
    model_class: str
    vehicle_class: VehicleClass


class ModelInfo(BaseModel):
    name: str
    version: str
    sha256: str = Field(description="Checked before the file is loaded")
    source_url: str | None = Field(description="Null when the weights are not a recorded model")
    training_dataset: str | None
    license: str | None
    device: str
    classes: list[VehicleClass]
    class_map: list[MappedClassOut]
    evaluation: None = Field(description="Null until measured on labelled traffic footage")

    @classmethod
    def of(cls, details: ModelDetails, device: str) -> Self:
        return cls(
            name=details.name,
            version=details.version,
            sha256=details.sha256,
            source_url=details.source_url,
            training_dataset=details.training_dataset,
            license=details.license,
            device=device,
            classes=_unique(details.classes),
            class_map=[MappedClassOut.model_validate(c) for c in details.classes],
            evaluation=None,
        )


def _unique(classes: tuple[MappedClass, ...]) -> list[VehicleClass]:
    return list(dict.fromkeys(c.vehicle_class for c in classes))


FrameId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9._-]{1,64}$")]


class DetectionOut(BaseModel):
    frame_id: str
    class_id: int = Field(description="The model's own class number")
    class_name: VehicleClass
    confidence: float = Field(
        description="The model's score for this box, 0 to 1. Not a probability of being right, "
        "and not a measure of accuracy"
    )
    box: tuple[float, float, float, float] = Field(
        description="Left, top, right, bottom, 0 to 1, of the upright image"
    )
    captured_at: datetime | None
    model_version: str


class ImageTimes(BaseModel):
    decode: float
    preprocess: float
    inference: float
    postprocess: float
    total: float = Field(description="From receiving the whole file, including any wait")


class DetectionsOut(BaseModel):
    frame_id: str
    captured_at: datetime | None = Field(description="As given by the client; null if not given")
    model_version: str
    device: str
    width: int = Field(description="After applying the photo's stored rotation")
    height: int
    image_size: int
    confidence_threshold: float
    times_ms: ImageTimes
    detections: list[DetectionOut]


class StartMessage(Request):
    type: Literal["start"]
    version: Literal[1]
    token: Annotated[str, StringConstraints(max_length=200)]


class StopMessage(Request):
    type: Literal["stop"]
    dropped_frames: int = Field(default=0, ge=0, le=10**9)


class ConfigureMessage(Request):
    type: Literal["configure"]
    lines: Lines


class ResetMessage(Request):
    type: Literal["reset"]


ClientMessage = Annotated[
    StopMessage | ConfigureMessage | ResetMessage, Field(discriminator="type")
]
CLIENT_MESSAGE: TypeAdapter[StopMessage | ConfigureMessage | ResetMessage] = TypeAdapter(
    ClientMessage
)


class CrossingCount(BaseModel):
    line: int = Field(description="Position in the list of lines, from 0")
    direction: Direction
    vehicle_class: VehicleClass
    count: int


class CrossingEvent(BaseModel):
    """One confirmed crossing. It has no vehicle ID: totals never need one."""

    line: int
    direction: Direction
    vehicle_class: VehicleClass
    class_share: float = Field(description="Agreement on the type, 0 to 1. Not count certainty")


class FlowOut(BaseModel):
    value: float | None = Field(description="Crossings per hour")
    per_minute: float | None
    window_ms: int = Field(description="Observed time that the rate is based on")
    reason: Literal["no_counting_line", "less_than_60_s_observed"] | None


class MinuteOut(BaseModel):
    minute: int
    observed_ms: int
    forward: int
    reverse: int


class CountingOut(BaseModel):
    """Absolute totals for the current counting period, so repeating a message is harmless."""

    revision: int = Field(description="Increases when lines change or counts are reset")
    total: int
    totals: list[CrossingCount]
    uncertain_types: int
    observed_ms: int
    flow: FlowOut
    earlier_crossings: int = Field(description="In minutes older than the 24 hours kept")
    minutes: list[MinuteOut]


class CountingState(CountingOut):
    lines: list[LineModel]

    @classmethod
    def of(cls, session: Session) -> Self:
        return cls(
            **counting_fields(session),
            lines=[LineModel.model_validate(line) for line in session.lines],
        )


class CountingUpdate(CountingOut):
    """Sent with each result: only the latest two minutes, and this frame's crossings."""

    events: list[CrossingEvent]

    @classmethod
    def of(cls, session: Session, crossings: list[Crossing]) -> Self:
        events = [
            CrossingEvent(
                line=c.line,
                direction=c.direction,
                vehicle_class=c.vehicle_class,
                class_share=round(c.class_share, 3),
            )
            for c in crossings
        ]
        return cls(**counting_fields(session, last=2), events=events)


def crossing_counts(counts: dict[tuple[int, Direction, VehicleClass], int]) -> list[CrossingCount]:
    return [
        CrossingCount(line=line, direction=direction, vehicle_class=vehicle_class, count=count)
        for (line, direction, vehicle_class), count in sorted(counts.items())
    ]


def flow_out(session: Session) -> FlowOut:
    flow = session.analytics.flow()
    per_hour = flow.per_hour if session.lines else None
    reason: Literal["no_counting_line", "less_than_60_s_observed"] | None = None
    if per_hour is None:
        reason = "less_than_60_s_observed" if session.lines else "no_counting_line"
    return FlowOut(
        value=None if per_hour is None else round(per_hour, 1),
        per_minute=None if per_hour is None else round(per_hour / 60, 2),
        window_ms=round(flow.window_ms),
        reason=reason,
    )


def counting_fields(session: Session, last: int | None = None) -> dict[str, Any]:
    analytics = session.analytics
    return {
        "revision": session.revision,
        "total": analytics.total,
        "totals": crossing_counts(analytics.totals),
        "uncertain_types": analytics.uncertain_types,
        "observed_ms": round(analytics.observed_ms),
        "flow": flow_out(session),
        "earlier_crossings": analytics.earlier_crossings,
        "minutes": [
            MinuteOut(
                minute=minute.index,
                observed_ms=round(minute.observed_ms),
                forward=_in_direction(minute, Direction.FORWARD),
                reverse=_in_direction(minute, Direction.REVERSE),
            )
            for minute in analytics.minutes(last)
        ],
    }


def _in_direction(minute: Minute, direction: Direction) -> int:
    return sum(count for key, count in minute.crossings.items() if key[1] is direction)


class MinuteDetail(BaseModel):
    minute: int
    observed_ms: int
    processed_frames: int
    average_visible: float | None
    max_visible: int
    crossings: list[CrossingCount]


class Unavailable(BaseModel):
    value: None = None
    reason: str


class MetricsOut(BaseModel):
    source: Literal["camera"] = "camera"
    revision: int
    lines: list[LineModel]
    duration_ms: int
    observed_ms: int
    total: int
    totals: list[CrossingCount]
    uncertain_types: int
    earlier_crossings: int
    minutes: list[MinuteDetail]
    flow: FlowOut
    congestion: Unavailable = Unavailable(reason="not_validated")
    speed_kmh: Unavailable = Unavailable(reason="not_calibrated")

    @classmethod
    def of(cls, session: Session) -> Self:
        analytics = session.analytics
        return cls(
            revision=session.revision,
            lines=[LineModel.model_validate(line) for line in session.lines],
            duration_ms=round(session.duration_ms),
            observed_ms=round(analytics.observed_ms),
            total=analytics.total,
            totals=crossing_counts(analytics.totals),
            uncertain_types=analytics.uncertain_types,
            earlier_crossings=analytics.earlier_crossings,
            minutes=[
                MinuteDetail(
                    minute=m.index,
                    observed_ms=round(m.observed_ms),
                    processed_frames=m.processed_frames,
                    average_visible=(
                        None if m.average_visible is None else round(m.average_visible, 2)
                    ),
                    max_visible=m.max_visible,
                    crossings=crossing_counts(m.crossings),
                )
                for m in analytics.minutes()
            ],
            flow=flow_out(session),
        )


class ReadyMessage(BaseModel):
    type: Literal["ready"] = "ready"
    session_id: str
    resumed: bool
    model_version: str
    next_sequence: int
    min_captured_ms: float
    max_width: int
    max_bytes: int
    counting: CountingState


class VehicleOut(BaseModel):
    id: int
    vehicle_class: VehicleClass = Field(serialization_alias="class")
    confidence: float
    box: tuple[float, float, float, float]


class ResultMessage(BaseModel):
    type: Literal["result"] = "result"
    session_id: str
    sequence: int
    captured_ms: float
    inference_ms: float
    processing_ms: float
    vehicles: list[VehicleOut]
    duration_ms: int
    counting: CountingUpdate


class CountingMessage(BaseModel):
    """Confirms a change of lines or a reset."""

    type: Literal["counting"] = "counting"
    session_id: str
    counting: CountingState


class ConfigErrorMessage(BaseModel):
    """The change was refused and the previous lines are still counting."""

    type: Literal["config_error"] = "config_error"
    session_id: str
    code: Literal["invalid_lines"] = "invalid_lines"
    detail: str


class FrameErrorMessage(BaseModel):
    type: Literal["frame_error"] = "frame_error"
    session_id: str
    sequence: int
    code: str


class EndedMessage(BaseModel):
    type: Literal["ended"] = "ended"
    session_id: str
    status: SessionStatus
    duration_ms: int
    counting: CountingState
