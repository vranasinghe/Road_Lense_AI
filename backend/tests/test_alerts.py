"""Alert state changes, on SYNTHETIC levels."""

import pytest

from app.analytics.alerts import MAX_ALERTS, AlertMonitor, AlertSettings
from app.analytics.congestion import Level

FREE, LIGHT, MODERATE, HEAVY, SEVERE = (
    Level.FREE_FLOW,
    Level.LIGHT,
    Level.MODERATE,
    Level.HEAVY,
    Level.SEVERE,
)
UNKNOWN = Level.INSUFFICIENT_DATA


class Watch:
    def __init__(self, **settings):
        self.monitor, self.now = AlertMonitor(AlertSettings(**settings)), 0

    def see(self, level, seconds):
        for _ in range(round(seconds * 2)):
            self.now += 500
            self.monitor.update(self.now, level)
        return self

    @property
    def alerts(self):
        return self.monitor.alerts


def test_an_alert_is_raised_only_after_confirmation():
    watch = Watch().see(FREE, 10).see(HEAVY, 30)
    assert watch.alerts == []
    assert watch.monitor.confirming_since == 10_500
    watch.see(HEAVY, 1)
    (alert,) = watch.alerts
    assert (alert.began_ms, alert.raised_ms, alert.peak) == (10_500, 40_500, HEAVY)
    assert watch.monitor.active == alert


def test_lasting_congestion_raises_one_alert():
    assert len(Watch().see(HEAVY, 3600).alerts) == 1


def test_short_congestion_raises_none():
    watch = Watch()
    for _ in range(20):
        watch.see(SEVERE, 29).see(MODERATE, 1)
    assert watch.alerts == []


def test_a_level_below_the_chosen_one_raises_none():
    assert Watch().see(MODERATE, 600).alerts == []
    assert len(Watch(level=MODERATE).see(MODERATE, 60).alerts) == 1


def test_getting_worse_updates_the_same_alert():
    watch = Watch().see(HEAVY, 40).see(SEVERE, 40).see(HEAVY, 40)
    (alert,) = watch.alerts
    assert (alert.number, alert.peak) == (1, SEVERE)


def test_an_alert_ends_after_lasting_recovery():
    watch = Watch().see(HEAVY, 40).see(LIGHT, 15)
    assert watch.monitor.active
    watch.see(LIGHT, 1)
    assert watch.monitor.active is None
    assert watch.alerts[0].end_reason == "recovered"


def test_a_brief_recovery_does_not_end_it():
    watch = Watch().see(HEAVY, 40)
    for _ in range(10):
        watch.see(LIGHT, 14).see(HEAVY, 1)
    assert len(watch.alerts) == 1
    assert watch.monitor.active


def test_congestion_that_soon_returns_is_the_same_episode():
    watch = Watch().see(HEAVY, 40).see(FREE, 30).see(SEVERE, 31)
    (alert,) = watch.alerts
    assert (alert.ended_ms, alert.peak) == (None, SEVERE)


def test_congestion_that_returns_later_is_a_new_alert():
    watch = Watch().see(HEAVY, 40).see(FREE, 120).see(HEAVY, 40)
    assert [a.number for a in watch.alerts] == [1, 2]
    assert watch.alerts[0].ended_ms is not None


def test_unknown_levels_never_raise_an_alert_and_restart_the_wait():
    watch = Watch().see(UNKNOWN, 600).see(HEAVY, 20).see(UNKNOWN, 1).see(HEAVY, 20)
    assert watch.alerts == []


def test_an_alert_ends_when_nobody_can_tell_any_more():
    watch = Watch().see(HEAVY, 40).see(UNKNOWN, 59)
    assert watch.monitor.active
    watch.see(UNKNOWN, 2)
    assert watch.alerts[0].end_reason == "data_lost"


def test_a_gap_restarts_the_wait():
    watch = Watch().see(HEAVY, 25)
    watch.now += 10_000
    assert watch.see(HEAVY, 25).alerts == []
    assert len(watch.see(HEAVY, 10).alerts) == 1


def test_alerts_can_be_turned_off_and_on():
    watch = Watch().see(HEAVY, 40)
    watch.monitor.configure(AlertSettings(level=None))
    assert watch.alerts[0].end_reason == "settings_changed"
    assert len(watch.see(SEVERE, 600).alerts) == 1
    watch.monitor.configure(AlertSettings(level=HEAVY, confirm_ms=5000))
    assert len(watch.see(SEVERE, 6).alerts) == 2


def test_the_same_settings_again_change_nothing():
    watch = Watch().see(HEAVY, 40)
    watch.monitor.configure(AlertSettings())
    assert watch.monitor.active


def test_the_history_is_bounded_and_keeps_the_newest():
    watch = Watch(confirm_ms=5000)
    for _ in range(MAX_ALERTS + 5):
        watch.see(HEAVY, 6).see(FREE, 90)
    assert len(watch.alerts) == MAX_ALERTS
    assert watch.alerts[-1].number == MAX_ALERTS + 5


@pytest.mark.parametrize(
    "bad", [{"level": FREE}, {"level": UNKNOWN}, {"confirm_ms": 1000}, {"confirm_ms": 1e9}]
)
def test_unusable_settings_are_refused(bad):
    with pytest.raises(ValueError):
        AlertSettings(**bad)
