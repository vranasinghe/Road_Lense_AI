"""Totals and time buckets."""

import itertools
import random

import pytest

from app.analytics import traffic
from app.analytics.counting.counter import Crossing, Direction
from app.analytics.traffic import TrafficAnalytics
from app.vision.types import VehicleClass

CAR, BUS = VehicleClass.CAR, VehicleClass.BUS
FORWARD, REVERSE = Direction.FORWARD, Direction.REVERSE


numbers = itertools.count(1)


def crossing(direction=FORWARD, kind=CAR, line=0, share=1.0):
    return Crossing(next(numbers), 0.0, line, direction, kind, share)


def run(analytics, start, stop, step=500, visible=1):
    for now in range(start, stop + 1, step):
        analytics.update(now, visible, [])


def test_minute_boundaries():
    analytics = TrafficAnalytics()
    run(analytics, 5000, 64_500)  # the first frame sets minute 0, whatever its time
    analytics.update(64_999, 1, [crossing()])
    analytics.update(65_000, 1, [crossing(REVERSE)])  # exactly one minute after the first frame
    first, second = analytics.minutes()
    assert (first.index, first.observed_ms, first.crossings.total()) == (0, 60_000, 1)
    assert (second.index, second.observed_ms, second.crossings.total()) == (1, 0, 1)


def test_time_between_frames_is_shared_across_a_boundary():
    analytics = TrafficAnalytics()
    run(analytics, 0, 59_500)
    analytics.update(60_700, 1, [])
    assert [m.observed_ms for m in analytics.minutes()] == [60_000, 700]


def test_a_gap_is_missing_not_zero():
    analytics = TrafficAnalytics()
    run(analytics, 0, 10_000)
    run(analytics, 200_000, 210_000)
    assert [(m.index, m.observed_ms) for m in analytics.minutes()] == [(0, 10_000), (3, 10_000)]
    assert analytics.observed_ms == 20_000


def test_repeated_and_older_frames_change_nothing():
    analytics = TrafficAnalytics()
    run(analytics, 0, 1000)
    for now in (1000, 400):
        analytics.update(now, 9, [crossing()])
    assert (analytics.total, analytics.observed_ms) == (0, 1000)
    assert analytics.minutes()[0].max_visible == 1


def test_average_and_maximum_in_view():
    analytics = TrafficAnalytics()
    for now, visible in [(0, 2), (1000, 4), (3000, 0)]:
        analytics.update(now, visible, [])
    [minute] = analytics.minutes()
    assert minute.average_visible == pytest.approx((2 * 1 + 4 * 2) / 3)
    assert minute.max_visible == 4


def test_flow_needs_a_minute_and_states_its_window():
    analytics = TrafficAnalytics()
    run(analytics, 0, 59_000)
    analytics.update(59_500, 1, [crossing() for _ in range(3)])
    assert analytics.flow().per_hour is None
    analytics.update(60_000, 1, [])
    flow = analytics.flow()
    assert (flow.window_ms, flow.per_hour) == (60_000, 180)


def test_flow_uses_the_latest_minutes_and_only_observed_time():
    analytics = TrafficAnalytics()
    run(analytics, 0, 60_000)
    analytics.update(60_500, 1, [crossing() for _ in range(50)])
    run(analytics, 600_000, 720_000)  # ten minutes later
    analytics.update(720_500, 1, [crossing() for _ in range(4)])
    flow = analytics.flow()
    assert (flow.crossings, flow.window_ms) == (4, 120_500)


def test_flow_in_each_direction_adds_up_to_the_flow():
    analytics = TrafficAnalytics()
    run(analytics, 0, 120_000)
    analytics.update(120_500, 1, [*(crossing() for _ in range(3)), crossing(Direction.REVERSE)])
    flow = analytics.flow()
    ways = [flow.per_hour_in(d) for d in Direction]
    assert sorted(ways) == pytest.approx([3600 / 120.5, 3 * 3600 / 120.5])
    assert sum(ways) == pytest.approx(flow.per_hour)
    assert TrafficAnalytics().flow().per_hour_in(FORWARD) is None


def test_uncertain_types_are_separate_from_the_count():
    analytics = TrafficAnalytics()
    analytics.update(0, 1, [crossing(share=0.59), crossing(share=0.6)])
    assert (analytics.total, analytics.uncertain_types) == (2, 1)


