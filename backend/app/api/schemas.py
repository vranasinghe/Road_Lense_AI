"""Public API and stream message shapes. See docs/API_CONTRACT.md."""

from datetime import datetime
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter, model_validator

from app.analytics.counting.counter import MAX_LINES, MAX_REGIONS, Crossing, Direction
from app.analytics.counting.geometry import (
    MAX_REGION_POINTS,
    MIN_REGION_POINTS,
    Line,
    Point,
    Region,
    check_setup,
)
from app.analytics.traffic import Minute
from app.services.processor import ProcessedFrame, normalise_box
from app.services.registry import MAX_FPS, Session, SessionStatus, Source
from app.services.videos import Stage, VideoJob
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


class RegionModel(Request):
    """A polygon whose edges do not cross. Crossings outside every region are ignored."""

    model_config = ConfigDict(from_attributes=True)
    name: Name = "Region 1"
    points: Annotated[
        list[PointModel], Field(min_length=MIN_REGION_POINTS, max_length=MAX_REGION_POINTS)
    ]

    @model_validator(mode="after")
    def check(self) -> Self:
        self.to_region()
        return self

    def to_region(self) -> Region:
        return Region(tuple(Point(p.x, p.y) for p in self.points), self.name)


class SetupModel(Request):
    """What to count. Without regions, the whole picture is used."""

    lines: Annotated[list[LineModel], Field(max_length=MAX_LINES)]
    regions: Annotated[list[RegionModel], Field(max_length=MAX_REGIONS)] = []

    @model_validator(mode="after")
    def check(self) -> Self:
        check_setup(*self.to_setup())
        return self

    def to_setup(self) -> tuple[list[Line], list[Region]]:
        return [x.to_line() for x in self.lines], [x.to_region() for x in self.regions]


class SessionCreate(SetupModel):
    name: Name = "Live session"
    source: Source = Source.CAMERA
    image_size: Literal[320, 480, 640] = 640
    max_fps: int = Field(
        default=MAX_FPS, ge=1, le=MAX_FPS, description="Frames analysed per second"
    )
    lines: Annotated[list[LineModel], Field(max_length=MAX_LINES)] = []


class SessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    source: Source
    image_size: int
    max_fps: int
    lines: list[LineModel]
    regions: list[RegionModel]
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


PROTOCOL_VERSION: Literal[2] = 2


class StartMessage(Request):
    type: Literal["start"]
    version: Literal[2]
    token: Annotated[str, StringConstraints(max_length=200)]


class StopMessage(Request):
    type: Literal["stop"]
    dropped_frames: int = Field(default=0, ge=0, le=10**9)


class ConfigureMessage(SetupModel):
    """Replaces every line and region."""

    type: Literal["configure"]


class ResetMessage(Request):
    type: Literal["reset"]


class PingMessage(Request):
    """Heartbeat. It proves the connection works but does not replace video."""

    type: Literal["ping"]
    sent_ms: float = Field(ge=0, le=1e12, allow_inf_nan=False)


ControlMessage = StopMessage | ConfigureMessage | ResetMessage | PingMessage
CLIENT_MESSAGE: TypeAdapter[ControlMessage] = TypeAdapter(
    Annotated[ControlMessage, Field(discriminator="type")]
)


class CrossingCount(BaseModel):
    line: int = Field(description="Position in the list of lines, from 0")
    direction: Direction
    vehicle_class: VehicleClass
    count: int


class CrossingEvent(BaseModel):
    """One confirmed crossing. It has no vehicle ID: totals never need one."""

    event_id: str = Field(description="Unique. The same crossing always has the same ID")
    captured_ms: float = Field(description="Capture time of the frame that confirmed it")
    line: int
    direction: Direction
    vehicle_class: VehicleClass
    class_share: float = Field(description="Agreement on the type, 0 to 1. Not count certainty")


class FlowOut(BaseModel):
    value: float | None = Field(description="Crossings per hour")
    per_minute: float | None
    window_ms: int = Field(description="Observed time that the rate is based on")
    reason: Literal["no_counting_line", "less_than_60_s_observed"] | None


