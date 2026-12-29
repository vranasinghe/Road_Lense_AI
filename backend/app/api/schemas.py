"""Public API and stream message shapes. See docs/API_CONTRACT.md."""

from datetime import datetime
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter, model_validator
from pydantic_core import PydanticCustomError

from app.analytics.alerts import AlertSettings
from app.analytics.congestion import FactorName, Level, Reason
from app.analytics.counting.counter import MAX_LINES, MAX_REGIONS, Crossing, Direction
from app.analytics.counting.geometry import (
    MAX_REGION_POINTS,
    MIN_REGION_POINTS,
    Line,
    Point,
    Region,
    check_setup,
)
from app.analytics.quality import Issue
from app.analytics.speed import MAX_DISTANCE_M, MIN_DISTANCE_M, Calibration, SpeedReason
from app.analytics.traffic import Minute
from app.services.processor import ProcessedFrame, normalise_box
from app.services.registry import MAX_FPS, Session, SessionStatus, Source
from app.services.videos import Stage, VideoJob
from app.vision.interface import MappedClass, ModelDetails
from app.vision.models import Evaluation, evaluation_of
from app.vision.types import VehicleClass


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class WorkspaceCreated(BaseModel):
    id: str
    token: str


# Control characters are never part of a name, and PostgreSQL cannot store all of them.
Name = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=80, pattern=r"^[^\x00-\x1f\x7f]+$"
    ),
]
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


class CalibrationModel(Request):
    """Two of the lines, and the distance between them measured on the road."""

    model_config = ConfigDict(from_attributes=True)
    first: int = Field(ge=0, lt=MAX_LINES, strict=True, description="Position in lines, from 0")
    second: int = Field(ge=0, lt=MAX_LINES, strict=True)
    distance_m: float = Field(
        ge=MIN_DISTANCE_M, le=MAX_DISTANCE_M, allow_inf_nan=False, strict=True
    )

    @classmethod
    def of(cls, calibration: Calibration | None) -> Self | None:
        return None if calibration is None else cls.model_validate(calibration)


class SetupModel(Request):
    """What to count. Without regions, the whole picture is used."""

    lines: Annotated[list[LineModel], Field(max_length=MAX_LINES)]
    regions: Annotated[list[RegionModel], Field(max_length=MAX_REGIONS)] = []
    speed: CalibrationModel | None = Field(
        default=None, description="Without it no speed is given, in any unit"
    )

    @model_validator(mode="after")
    def check(self) -> Self:
        lines, regions = self.to_setup()
        check_setup(lines, regions)
        try:
            calibration = self.to_calibration()
            if calibration is not None:
                calibration.check(lines)
        except ValueError as error:
            raise PydanticCustomError("invalid_speed", "{why}", {"why": str(error)}) from error
        return self

    def to_calibration(self) -> Calibration | None:
        s = self.speed
        return None if s is None else Calibration(s.first, s.second, s.distance_m)

    def to_setup(self) -> tuple[list[Line], list[Region]]:
        return [x.to_line() for x in self.lines], [x.to_region() for x in self.regions]


AlertLevel = Literal["light", "moderate", "heavy", "severe"]


class AlertsModel(Request):
    """When to raise an alert. They appear in the app only; nothing is sent anywhere."""

    level: AlertLevel | None = Field(default="heavy", description="Lowest level; null turns it off")
    confirm_s: float = Field(
        default=30, ge=5, le=600, allow_inf_nan=False, description="How long it must last"
    )

    def to_settings(self) -> AlertSettings:
        level = None if self.level is None else Level(self.level)
        return AlertSettings(level, self.confirm_s * 1000)

    @classmethod
    def of(cls, settings: AlertSettings) -> Self:
        return cls.model_validate(
            {"level": settings.level, "confirm_s": settings.confirm_ms / 1000}
        )


class SessionCreate(SetupModel):
    name: Name = "Live session"
    source: Source = Source.CAMERA
    image_size: Literal[320, 480, 640] = 640
    max_fps: int = Field(
        default=MAX_FPS, ge=1, le=MAX_FPS, description="Frames analysed per second"
    )
    lines: Annotated[list[LineModel], Field(max_length=MAX_LINES)] = []
    alerts: AlertsModel = AlertsModel()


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
    evaluation: Evaluation | None = Field(
        description="Null until this exact file was measured on labelled traffic pictures"
    )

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
            evaluation=evaluation_of(details.sha256),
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


