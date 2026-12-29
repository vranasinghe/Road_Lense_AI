"""Saves sessions to the database every few seconds, and again when they end.

Monitoring never waits for the database. If saving fails, the records wait and are tried again.
"""

import asyncio
import time
from collections.abc import Callable
from typing import TypeVar

import structlog
from sqlalchemy.exc import SQLAlchemyError

from app.repositories.history import HistoryStore, is_outage
from app.repositories.records import ModelRef, SessionBatch
from app.services.journal import Journal
from app.services.registry import Session, Source

log = structlog.get_logger()
T = TypeVar("T")

CLOSE_TIMEOUT_S = 15
RETENTION_EVERY_S = 3600
MAX_REFUSALS = 5  # after which a batch that the database refuses is given up
MAX_WAITING_SESSIONS = 200  # ended sessions kept while the database is away


class HistoryUnavailableError(Exception):
    """The database is off, unreachable or not migrated."""


class Recorder:
    def __init__(self, store: HistoryStore, interval_s: float, retention_days: int) -> None:
        self.store = store
        self.model: ModelRef | None = None
        self.available = False
        self._reported: bool | None = None
        self._interval_s = interval_s
        self.retention_days = retention_days
        self._sessions: dict[str, tuple[Session, Journal]] = {}  # with something left to save
        self._refusals: dict[str, int] = {}
        self._wake = asyncio.Event()
        self._stopping = False
        # Saving and deleting take turns, so a save can never bring back what was just deleted.
        self._turn = asyncio.Lock()
        self._task: asyncio.Task[None] | None = None
        self._cleaned: float | None = None

    # Called by the registry, on the event loop

    def begun(self, session: Session, token_hash: bytes) -> None:
        session.journal = Journal(token_hash, session.source is Source.CAMERA, self.model)
        self._sessions[session.id] = (session, session.journal)

    def ended(self, session: Session) -> None:
        self._wake.set()

    # Reading and deleting

    async def save_now(self, batch: SessionBatch) -> None:
        async with self._turn:
            await self.read(self.store.save, batch)

    async def read(self, query: Callable[..., T], *arguments: object) -> T:
        if not self.available:
            raise HistoryUnavailableError
        try:
            return await asyncio.to_thread(query, *arguments)
        except SQLAlchemyError as error:
            if not is_outage(error):
                raise
            raise HistoryUnavailableError from error

    async def delete_session(self, workspace_id: str, session_id: str) -> bool:
        async with self._turn:
            deleted = await self.read(self.store.delete_session, workspace_id, session_id)
            self._drop(lambda s: s.id == session_id and s.workspace_id == workspace_id)
        return deleted

    async def delete_workspace(self, workspace_id: str) -> None:
        async with self._turn:
            await self.read(self.store.delete_workspace, workspace_id)
            self._drop(lambda s: s.workspace_id == workspace_id)

    def _drop(self, chosen: Callable[[Session], bool]) -> None:
        for session, journal in list(self._sessions.values()):
            if chosen(session):
                journal.dropped = True
                del self._sessions[session.id]

    # Saving

    def start(self) -> None:
        self._task = asyncio.create_task(self._run())

    async def close(self) -> None:
        """Save what is left. The registry has already ended every session."""
        self._stopping = True
        self._wake.set()
        if self._task is not None:
            _, late = await asyncio.wait({self._task}, timeout=CLOSE_TIMEOUT_S)
            for task in late:
                task.cancel()
            if self._sessions:
                log.error("history_lost_at_shutdown", sessions=len(self._sessions))
        await asyncio.to_thread(self.store.close)

    async def _run(self) -> None:
        prepared = False
        while True:
            stopping = self._stopping
            try:
                prepared = prepared or await asyncio.to_thread(self.store.prepare)
                self._report(prepared, "not_migrated")
                if prepared:
                    await self.save_all()
                    await self._clean()
            except Exception as error:
                self._report(False, type(error).__name__)
            if stopping:
                return
            self._wake.clear()
            if self._stopping:
                continue
            try:
                async with asyncio.timeout(self._interval_s):
                    await self._wake.wait()
            except TimeoutError:
                pass

    def _report(self, available: bool, reason: str) -> None:
        """Log changes only. An outage would otherwise fill the log."""
        if available != self._reported:
            if available:
                log.info("history_available")
            else:
                log.error("history_unavailable", reason=reason)
        self._reported = self.available = available

    async def save_all(self) -> None:
        outage: Exception | None = None
        for session, journal in list(self._sessions.values()):
            async with self._turn:
                batch = journal.take(session)
                if batch is not None:
                    try:
                        await asyncio.to_thread(self.store.save, batch)
                        self._refusals.pop(session.id, None)
                    except Exception as error:
                        journal.restore(session, batch)
                        if is_outage(error):
                            outage = error
                            break
                        self._refused(session, journal, error)
                if journal.finished:
                    self._sessions.pop(session.id, None)
        self._limit()
        if outage is not None:
            raise outage

    def _refused(self, session: Session, journal: Journal, error: Exception) -> None:
        """Not an outage, so trying again may never help. It must not disturb other sessions."""
        count = self._refusals[session.id] = self._refusals.get(session.id, 0) + 1
        log.error("history_refused", session_id=session.id, error=type(error).__name__)
        if count >= MAX_REFUSALS:
            self._refusals.pop(session.id)
            journal.dropped = True

    def _limit(self) -> None:
        ended = [k for k, (session, _) in self._sessions.items() if session.ended_at is not None]
        for key in ended[: max(0, len(ended) - MAX_WAITING_SESSIONS)]:
            del self._sessions[key]
            log.error("history_session_lost", session_id=key)

    async def _clean(self) -> None:
        now = time.monotonic()
        if self._cleaned is not None and now - self._cleaned < RETENTION_EVERY_S:
            return
        self._cleaned = now
        async with self._turn:
            removed = await asyncio.to_thread(self.store.expire, self.retention_days)
        if removed:
            log.info("history_expired", sessions=removed)
