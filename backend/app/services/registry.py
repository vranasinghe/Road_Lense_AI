"""Workspaces and sessions in use. The recorder, if there is one, saves them for later.

Every method runs on the event loop thread, so no locks are needed.
"""

import hashlib
import secrets
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Protocol

from app.analytics.alerts import AlertSettings
from app.analytics.congestion import CongestionSettings
from app.analytics.counting.counter import Crossing, LineCounter, observe
from app.analytics.counting.geometry import Line, Region, in_regions
from app.analytics.intelligence import TrafficIntelligence
from app.analytics.speed import Calibration
from app.analytics.traffic import TrafficAnalytics
from app.services.journal import Journal
from app.services.processor import ProcessedFrame
from app.tracking.tracker import SessionTracker
from app.vision.stability import CameraWatch

MAX_WORKSPACES = 1000
MAX_SESSIONS_PER_WORKSPACE = 100
MAX_FPS = 30


class Source(StrEnum):
    CAMERA = "camera"
    UPLOAD = "upload"


class SessionStatus(StrEnum):
    CREATED = "created"
    QUEUED = "queued"  # uploads only, from the start of the upload until analysis begins
    RUNNING = "running"
    COMPLETED = "completed"
    INTERRUPTED = "interrupted"
    CANCELLED = "cancelled"  # uploads only
    FAILED = "failed"  # uploads only


ACTIVE = (SessionStatus.QUEUED, SessionStatus.RUNNING)


class UnauthorizedError(Exception):
    pass


class SessionNotFoundError(Exception):
    pass


class SessionFinishedError(Exception):
    pass


class SessionRunningError(Exception):
    pass


class ServerFullError(Exception):
    pass


class VisitorLimitError(Exception):
    """The server has room, but this visitor already uses their share."""


@dataclass(eq=False)
class Session:
    workspace_id: str
    name: str
    image_size: int
    lines: tuple[Line, ...] = ()
    regions: tuple[Region, ...] = ()
    dead_band: float = 0.01
    source: Source = Source.CAMERA
    max_fps: int = MAX_FPS
    calibration: Calibration | None = None  # part of the setup, because it names two lines
    alerts: AlertSettings = field(default_factory=AlertSettings)
    congestion: CongestionSettings = field(default_factory=CongestionSettings)
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    status: SessionStatus = SessionStatus.CREATED
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    started_at: datetime | None = None
    ended_at: datetime | None = None
    processed_frames: int = 0
    dropped_frames: int = 0
    duration_ms: float = 0.0  # capture time from the first processed frame to the latest

    # Every total refers to one setup. Changing lines or regions, or resetting, starts again.
    revision: int = 0
    analytics: TrafficAnalytics = field(default_factory=TrafficAnalytics)
    traffic: TrafficIntelligence = field(default_factory=TrafficIntelligence)

    journal: Journal | None = None  # what still has to be saved, if there is a database

    # Live state, never exposed or stored.
    tracker: SessionTracker | None = None
    camera: CameraWatch | None = None
    recorded_at: float | None = None  # server clock, to notice figures that have become old
    counter: LineCounter | None = None
    first_captured_ms: float | None = None
    last_frame_id: int = -1
    last_captured_ms: float = -1.0
    disconnect: Callable[[], None] | None = None  # closes the connection, or stops the video job
    disconnected_at: float | None = None
    visitor: str = ""  # from app.api.guard, never an address
    deadline: float | None = None  # when a time limit ends it
    timed_out: bool = False
    visible: int = 0  # confirmed vehicles in the latest frame
    inside: set[int] = field(default_factory=set)  # IDs of those whose ground point is in a region

    def start_counting(
        self,
        setup: tuple[Sequence[Line], Sequence[Region]] | None = None,
        calibration: Calibration | None = None,
    ) -> None:
        """Begin a new counting period from zero. Without a setup, keep the current one."""
        if setup is not None:
            self.lines, self.regions = tuple(setup[0]), tuple(setup[1])
            self.calibration = calibration
        self.revision += 1
        self.counter = LineCounter(self.lines, self.dead_band, self.regions)
        self.analytics = TrafficAnalytics()
        self.traffic = TrafficIntelligence(
            self.regions, self.calibration, self.congestion, self.alerts
        )

    def set_alerts(self, alerts: AlertSettings) -> None:
        """Unlike a change of setup, this keeps all counts."""
        self.alerts = alerts
        self.traffic.alerts.configure(alerts)

    def begin(self) -> None:
        self.status = SessionStatus.RUNNING
        self.started_at = datetime.now(UTC)
        self.tracker = SessionTracker()
        self.camera = CameraWatch()
        self.start_counting()

    def record(self, captured_ms: float, frame: ProcessedFrame) -> list[Crossing]:
        """Count one processed frame. Runs on the event loop, like changes of setup.

        captured_ms is capture time for a camera and the video's own time for an upload.
        """
        self.processed_frames += 1
        if self.first_captured_ms is None:
            self.first_captured_ms = captured_ms
        self.duration_ms = max(self.duration_ms, captured_ms - self.first_captured_ms)
        if self.counter is None:
            return []
        self.recorded_at = time.monotonic()
        seen = observe(frame.vehicles, frame.width, frame.height)
        aspect = frame.width / frame.height
        crossings = self.counter.update(captured_ms, seen, aspect)
        self.visible = len(seen)
        self.inside = {v.track_id for v in seen if in_regions(self.regions, v.ground)}
        self.analytics.update(captured_ms, len(self.inside), crossings)
        self.traffic.update(captured_ms, seen, crossings, aspect, frame.pose)
        if self.journal is not None:
            self.journal.record(self, captured_ms, crossings)
        return crossings

    def record_failure(self, captured_ms: float) -> None:
        if self.counter is not None:
            self.traffic.failed(captured_ms)

    @property
    def age_s(self) -> float | None:
        """Time since the latest analysed frame of a running session."""
        if self.status is not SessionStatus.RUNNING or self.recorded_at is None:
            return None
        return time.monotonic() - self.recorded_at