class AlertsMessage(AlertsModel):
    """Changes when alerts are raised. Counts go on; an active alert ends."""

    type: Literal["alerts"]


ControlMessage = StopMessage | ConfigureMessage | ResetMessage | PingMessage | AlertsMessage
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
    by_direction: dict[Direction, float] | None = Field(description="Per hour. The two add up")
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


class NowOut(BaseModel):
    """The latest sample of the vehicles in the regions. All of it is measured in the picture."""

    vehicles: int
    measured: int = Field(description="Of those, how many have been seen long enough to judge")
    stopped: int
    occupancy: float = Field(
        description="Share of the regions covered by boxes, overlaps once. Not road occupancy"
    )
    relative_motion: float | None = Field(
        description="Average, in vehicle sizes per second. Not a speed"
    )


class DwellOut(BaseModel):
    """Time tracked vehicles spend in the regions. A vehicle given a new ID starts again."""

    current_median_ms: int | None
    current_longest_ms: int | None
    completed_median_ms: int | None
    completed: int = Field(description="Finished stays behind that median, at most 200")


class QueueOut(BaseModel):
    """The largest group of stopped vehicles near each other. Hidden vehicles are missing."""

    vehicles: int
    extent: float = Field(description="Its length in picture heights. Not metres")


class FactorOut(BaseModel):
    name: FactorName
    value: float | None = Field(description="Average over the window; null if nothing was measured")
    scaled: float = Field(description="0 to 1, where 1 is most congested")
    weight: float
    points: float = Field(description="Its part of the score")


class CongestionOut(BaseModel):
    level: Level
    reason: Issue | Reason | None = Field(description="Why there is no level")
    score: float | None = Field(description="0 to 100. A sum of the factors, not a probability")
    support: float | None = Field(
        description="0 to 1. Few vehicles on little of the road count for less"
    )
    factors: list[FactorOut]
    observed_ms: int
    since_ms: float | None = Field(description="Capture time at which this level began")
    validated: Literal[False] = Field(
        default=False, description="No accuracy has been measured for this estimate"
    )


class SpeedOut(BaseModel):
    average_kmh: float | None
    reason: SpeedReason | Issue | None
    vehicles: int = Field(description="Measured in the last five minutes")
    rejected_timing: int = Field(description="Too fast for the frame rate to time within 10%")
    rejected_implausible: int = Field(description="Outside 3 to 200 km/h")
    calibration: CalibrationModel | None
    validated: Literal[False] = Field(
        default=False, description="No accuracy has been measured for this estimate"
    )


class QualityOut(BaseModel):
    issues: list[Issue] = Field(description="Most important first")
    fps: float | None = Field(description="Frames analysed per second, over the last 10 s")
    failed_share: float
    missed_share: float | None = Field(
        description="Sightings the tracker had to bridge. It cannot show vehicles never detected"
    )
    camera_shift: float | None = Field(
        description="Movement since the setup was saved, in picture heights"
    )


class AlertOut(BaseModel):
    alert_id: str
    raised_ms: float
    began_ms: float
    peak: Level
    ended_ms: float | None
    end_reason: str | None


class AlertsOut(BaseModel):
    settings: AlertsModel
    confirming_since_ms: float | None
    items: list[AlertOut] = Field(description="Oldest first, at most 20")


