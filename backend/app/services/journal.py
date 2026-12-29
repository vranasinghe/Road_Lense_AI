"""What a session still has to save. Runs on the event loop, with the counting itself.

Only what is new waits here. A failed save gives its records back, so nothing is lost while the
database is away, up to fixed limits. Beyond them the session says how many records are missing.
"""

import dataclasses
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from app.analytics.alerts import Alert
from app.analytics.counting.counter import Crossing
from app.analytics.intelligence import TrafficIntelligence
from app.analytics.minutes import MinuteLog
from app.repositories.records import EventRecord, ModelRef, PeriodRecord, SessionBatch

if TYPE_CHECKING:
    from app.services.registry import Session

MAX_WAITING_EVENTS = 20_000
MAX_PERIODS = 1000  # counting periods stored for one session
# The capture clock may stop while a computer sleeps. Later than this, it is set again.
CLOCK_SLIP_MS = 5000.0


@dataclass(slots=True)
class _Period:
    record: PeriodRecord
    traffic: TrafficIntelligence
    minutes: MinuteLog = field(default_factory=MinuteLog)
    last_ms: float = 0.0
    closed: bool = False
    saved_alerts: list[Alert] = field(default_factory=list)

    def alerts(self, final: bool) -> list[Alert]:
        reason = "session_ended" if final else "setup_changed"
        return [
            dataclasses.replace(a, ended_ms=self.last_ms, end_reason=reason)
            if a.ended_ms is None and (final or self.closed)
            else a
            for a in self.traffic.alerts.alerts
        ]


class Journal:
    def __init__(
        self,
        token_hash: bytes,
        uses_clock: bool,
        model: ModelRef | None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._token_hash = token_hash
        self._uses_clock = uses_clock  # a video file does not say when it was filmed
        self._model = model
        self._clock = clock
        self._offset: float | None = None if uses_clock else 0.0
        self._origin: float | None = None if uses_clock else 0.0
        self._periods: dict[int, _Period] = {}
        self._stored: set[int] = set()  # periods seen so far, for the limit
        self._events: list[EventRecord] = []
        self._lost = 0
        self._saves = 0
        self._final_taken = False
        self.dropped = False  # deleted by the visitor: never save it again

    def record(self, session: "Session", captured_ms: float, crossings: Sequence[Crossing]) -> None:
        """Add one counted frame."""
        if self.dropped:
            return
        clock = captured_ms + self._to_clock(captured_ms)
        if self._origin is None:
            self._origin = captured_ms
        period = self._period(session, captured_ms)
        if period is None:
            self._lost += len(crossings)
            return
        period.last_ms = captured_ms
        current = session.traffic.congestion.current
        period.minutes.update(
            clock,
            len(session.inside),
            crossings,
            current.level,
            current.score,
            session.traffic.issues,
        )
        for crossing in crossings:
            event_id = f"{session.id}:{session.revision}:{crossing.number}"
            self._events.append(EventRecord(event_id, session.revision, crossing, clock))
        self._limit()

    def _to_clock(self, captured_ms: float) -> float:
        if self._uses_clock:
            offset = self._clock() * 1000 - captured_ms
            if self._offset is None or offset - self._offset > CLOCK_SLIP_MS:
                self._offset = offset
        return self._offset or 0.0

    def _period(self, session: "Session", captured_ms: float) -> _Period | None:
        """The current period, noticed at its first frame. One without frames is never stored."""
        period = self._periods.get(session.revision)
        if period is None:
            if session.revision not in self._stored and len(self._stored) >= MAX_PERIODS:
                return None
            self._stored.add(session.revision)
            for other in self._periods.values():
                other.closed = True
            period = self._periods[session.revision] = _Period(
                _describe(session, round(captured_ms - (self._origin or 0.0))), session.traffic
            )
        return period

    def _limit(self) -> None:
        excess = len(self._events) - MAX_WAITING_EVENTS
        if excess > 0:
            del self._events[:excess]
            self._lost += excess

    @property
    def finished(self) -> bool:
        """Nothing will ever need saving again."""
        return self.dropped or self._final_taken

    def take(self, session: "Session") -> SessionBatch | None:
        """Everything not yet saved. Give it back with restore() if saving fails."""
        if self.finished or session.started_at is None:
            return None
        final = session.ended_at is not None
        periods = []
        for revision, period in list(self._periods.items()):
            alerts = period.alerts(final)
            changed = [a for a in alerts if a not in period.saved_alerts]
            period.saved_alerts = alerts
            # An alert setting may have changed since the period began.
            settings = {**period.record.settings, **_alert_settings(session)}
            periods.append(
                dataclasses.replace(
                    period.record,
                    settings=period.record.settings if period.closed else settings,
                    minutes=period.minutes.take(),
                    alerts=changed,
                )
            )
            self._lost += period.minutes.lost_minutes
            period.minutes.lost_minutes = 0
            if period.closed:
                del self._periods[revision]
        events, self._events = self._events, []
        self._saves += 1
        self._final_taken = final
        return SessionBatch(
            id=session.id,
            workspace_id=session.workspace_id,
            token_hash=self._token_hash,
            name=session.name,
            source=session.source,
            status=session.status,
            image_size=session.image_size,
            max_fps=session.max_fps,
            processed_frames=session.processed_frames,
            dropped_frames=session.dropped_frames,
            duration_ms=round(session.duration_ms),
            lost_records=self._lost,
            created_at=session.created_at,
            started_at=session.started_at,
            ended_at=session.ended_at,
            save_number=self._saves,
            origin_ms=self._origin or 0.0,
            clock_offset_ms=self._offset if self._uses_clock else None,
            model=self._model,
            periods=periods,
            events=events,
        )

    def restore(self, session: "Session", batch: SessionBatch) -> None:
        self._final_taken = False
        self._events[:0] = batch.events
        self._limit()
        waiting = {}
        for record in batch.periods:
            period = self._periods.get(record.revision)
            if period is None:  # it had already closed, and its alerts were already final
                period = _Period(record, TrafficIntelligence(), closed=True)
                period.saved_alerts = []
                period.traffic.alerts.restore(record.alerts)
            else:
                period.saved_alerts = [a for a in period.saved_alerts if a not in record.alerts]
            period.minutes.restore(record.minutes)
            waiting[record.revision] = period
        self._periods = waiting | {k: v for k, v in self._periods.items() if k not in waiting}


def _alert_settings(session: "Session") -> dict[str, Any]:
    level = session.alerts.level
    return {
        "alert_level": None if level is None else str(level),
        "alert_confirm_ms": session.alerts.confirm_ms,
    }


def _describe(session: "Session", started_ms: int) -> PeriodRecord:
    speed = session.calibration
    return PeriodRecord(
        revision=session.revision,
        lines=[dataclasses.asdict(line) for line in session.lines],
        regions=[dataclasses.asdict(region) for region in session.regions],
        settings={
            "dead_band": session.dead_band,
            "congestion": dataclasses.asdict(session.congestion),
            **_alert_settings(session),
        },
        calibration=None if speed is None else (speed.first, speed.second, speed.distance_m),
        started_ms=started_ms,
    )