class RateOut(BaseModel):
    """Vehicles per minute over the last 60 s of capture time."""

    per_minute: float | None
    crossings: int
    observed_ms: int = Field(description="How much of the 60 s was observed")
    reason: Literal["no_counting_line", "not_enough_observed"] | None


class MinuteOut(BaseModel):
    minute: int
    observed_ms: int
    forward: int
    reverse: int


class CountingOut(BaseModel):
    """Absolute totals for the current counting period, so repeating a message is harmless."""

    revision: int = Field(description="Increases when the setup changes or counts are reset")
    total: int
    totals: list[CrossingCount]
    uncertain_types: int
    observed_ms: int
    flow: FlowOut
    rate: RateOut
    earlier_crossings: int = Field(description="In minutes older than the 24 hours kept")
    minutes: list[MinuteOut]


class CountingState(CountingOut):
    lines: list[LineModel]
    regions: list[RegionModel]

    @classmethod
    def of(cls, session: Session) -> Self:
        return cls(
            **counting_fields(session),
            lines=[LineModel.model_validate(line) for line in session.lines],
            regions=[RegionModel.model_validate(region) for region in session.regions],
        )


class CountingUpdate(CountingOut):
    """Sent with each result: only the latest two minutes, and this frame's crossings."""

    events: list[CrossingEvent]

    @classmethod
    def of(cls, session: Session, crossings: list[Crossing]) -> Self:
        events = [
            CrossingEvent(
                event_id=f"{session.id}:{session.revision}:{c.number}",
                captured_ms=c.captured_ms,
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


def rate_out(session: Session) -> RateOut:
    recent, per_minute = session.analytics.rate()
    reason: Literal["no_counting_line", "not_enough_observed"] | None = None
    if not session.lines:
        per_minute, reason = None, "no_counting_line"
    elif per_minute is None:
        reason = "not_enough_observed"
    return RateOut(
        per_minute=None if per_minute is None else round(per_minute, 1),
        crossings=recent.crossings,
        observed_ms=round(recent.window_ms),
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
        "rate": rate_out(session),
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


class CurrentOut(BaseModel):
    """The latest frame only. These are not traffic counts."""

    visible: int = Field(description="Confirmed vehicles anywhere in the picture")
    in_region: int = Field(description="Those in a region; equal to visible without regions")


class MetricsOut(BaseModel):
    source: Literal["camera"] = "camera"
    revision: int
    lines: list[LineModel]
    regions: list[RegionModel]
    current: CurrentOut
    duration_ms: int = Field(description="Capture time from the first processed frame")
    observed_ms: int = Field(description="Of this counting period, without gaps over 2 s")
    total: int
    by_direction: dict[Direction, int]
    by_class: dict[VehicleClass, int]
    totals: list[CrossingCount]
    uncertain_types: int
    earlier_crossings: int
    minutes: list[MinuteDetail]
    flow: FlowOut
    rate: RateOut
    congestion: Unavailable = Unavailable(reason="not_validated")
    speed_kmh: Unavailable = Unavailable(reason="not_calibrated")

    @classmethod
    def of(cls, session: Session) -> Self:
        analytics = session.analytics
        return cls(
            revision=session.revision,
            lines=[LineModel.model_validate(line) for line in session.lines],
            regions=[RegionModel.model_validate(region) for region in session.regions],
            current=CurrentOut(visible=session.visible, in_region=len(session.inside)),
            duration_ms=round(session.duration_ms),
            observed_ms=round(analytics.observed_ms),
            total=analytics.total,
            by_direction={
                d: sum(n for key, n in analytics.totals.items() if key[1] is d) for d in Direction
            },
            by_class={
                c: sum(n for key, n in analytics.totals.items() if key[2] is c)
                for c in VehicleClass
            },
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
            rate=rate_out(session),
        )


class ReadyMessage(BaseModel):
    """Accepts the session and confirms the settings in force."""

    type: Literal["ready"] = "ready"
    version: Literal[2] = PROTOCOL_VERSION
    session_id: str
    resumed: bool
    model_version: str
    image_size: int
    max_fps: int = Field(description="Frames sent faster than this are refused")
    heartbeat_ms: int
    next_frame_id: int
    min_captured_ms: float
    max_width: int
    max_bytes: int
    counting: CountingState


class VehicleOut(BaseModel):
    id: int
    vehicle_class: VehicleClass = Field(serialization_alias="class")
    confidence: float
    box: tuple[float, float, float, float]
    in_region: bool = Field(description="Always true without regions")


def vehicles_out(session: Session, frame: ProcessedFrame) -> list[VehicleOut]:
    vehicles = []
    for vehicle in frame.vehicles:
        box = normalise_box(vehicle.detection.box, frame.width, frame.height)
        if box is not None:
            vehicles.append(
                VehicleOut(
                    id=vehicle.track_id,
                    vehicle_class=vehicle.detection.vehicle_class,
                    confidence=round(vehicle.detection.confidence, 4),
                    box=box,
                    in_region=vehicle.track_id in session.inside,
                )
            )
    return vehicles


class PongMessage(BaseModel):
    type: Literal["pong"] = "pong"
    session_id: str
    sent_ms: float


class ResultMessage(BaseModel):
    """Detection, tracking and counting for one frame, together so they can never disagree."""

    type: Literal["result"] = "result"
    session_id: str
    frame_id: int
    captured_ms: float
    inference_ms: float
    processing_ms: float
    width: int = Field(description="Size of the picture as decoded, to match with the one sent")
    height: int
    visible: int
    in_region: int
    vehicles: list[VehicleOut]
    duration_ms: int
    counting: CountingUpdate


class CountingMessage(BaseModel):
    """Confirms a change of setup or a reset."""

    type: Literal["counting"] = "counting"
    session_id: str
    counting: CountingState


class ConfigErrorMessage(BaseModel):
    """The change was refused and the previous setup is still counting."""

    type: Literal["config_error"] = "config_error"
    session_id: str
    code: Literal["invalid_lines", "invalid_regions"] = "invalid_lines"
    detail: str


class FrameErrorMessage(BaseModel):
    type: Literal["frame_error"] = "frame_error"
    session_id: str
    frame_id: int
    code: str


class EndedMessage(BaseModel):
    type: Literal["ended"] = "ended"
    session_id: str
    status: SessionStatus
    duration_ms: int
    counting: CountingState


class VideoFrameOut(BaseModel):
    """The most recent analysed frame. Vehicle IDs are temporary and gone once it finishes."""

    video_ms: float = Field(description="Its time in the video")
    vehicles: list[VehicleOut]


class VideoOut(BaseModel):
    session_id: str
    status: SessionStatus
    stage: Stage
    videos_ahead: int | None
    received_bytes: int
    width: int | None
    height: int | None
    source_fps: float | None
    duration_ms: float | None = Field(description="As the file states it. Null if it does not")
    position_ms: float = Field(description="Video time analysed so far")
    max_fps: int
    analysed_frames: int
    skipped_frames: int = Field(description="Decoded but not analysed, to keep to max_fps")
    ended_early: bool = Field(description="The file stopped well before its stated length")
    reason: str | None = Field(description="Why it failed")
    counting: CountingState = Field(description="All times are video time")
    latest: VideoFrameOut | None

    @classmethod
    def of(cls, job: VideoJob, videos_ahead: int | None) -> Self:
        session, info = job.session, job.info
        return cls(
            session_id=session.id,
            status=session.status,
            stage=job.stage,
            videos_ahead=videos_ahead,
            received_bytes=job.received_bytes,
            width=info.width if info else None,
            height=info.height if info else None,
            source_fps=info.source_fps if info else None,
            duration_ms=info.duration_ms if info else None,
            position_ms=round(job.position_ms, 1),
            max_fps=session.max_fps,
            analysed_frames=session.processed_frames,
            skipped_frames=max(0, job.decoded_frames - session.processed_frames),
            ended_early=job.ended_early,
            reason=job.reason,
            counting=CountingState.of(session),
            latest=None
            if job.latest is None
            else VideoFrameOut(
                video_ms=round(job.latest[0], 1), vehicles=vehicles_out(session, job.latest[1])
            ),
        )