class TrafficOut(BaseModel):
    """Traffic conditions. Times are capture time, or video time for an upload."""

    captured_ms: float | None
    now: NowOut | None
    dwell: DwellOut
    queue: QueueOut
    congestion: CongestionOut
    speed: SpeedOut
    quality: QualityOut
    alerts: AlertsOut

    @classmethod
    def of(cls, session: Session) -> Self:
        traffic = session.traffic
        features, quality = traffic.features, traffic.quality
        latest, dwell, queue = features.latest, features.dwell, features.queue
        found, speed, alerts = traffic.congestion.current, traffic.speed.current, traffic.alerts
        calibration = traffic.speed.calibration
        return cls(
            captured_ms=traffic.captured_ms,
            now=None
            if latest is None
            else NowOut(
                vehicles=latest.vehicles,
                measured=latest.measured,
                stopped=latest.stopped,
                occupancy=round(latest.covered, 4),
                relative_motion=(
                    round(latest.motion_sum / latest.measured, 3) if latest.measured else None
                ),
            ),
            dwell=DwellOut(
                current_median_ms=_rounded(dwell.current_median_ms),
                current_longest_ms=_rounded(dwell.current_longest_ms),
                completed_median_ms=_rounded(dwell.completed_median_ms),
                completed=dwell.completed,
            ),
            queue=QueueOut(vehicles=queue.vehicles, extent=round(queue.extent, 3)),
            congestion=CongestionOut(
                level=found.level,
                reason=found.reason,
                score=_rounded(found.score, 1),
                support=_rounded(found.support, 3),
                factors=[
                    FactorOut(
                        name=f.name,
                        value=_rounded(f.value, 4),
                        scaled=round(f.scaled, 3),
                        weight=f.weight,
                        points=round(f.points, 1),
                    )
                    for f in found.factors
                ],
                observed_ms=round(found.observed_ms),
                since_ms=found.since_ms,
            ),
            speed=SpeedOut(
                average_kmh=_rounded(speed.average_kmh, 1),
                reason=speed.reason,
                vehicles=speed.vehicles,
                rejected_timing=speed.rejected_timing,
                rejected_implausible=speed.rejected_implausible,
                calibration=CalibrationModel.of(calibration),
            ),
            quality=QualityOut(
                issues=traffic.issues,
                fps=_rounded(quality.fps, 1),
                failed_share=round(quality.failed_share, 3),
                missed_share=_rounded(quality.missed_share, 3),
                camera_shift=_rounded(quality.camera_shift, 3),
            ),
            alerts=AlertsOut(
                settings=AlertsModel.of(alerts.settings),
                confirming_since_ms=alerts.confirming_since,
                items=[
                    AlertOut(
                        alert_id=f"{session.id}:{session.revision}:{a.number}",
                        raised_ms=a.raised_ms,
                        began_ms=a.began_ms,
                        peak=a.peak,
                        ended_ms=a.ended_ms,
                        end_reason=a.end_reason,
                    )
                    for a in alerts.alerts
                ],
            ),
        )


def _rounded(value: float | None, digits: int = 0) -> Any:
    if value is None:
        return None
    return round(value, digits) if digits else round(value)


class CountingState(CountingOut):
    lines: list[LineModel]
    regions: list[RegionModel]
    speed: CalibrationModel | None
    traffic: TrafficOut

    @classmethod
    def of(cls, session: Session) -> Self:
        return cls(
            **counting_fields(session),
            lines=[LineModel.model_validate(line) for line in session.lines],
            regions=[RegionModel.model_validate(region) for region in session.regions],
            speed=CalibrationModel.of(session.calibration),
            traffic=TrafficOut.of(session),
        )


class CountingUpdate(CountingOut):
    """Sent with each result: only the latest two minutes, and this frame's crossings."""

    events: list[CrossingEvent]
    traffic: TrafficOut | None = Field(description="Twice a second, otherwise null: no change")

    @classmethod
    def of(cls, session: Session, crossings: list[Crossing], sampled: bool = True) -> Self:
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
        return cls(
            **counting_fields(session, last=2),
            events=events,
            traffic=TrafficOut.of(session) if sampled else None,
        )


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
        by_direction=None
        if per_hour is None
        else {d: round(flow.per_hour_in(d) or 0.0, 1) for d in Direction},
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


STALE_S = 5.0


class CurrentOut(BaseModel):
    """The latest frame only. These are not traffic counts."""

    visible: int = Field(description="Confirmed vehicles anywhere in the picture")
    in_region: int = Field(description="Those in a region; equal to visible without regions")


class MetricsOut(BaseModel):
    source: Source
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
    traffic: TrafficOut
    age_ms: int | None = Field(
        description="Since the latest analysed frame, while the session runs"
    )
    stale: bool = Field(description="Older than 5 s, so it may no longer describe the road")

    @classmethod
    def of(cls, session: Session) -> Self:
        analytics, age = session.analytics, session.age_s
        return cls(
            source=session.source,
            revision=session.revision,
            traffic=TrafficOut.of(session),
            age_ms=None if age is None else round(age * 1000),
            stale=age is not None and age > STALE_S,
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
    code: Literal["invalid_lines", "invalid_regions", "invalid_speed"] = "invalid_lines"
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