def test_old_minutes_are_folded_so_memory_stays_bounded(monkeypatch):
    monkeypatch.setattr(traffic, "MAX_MINUTES", 3)
    analytics = TrafficAnalytics()
    for now in range(0, 600_000, 2000):
        analytics.update(now, 1, [crossing()] if now % 60_000 == 0 else [])
    minutes = analytics.minutes()
    assert [m.index for m in minutes] == [7, 8, 9]
    assert analytics.earlier_crossings == 7
    assert sum(m.crossings.total() for m in minutes) + 7 == analytics.total == 10


@pytest.mark.parametrize("seed", range(20))
def test_totals_always_reconcile(seed):
    rng = random.Random(seed)  # noqa: S311
    analytics, now, expected = TrafficAnalytics(), 0.0, 0
    for _ in range(2000):
        now += rng.choice([33, 80, 250, 1999, 2001, 90_000]) * rng.choice([1, 1, 1, -1, 0])
        fresh = now > analytics._last_ms or analytics._origin is None
        found = [
            crossing(rng.choice(list(Direction)), rng.choice(list(VehicleClass)), rng.randrange(4))
            for _ in range(rng.choice([0, 0, 0, 1, 3]))
        ]
        analytics.update(now, rng.randrange(5), found)
        now = max(now, analytics._last_ms)
        expected += len(found) if fresh else 0

        totals = analytics.totals
        assert analytics.total == expected
        for part in range(3):  # by line, by direction, by type
            groups = {key[part] for key in totals}
            assert (
                sum(sum(n for key, n in totals.items() if key[part] == group) for group in groups)
                == expected
            )
        assert min(totals.values(), default=0) >= 0
    minutes = analytics.minutes()
    assert sum(m.crossings.total() for m in minutes) + analytics.earlier_crossings == expected
    assert sum(m.observed_ms for m in minutes) == pytest.approx(analytics.observed_ms)
    assert all(m.observed_ms <= 60_000 + 1e-6 for m in minutes)


def test_a_crossing_delivered_again_changes_nothing():
    """The same event in the same frame, in a later frame, and after others."""
    analytics = TrafficAnalytics()
    first, second = crossing(), crossing(REVERSE, BUS, share=0.4)
    analytics.update(0, 1, [first, first])
    analytics.update(500, 1, [first, second])
    analytics.update(1000, 1, [second, first])
    assert analytics.total == analytics.rate()[0].crossings == 2
    assert (analytics.uncertain_types, analytics.minutes()[0].crossings.total()) == (1, 2)


def test_vehicles_per_minute_covers_exactly_the_last_60_seconds():
    analytics = TrafficAnalytics()
    for second in range(0, 181):  # one crossing every 5 s for a minute, then one every 10 s
        due = second and second % (5 if second <= 60 else 10) == 0
        analytics.update(second * 1000 + 500, 1, [crossing()] if due else [])
        if second == 59:
            assert analytics.rate()[1] is None  # not a full minute yet
        if second == 60:
            assert analytics.rate()[1] == pytest.approx(12, abs=0.3)
        if second == 90:
            assert analytics.rate()[0].crossings == 6 + 3  # 35 to 60 by fives, then 70, 80, 90
    recent, per_minute = analytics.rate()
    assert recent.crossings == 6 and per_minute == pytest.approx(6, abs=0.15)


def test_vehicles_per_minute_uses_only_observed_time():
    analytics = TrafficAnalytics()
    run(analytics, 0, 60_000)
    run(analytics, 100_000, 120_000)
    analytics.update(120_400, 1, [crossing() for _ in range(5)])
    recent, per_minute = analytics.rate()
    assert (recent.crossings, recent.window_ms, per_minute) == (5, 20_400, None)  # too little seen
    run(analytics, 120_900, 140_400)
    recent, per_minute = analytics.rate()
    assert recent.window_ms == 40_400
    assert per_minute == pytest.approx(5 / 40.4 * 60)


def test_rolling_memory_is_bounded():
    analytics = TrafficAnalytics()
    run(analytics, 0, 3_600_000, step=1000)
    assert len(analytics._seconds) <= traffic.FLOW_SECONDS
    assert analytics.flow().window_ms == pytest.approx(299_000, abs=1000)
