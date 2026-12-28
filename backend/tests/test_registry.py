import pytest

from roadlens.sessions import registry as module
from roadlens.sessions.registry import (
    ServerFullError,
    SessionFinishedError,
    SessionNotFoundError,
    SessionRegistry,
    SessionStatus,
    UnauthorizedError,
)


class Clock:
    now = 0.0

    def __call__(self):
        return self.now


class Peer:
    closed = 0

    def disconnect(self):
        self.closed += 1


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def registry(clock):
    return SessionRegistry(max_live=2, grace_s=30, clock=clock)


def start(registry, workspace):
    session, peer = registry.create_session(workspace, "s", 640), Peer()
    registry.attach(workspace, session.id, peer.disconnect)
    return session, peer, peer.disconnect


def test_token_is_stored_only_as_a_hash(registry):
    _, token = registry.create_workspace()
    assert token not in repr(registry._workspaces)
    with pytest.raises(UnauthorizedError):
        registry.authenticate(token + "x")


def test_reconnect_within_grace_keeps_the_tracker(registry, clock):
    workspace, _ = registry.create_workspace()
    session, _, close = start(registry, workspace)
    tracker = session.tracker
    registry.detach(session, close)
    clock.now = 29
    assert registry.attach(workspace, session.id, Peer().disconnect) is True
    assert session.tracker is tracker


def test_grace_expiry_releases_the_tracker_and_slot(registry, clock):
    workspace, _ = registry.create_workspace()
    session, _, close = start(registry, workspace)
    registry.detach(session, close)
    clock.now = 30
    registry.sweep()
    assert (session.status, session.tracker) == (SessionStatus.INTERRUPTED, None)
    assert registry.live_count == 0
    with pytest.raises(SessionFinishedError):
        registry.attach(workspace, session.id, Peer().disconnect)


def test_new_connection_replaces_the_old_one(registry):
    workspace, _ = registry.create_workspace()
    session, old, old_close = start(registry, workspace)
    new_close = Peer().disconnect
    registry.attach(workspace, session.id, new_close)
    assert old.closed == 1
    registry.detach(session, old_close)  # the late clean-up of the old one changes nothing
    assert session.disconnect == new_close


def test_live_limit(registry):
    for _ in range(2):
        start(registry, registry.create_workspace()[0])
    with pytest.raises(ServerFullError):
        start(registry, registry.create_workspace()[0])


def test_page_reload_frees_the_visitors_own_slot(registry):
    start(registry, registry.create_workspace()[0])
    workspace, _ = registry.create_workspace()
    abandoned, _, close = start(registry, workspace)
    registry.detach(abandoned, close)
    start(registry, workspace)
    assert abandoned.status is SessionStatus.INTERRUPTED


def test_other_workspace_cannot_see_a_session(registry):
    session, *_ = start(registry, registry.create_workspace()[0])
    stranger, _ = registry.create_workspace()
    with pytest.raises(SessionNotFoundError):
        registry.attach(stranger, session.id, Peer().disconnect)


def test_deleting_a_workspace_closes_its_streams(registry):
    workspace, token = registry.create_workspace()
    session, peer, _ = start(registry, workspace)
    registry.delete_workspace(token)
    assert (peer.closed, session.tracker, registry.live_count) == (1, None, 0)


def test_stored_history_is_bounded(registry, monkeypatch):
    monkeypatch.setattr(module, "MAX_WORKSPACES", 3)
    monkeypatch.setattr(module, "MAX_SESSIONS_PER_WORKSPACE", 3)
    workspace = None
    for _ in range(10):
        workspace, _ = registry.create_workspace()
    for _ in range(10):
        registry.create_session(workspace, "s", 640)
    assert len(registry._workspaces) == 3
    assert len(workspace.sessions) == 3
