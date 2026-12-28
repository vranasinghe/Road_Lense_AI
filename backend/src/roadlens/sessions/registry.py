"""In-memory workspaces and sessions. PostgreSQL replaces the stored parts in a later phase.

Every method runs on the event loop thread, so no locks are needed.
"""

import hashlib
import secrets
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum

from roadlens.vision.tracker import SessionTracker

MAX_WORKSPACES = 1000
MAX_SESSIONS_PER_WORKSPACE = 100


class SessionStatus(StrEnum):
    CREATED = "created"
    RUNNING = "running"
    COMPLETED = "completed"
    INTERRUPTED = "interrupted"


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


@dataclass(eq=False)
class Session:
    workspace_id: str
    name: str
    image_size: int
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    status: SessionStatus = SessionStatus.CREATED
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    started_at: datetime | None = None
    ended_at: datetime | None = None
    processed_frames: int = 0
    dropped_frames: int = 0

    # Live state, never exposed or stored.
    tracker: SessionTracker | None = None
    last_sequence: int = -1
    last_captured_ms: float = -1.0
    disconnect: Callable[[], None] | None = None  # closes the current connection
    disconnected_at: float | None = None


@dataclass(eq=False)
class Workspace:
    id: str
    sessions: dict[str, Session] = field(default_factory=dict)


def _hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


class SessionRegistry:
    def __init__(
        self,
        max_live: int,
        grace_s: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._max_live = max_live
        self._grace_s = grace_s
        self._clock = clock
        self._workspaces: dict[bytes, Workspace] = {}  # keyed by token hash, oldest first

    # Workspaces

    def create_workspace(self) -> tuple[Workspace, str]:
        if len(self._workspaces) >= MAX_WORKSPACES:
            idle = next(
                (k for k, w in self._workspaces.items() if not self._running(w)),
                None,
            )
            if idle is None:
                raise ServerFullError
            del self._workspaces[idle]
        token = secrets.token_urlsafe(32)
        workspace = Workspace(id=str(uuid.uuid4()))
        self._workspaces[_hash(token)] = workspace
        return workspace, token

    def authenticate(self, token: str) -> Workspace:
        workspace = self._workspaces.get(_hash(token))
        if workspace is None:
            raise UnauthorizedError
        return workspace

    def delete_workspace(self, token: str) -> None:
        workspace = self.authenticate(token)
        for session in self._running(workspace):
            self.finish(session, SessionStatus.INTERRUPTED)
        del self._workspaces[_hash(token)]

    # Sessions

    def create_session(self, workspace: Workspace, name: str, image_size: int) -> Session:
        if len(workspace.sessions) >= MAX_SESSIONS_PER_WORKSPACE:
            oldest = next(
                (s for s in workspace.sessions.values() if s.status is not SessionStatus.RUNNING),
                None,
            )
            if oldest is None:
                raise ServerFullError
            del workspace.sessions[oldest.id]
        session = Session(workspace.id, name, image_size)
        workspace.sessions[session.id] = session
        return session

    def get(self, workspace: Workspace, session_id: str) -> Session:
        session = workspace.sessions.get(session_id)
        if session is None:
            raise SessionNotFoundError
        return session

    def delete_session(self, workspace: Workspace, session_id: str) -> None:
        if self.get(workspace, session_id).status is SessionStatus.RUNNING:
            raise SessionRunningError
        del workspace.sessions[session_id]

    # Live lifecycle

    def attach(self, workspace: Workspace, session_id: str, disconnect: Callable[[], None]) -> bool:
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
            for other in self._running(workspace):
                if other.disconnect is None:
                    self.finish(other, SessionStatus.INTERRUPTED)
            if self.live_count >= self._max_live:
                raise ServerFullError
            session.status = SessionStatus.RUNNING
            session.started_at = datetime.now(UTC)
            session.tracker = SessionTracker()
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
        if session.status is not SessionStatus.RUNNING:
            return
        session.status = status
        session.ended_at = datetime.now(UTC)
        session.tracker = None
        session.disconnected_at = None
        disconnect, session.disconnect = session.disconnect, None
        if disconnect is not None:
            disconnect()

    def sweep(self) -> None:
        """End sessions whose reconnect period has passed."""
        now = self._clock()
        for workspace in self._workspaces.values():
            for session in self._running(workspace):
                since = session.disconnected_at
                if since is not None and now - since >= self._grace_s:
                    self.finish(session, SessionStatus.INTERRUPTED)

    def close(self) -> None:
        for workspace in self._workspaces.values():
            for session in self._running(workspace):
                self.finish(session, SessionStatus.INTERRUPTED)

    @property
    def live_count(self) -> int:
        """Sessions holding a tracker, including those waiting for a reconnect."""
        return sum(len(self._running(w)) for w in self._workspaces.values())

    @staticmethod
    def _running(workspace: Workspace) -> list[Session]:
        return [s for s in workspace.sessions.values() if s.status is SessionStatus.RUNNING]
