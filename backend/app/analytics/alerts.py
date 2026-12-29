"""Congestion alerts: raised only when congestion lasts, and once for each episode."""

import math
from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass, replace

from app.analytics.congestion import LEVELS, Level
from app.vision.types import MAX_GAP_MS

MAX_ALERTS = 20
CLEAR_MS = 15_000.0  # below the chosen level for this long ends the alert
REPEAT_MS = 60_000.0  # congestion returning sooner than this is the same episode
UNKNOWN_MS = 60_000.0  # without a level for this long, nobody knows if it still holds


@dataclass(frozen=True, slots=True)
class AlertSettings:
    level: Level | None = Level.HEAVY  # the lowest level to report, or None for no alerts
    confirm_ms: float = 30_000

    def __post_init__(self) -> None:
        if self.level is not None and self.level not in LEVELS[1:]:
            raise ValueError("alerts can start at light, moderate, heavy or severe")
        if not 5000 <= self.confirm_ms <= 600_000:
            raise ValueError("congestion must be confirmed for 5 to 600 s")


@dataclass(frozen=True, slots=True)
class Alert:
    number: int  # from 1, in order
    raised_ms: float
    began_ms: float  # when the congestion was first seen
    peak: Level
    ended_ms: float | None = None
    end_reason: str | None = None  # recovered, data_lost, settings_changed


class AlertMonitor:
    def __init__(self, settings: AlertSettings) -> None:
        self.settings = settings
        self._alerts: deque[Alert] = deque(maxlen=MAX_ALERTS)
        self._raised = 0
        self._began: float | None = None
        self._peak = Level.FREE_FLOW
        self._below_since: float | None = None
        self._unknown_since: float | None = None
        self._last_ms = -math.inf

    @property
    def alerts(self) -> list[Alert]:
        """Oldest first."""
        return list(self._alerts)

    def restore(self, alerts: Iterable[Alert]) -> None:
        """Hold alerts from an earlier period until they are saved."""
        self._alerts.extend(alerts)

    @property
    def active(self) -> Alert | None:
        last = self._alerts[-1] if self._alerts else None
        return last if last is not None and last.ended_ms is None else None

    @property
    def confirming_since(self) -> float | None:
        return self._began

    def configure(self, settings: AlertSettings) -> None:
        if settings == self.settings:
            return
        if self.active is not None:
            self._end(self._last_ms, "settings_changed")
        self.settings, self._began = settings, None

    def update(self, now: float, level: Level) -> None:
        gap, self._last_ms = now - self._last_ms, now
        if self.settings.level is None:
            return
        if gap > MAX_GAP_MS:
            self._began = self._below_since = None
        if level is Level.INSUFFICIENT_DATA:
            self._began = self._below_since = None
            if self._unknown_since is None:
                self._unknown_since = now
            if self.active and now - self._unknown_since >= UNKNOWN_MS:
                self._end(now, "data_lost")
            return
        self._unknown_since = None
        if LEVELS.index(level) >= LEVELS.index(self.settings.level):
            self._high(now, level)
        else:
            self._low(now)

    def _high(self, now: float, level: Level) -> None:
        self._below_since = None
        active = self.active
        if active is not None:
            if LEVELS.index(level) > LEVELS.index(active.peak):
                self._alerts[-1] = replace(active, peak=level)
            return
        if self._began is None:
            self._began, self._peak = now, level
        self._peak = max(self._peak, level, key=LEVELS.index)
        if now - self._began < self.settings.confirm_ms:
            return
        last = self._alerts[-1] if self._alerts else None
        if (
            last is not None
            and last.end_reason == "recovered"
            and last.ended_ms is not None
            and self._began - last.ended_ms < REPEAT_MS
        ):
            peak = max(last.peak, self._peak, key=LEVELS.index)
            self._alerts[-1] = replace(last, peak=peak, ended_ms=None, end_reason=None)
        else:
            self._raised += 1
            self._alerts.append(Alert(self._raised, now, self._began, self._peak))
        self._began = None

    def _low(self, now: float) -> None:
        self._began = None
        if self.active is None:
            return
        if self._below_since is None:
            self._below_since = now
        if now - self._below_since >= CLEAR_MS:
            self._end(now, "recovered")

    def _end(self, now: float, reason: str) -> None:
        self._alerts[-1] = replace(self._alerts[-1], ended_ms=now, end_reason=reason)
        self._below_since = None
