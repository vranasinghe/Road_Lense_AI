"""Clock minutes, and what a session still has to save. No database."""

import pytest
from app_helpers import crossing, new_session, play

from app.analytics.congestion import Level
from app.analytics.minutes import MAX_WAITING, MinuteLog
from app.analytics.quality import Issue
from app.services import journal as journals

FREE, HEAVY, NONE = Level.FREE_FLOW, Level.HEAVY, Level.INSUFFICIENT_DATA
AT = 1_800_000_000_000.0  # a whole minute


def add(log, seconds, crossings=(), visible=0, level=NONE, score=None, issues=()):
    log.update(AT + seconds * 1000, visible, crossings, level, score, issues)


def test_minutes_follow_the_clock_not_the_start():
    log = MinuteLog()
    for second in range(50, 131):
        add(log, second, visible=2)
    first, second, third = log.take()
    assert [first.index, second.index, third.index] == [30_000_000 + n for n in range(3)]
    assert [m.observed_ms for m in (first, second, third)] == [10_000, 60_000, 10_000]
    assert second.vehicle_ms == 120_000


def test_a_gap_is_missing_and_not_zero():
    log = MinuteLog()
    add(log, 0)
    add(log, 1)
    add(log, 200)
    add(log, 201)
    assert [(m.index % 10, m.observed_ms) for m in log.take()] == [(0, 1000), (3, 1000)]


def test_levels_and_problems_are_weighted_by_time():
    log = MinuteLog()
    for half_second in range(80):
        level, score = (HEAVY, 0.8) if half_second < 60 else (FREE, 0.0)
        issues = [Issue.LOW_FPS] if half_second < 30 else [Issue.NO_REGION]
        add(log, half_second / 2, level=level, score=score, issues=issues)
    (minute,) = log.take()
    assert minute.level_ms == {HEAVY: 30_000, FREE: 9_500}
    assert minute.score_ms == pytest.approx(24_000)
    assert minute.flags == [Issue.LOW_FPS]  # a missing region is part of the setup, not a fault


def test_taking_gives_totals_so_far_and_keeps_only_the_latest_minute():
    log = MinuteLog()
    for second in range(0, 91):
        add(log, second, [crossing(1)] if second in (5, 70) else [])
    assert [m.crossings for m in log.take()] == [1, 1]
    assert log.take() == []
    add(log, 91, [crossing(2)])
    (minute,) = log.take()
    assert (minute.crossings, minute.observed_ms) == (2, 31_000)


def test_what_was_not_saved_comes_back_and_newer_totals_win():
    log = MinuteLog()
    for second in range(0, 91):
        add(log, second)
    failed = log.take()
    add(log, 92, [crossing(1)])
    log.restore(failed)
    first, second = log.take()
    assert (first.observed_ms, second.observed_ms, second.crossings) == (60_000, 32_000, 1)


def test_waiting_minutes_are_limited_and_the_loss_is_counted():
    log = MinuteLog()
    for minute in range(MAX_WAITING + 10):
        add(log, minute * 60)
    log.restore(log.take())
    assert log.lost_minutes == 10
    assert len(log.take()) == MAX_WAITING


def test_a_clock_that_steps_back_loses_no_crossing():
    log = MinuteLog()
    add(log, 10)
    add(log, 5, [crossing(1)])
    (minute,) = log.take()
    assert (minute.crossings, minute.observed_ms) == (1, 0)


# Journal


def test_a_batch_holds_only_what_is_new():
    session = new_session()
    play(session, 0, 5, crossings=2)
    first = session.journal.take(session)
    play(session, 5, 8, crossings=1)
    second = session.journal.take(session)
    assert [e.event_id for e in first.events] == [f"{session.id}:1:1", f"{session.id}:1:2"]
    assert [e.event_id for e in second.events] == [f"{session.id}:1:3"]
    assert (first.save_number, second.save_number) == (1, 2)
    assert second.periods[0].minutes[0].crossings == 3  # a total, not a change


def test_a_failed_batch_is_taken_again_with_what_came_later():
    session = new_session()
    play(session, 0, 5, crossings=2)
    failed = session.journal.take(session)
    play(session, 5, 8, crossings=1)
    session.journal.restore(session, failed)
    again = session.journal.take(session)
    assert [e.crossing.number for e in again.events] == [1, 2, 3]
    assert again.save_number > failed.save_number


def test_every_counting_period_is_kept_apart_even_after_a_failure():
    session = new_session()
    play(session, 0, 3, crossings=1)
    session.start_counting()
    play(session, 3, 6, crossings=1)
    failed = session.journal.take(session)
    assert [p.revision for p in failed.periods] == [1, 2]
    session.start_counting()
    play(session, 6, 9, crossings=1)
    session.journal.restore(session, failed)
    again = session.journal.take(session)
    assert [p.revision for p in again.periods] == [1, 2, 3]
    assert [sum(m.crossings for m in p.minutes) for p in again.periods] == [1, 1, 1]


def test_waiting_events_are_limited_and_the_loss_is_reported(monkeypatch):
    monkeypatch.setattr(journals, "MAX_WAITING_EVENTS", 5)
    session = new_session()
    play(session, 0, 10, crossings=8)
    batch = session.journal.take(session)
    assert (len(batch.events), batch.lost_records) == (5, 3)
    assert sum(m.crossings for m in batch.periods[0].minutes) == 8  # the totals stay right


def test_a_video_file_has_no_clock_time():
    session = new_session(uses_clock=False)
    play(session, 0, 5, crossings=1)
    batch = session.journal.take(session)
    assert batch.clock_offset_ms is None
    assert batch.periods[0].minutes[0].index == 0


def test_the_clock_is_set_again_after_the_computer_slept():
    now = [AT / 1000]
    session = new_session(clock=lambda: now[0])
    play(session, 0, 2)
    now[0] += 602  # the capture clock stood still for ten of these minutes
    play(session, 2, 4)
    minutes = session.journal.take(session).periods[0].minutes
    assert [m.index - 30_000_000 for m in minutes] == [0, 10]


def test_the_last_batch_is_final_and_nothing_follows():
    session = new_session()
    play(session, 0, 2)
    session.end()
    batch = session.journal.take(session)
    assert batch.final and session.journal.finished
    session.journal.restore(session, batch)
    assert not session.journal.finished
    assert session.journal.take(session).final
    assert session.journal.take(session) is None