class SessionObserver(Protocol):
    """Told when a session begins and ends, on the event loop."""

    def begun(self, session: Session, token_hash: bytes) -> None: ...
    def ended(self, session: Session) -> None: ...


@dataclass(eq=False)
class Workspace:
    id: str
    token_hash: bytes = b""
    sessions: dict[str, Session] = field(default_factory=dict)


def hash_token(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


class SessionRegistry:
    def __init__(
        self,
        max_live: int,
        grace_s: float,
        dead_band: float = 0.01,
        clock: Callable[[], float] = time.monotonic,
        congestion: CongestionSettings | None = None,
        observer: SessionObserver | None = None,
        time_limit_s: float = 0,
        max_per_visitor: int = 0,
    ) -> None:
        self._observer = observer
        self._max_live = max_live
        self._time_limit_s = time_limit_s  # for cameras. 0 is no limit, also below
        self._max_per_visitor = max_per_visitor
        self._grace_s = grace_s
        self._dead_band = dead_band
        self._clock = clock
        self._congestion = congestion or CongestionSettings()
        self.memory_full = False  # set from outside. Sessions in progress go on
        self._workspaces: dict[bytes, Workspace] = {}  # keyed by token hash, oldest first

    # Workspaces

    def create_workspace(self) -> tuple[Workspace, str]:
        self._make_room()
        token = secrets.token_urlsafe(32)
        workspace = Workspace(str(uuid.uuid4()), hash_token(token))
        self._workspaces[workspace.token_hash] = workspace
        return workspace, token

    def adopt(self, token_hash: bytes, workspace_id: str) -> Workspace:
        """Continue with a workspace that was saved before a restart."""
        workspace = self._workspaces.get(token_hash)
        if workspace is None:
            self._make_room()
            workspace = self._workspaces[token_hash] = Workspace(workspace_id, token_hash)
        return workspace

    def _make_room(self) -> None:
        if len(self._workspaces) >= MAX_WORKSPACES:
            idle = next(
                (k for k, w in self._workspaces.items() if not self._active(w)),
                None,
            )
            if idle is None:
                raise ServerFullError
            del self._workspaces[idle]

    def authenticate(self, token: str) -> Workspace:
        workspace = self._workspaces.get(hash_token(token))
        if workspace is None:
            raise UnauthorizedError
        return workspace

    def delete_workspace(self, token: str) -> None:
        workspace = self.authenticate(token)
        for session in self._active(workspace):
            self.finish(session, SessionStatus.INTERRUPTED)
        del self._workspaces[hash_token(token)]

    # Sessions

    def create_session(
        self,
        workspace: Workspace,
        name: str,
        image_size: int,
        lines: Sequence[Line] = (),
        regions: Sequence[Region] = (),
        source: Source = Source.CAMERA,
        max_fps: int = MAX_FPS,
        calibration: Calibration | None = None,
        alerts: AlertSettings | None = None,
    ) -> Session:
        if len(workspace.sessions) >= MAX_SESSIONS_PER_WORKSPACE:
            oldest = next(
                (s for s in workspace.sessions.values() if s.status not in ACTIVE),
                None,
            )
            if oldest is None:
                raise ServerFullError
            del workspace.sessions[oldest.id]
        session = Session(
            workspace.id,
            name,
            image_size,
            tuple(lines),
            tuple(regions),
            self._dead_band,
            source,
            max_fps,
            calibration,
            alerts or AlertSettings(),
            self._congestion,
        )
        workspace.sessions[session.id] = session
        return session

    def get(self, workspace: Workspace, session_id: str) -> Session:
        session = workspace.sessions.get(session_id)
        if session is None:
            raise SessionNotFoundError
        return session

    def delete_session(self, workspace: Workspace, session_id: str) -> None:
        if self.get(workspace, session_id).status in ACTIVE:
            raise SessionRunningError
        del workspace.sessions[session_id]

    # Live lifecycle

    def begin(self, session: Session, token_hash: bytes) -> None:
        session.begin()
        if self._observer is not None:
            self._observer.begun(session, token_hash)

    def attach(
        self,
        workspace: Workspace,
        session_id: str,
        disconnect: Callable[[], None],
        visitor: str = "",
    ) -> bool:
        """Connect to a session. Returns True when it resumes an earlier connection.

        A second connection replaces the first: after a network change the server may not yet know
        that the old connection is dead.
        """
        self.sweep()
        session = self.get(workspace, session_id)
        if session.status in (SessionStatus.COMPLETED, SessionStatus.INTERRUPTED):
            raise SessionFinishedError
        resumed = session.status is SessionStatus.RUNNING
        if not resumed:
            # A page reload abandons its session; free that slot for the same visitor.
            for other in self._active(workspace):
                if other.source is Source.CAMERA and other.disconnect is None:
                    self.finish(other, SessionStatus.INTERRUPTED)
            if self.memory_full or self.live_count >= self._max_live:
                raise ServerFullError
            if self._max_per_visitor and self._visiting(visitor) >= self._max_per_visitor:
                raise VisitorLimitError
            session.visitor = visitor
            if self._time_limit_s:
                session.deadline = self._clock() + self._time_limit_s
            self.begin(session, workspace.token_hash)
        elif session.disconnect is not None:
            session.disconnect()
        session.disconnect = disconnect
        session.disconnected_at = None
        return resumed

    def detach(self, session: Session, disconnect: Callable[[], None]) -> None:
        """Start the reconnect period, unless a newer connection has taken over."""
        # Not `is`: each access to a bound method creates a new object, so it never matches.
        if session.disconnect == disconnect:
            session.disconnect = None
            session.disconnected_at = self._clock()

    def finish(self, session: Session, status: SessionStatus) -> None:
        if session.status not in ACTIVE:
            return
        session.status = status
        session.ended_at = datetime.now(UTC)
        session.tracker = session.camera = None
        session.traffic.forget_vehicles()
        session.visible, session.inside = 0, set()
        session.counter = None  # holds temporary vehicle IDs; the totals are kept
        session.disconnected_at = None
        disconnect, session.disconnect = session.disconnect, None
        if disconnect is not None:
            disconnect()
        if self._observer is not None:
            self._observer.ended(session)

    def sweep(self) -> None:
        """End sessions whose reconnect period or time limit has passed."""
        now = self._clock()
        for workspace in self._workspaces.values():
            for session in self._active(workspace):
                since = session.disconnected_at
                if since is not None and now - since >= self._grace_s:
                    self.finish(session, SessionStatus.INTERRUPTED)
                elif session.deadline is not None and now >= session.deadline:
                    session.timed_out = True
                    self.finish(session, SessionStatus.COMPLETED)

    def close(self) -> None:
        for workspace in self._workspaces.values():
            for session in self._active(workspace):
                self.finish(session, SessionStatus.INTERRUPTED)

    @property
    def live_count(self) -> int:
        """Camera sessions holding a tracker, including those waiting for a reconnect."""
        return sum(
            s.source is Source.CAMERA for w in self._workspaces.values() for s in self._active(w)
        )

    def _visiting(self, visitor: str) -> int:
        return sum(
            s.source is Source.CAMERA and s.visitor == visitor
            for w in self._workspaces.values()
            for s in self._active(w)
        )

    @staticmethod
    def _active(workspace: Workspace) -> list[Session]:
        return [s for s in workspace.sessions.values() if s.status in ACTIVE]
