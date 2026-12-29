"""Data integrity on a real PostgreSQL. The traffic in these tests is invented."""

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from app_helpers import LINE, START, new_session, play, renumbered, saved
from conftest import migrate
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError, OperationalError

from app.analytics.speed import Calibration
from app.models.tables import Base
from app.repositories.database import alembic_config, is_current, make_engine
from app.repositories.history import HistoryStore, is_outage
from app.repositories.reads import (
    DateRange,
    HistoryReader,
    Interval,
    NoClockError,
    TooManyBucketsError,
)
from app.services.registry import SessionStatus
from app.vision.types import VehicleClass

UTC_ZONE = ZoneInfo("UTC")
TABLES = {
    "calibration_records",
    "congestion_alerts",
    "crossing_events",
    "deletions",
    "model_versions",
    "monitoring_sessions",
    "source_configurations",
    "traffic_aggregates",
    "workspaces",
}


def one(store, sql, **values):
    with store.engine.connect() as connection:
        return connection.execute(text(sql), values).scalar_one()


def count(store, table):
    return one(store, f"SELECT count(*) FROM {table}")  # noqa: S608 - a name from this file


@pytest.fixture
def read(store):
    return HistoryReader(store.engine)


def find(read, session):
    stored = read.session(session.workspace_id, session.id)
    assert stored is not None
    return stored


# Migrations


def test_migrations_match_the_models_and_can_be_undone(database):
    engine = make_engine(database)
    try:
        with engine.connect() as connection:
            assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []
        assert set(inspect(engine).get_table_names()) == TABLES | {"alembic_version"}
        assert is_current(engine)
        migrate(database, "base")
        assert set(inspect(engine).get_table_names()) == {"alembic_version"}
        assert not is_current(engine)
        store = HistoryStore(database)
        assert store.prepare() is False
        store.close()
        migrate(database, "head")
        assert is_current(engine)
    finally:
        migrate(database, "head")
        engine.dispose()


def test_saved_counts_survive_the_two_new_classes(database, store):
    """Going back is refused, and changes nothing, once a three-wheeler or van was counted."""

    def move(command_, revision):
        config = alembic_config()
        with store.engine.begin() as connection:
            config.attributes["connection"] = connection
            command_(config, revision)

    def totals():
        query = "SELECT crossings, car, three_wheeler, van FROM traffic_aggregates"
        with store.engine.connect() as connection:
            return tuple(connection.execute(text(query)).one())

    session = new_session()
    play(session, 0, 2, crossings=3, kind=VehicleClass.CAR)
    saved(store, session)
    try:
        move(command.downgrade, "0001")
        assert one(store, "SELECT car FROM traffic_aggregates") == 3
        move(command.upgrade, "head")
        assert totals() == (3, 3, 0, 0)
        play(session, 2, 4, crossings=1, kind=VehicleClass.THREE_WHEELER)
        saved(store, session)
        assert totals() == (4, 3, 1, 0)
        with pytest.raises(IntegrityError):
            move(command.downgrade, "0001")
        assert totals() == (4, 3, 1, 0)
    finally:
        migrate(database, "head")


# Events


def test_an_event_keeps_everything_that_was_asked_for(store):
    session = new_session()
    play(session, 0, 2, crossings=1, kind=VehicleClass.BUS)
    saved(store, session)
    with store.engine.connect() as connection:
        query = """SELECT e.*, version FROM crossing_events e
            JOIN model_versions m ON m.id = e.model_version_id"""
        row = connection.execute(text(query)).mappings().one()
    assert row["event_id"] == f"{session.id}:1:1"
    assert (row["direction"], row["vehicle_class"], row["track_id"]) == ("forward", "bus", 41)
    assert (row["crossed_at"], row["position_ms"]) == (START, 0)
    assert row["version"] == "yolo26n-v8.4.0"


def test_repeating_a_save_adds_nothing(store):
    session = new_session()
    play(session, 0, 90, crossings=12)
    batch = saved(store, session)
    before = [count(store, table) for table in sorted(TABLES)]
    assert store.save(batch) is False  # the same save again
    assert store.save(renumbered(batch, save_number=2)) is True  # the same records in a new one
    assert [count(store, table) for table in sorted(TABLES)] == before
    assert one(store, "SELECT sum(crossings) FROM traffic_aggregates") == 12


def test_an_old_save_arriving_late_changes_nothing(store):
    session = new_session()
    play(session, 0, 10, crossings=1)
    old = session.journal.take(session)
    play(session, 10, 20, crossings=1)
    session.journal.restore(session, old)
    session.end()
    saved(store, session)
    assert store.save(old) is False
    assert one(store, "SELECT status FROM monitoring_sessions") == "completed"
    assert one(store, "SELECT sum(crossings) FROM traffic_aggregates") == 2
    assert one(store, "SELECT count(track_id) FROM crossing_events") == 0


def test_the_database_itself_refuses_a_second_copy_of_an_event(store):
    session = new_session()
    play(session, 0, 2, crossings=1)
    saved(store, session)
    copy = """INSERT INTO crossing_events SELECT 'other', session_id, revision, number,
        model_version_id, line, direction, vehicle_class, class_share, position_ms, crossed_at,
        track_id FROM crossing_events"""
    with pytest.raises(IntegrityError, match="uq_crossing_events"), store.engine.begin() as c:
        c.execute(text(copy))


def test_the_same_save_from_many_threads_is_stored_once(store):
    session = new_session()
    play(session, 0, 60, crossings=30)
    batch = session.journal.take(session)
    barrier = threading.Barrier(8)

    def save(_):
        barrier.wait()
        return store.save(batch)

    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(save, range(8)))
    assert results.count(True) == 1
    assert count(store, "crossing_events") == 30
    assert one(store, "SELECT sum(crossings) FROM traffic_aggregates") == 30


def test_many_sessions_save_at_once(store):
    """New visitors and a new model version, all in the same moment."""
    sessions = [new_session(token_hash=bytes([n]) * 32) for n in range(8)]
    for session in sessions:
        play(session, 0, 30, crossings=20)
    batches = [s.journal.take(s) for s in sessions]
    barrier = threading.Barrier(8)

    def save(batch):
        barrier.wait()
        return store.save(batch)

    with ThreadPoolExecutor(8) as pool:
        assert all(pool.map(save, batches))
    assert count(store, "crossing_events") == 160
    assert (count(store, "workspaces"), count(store, "model_versions")) == (8, 1)


def test_newer_and_older_saves_in_any_order_end_the_same(store):
    session = new_session()
    batches = []
    for second in range(0, 40, 5):
        play(session, second, second + 5, crossings=1)
        batch = session.journal.take(session)
        session.journal.restore(session, batch)  # so that each batch holds everything so far
        batches.append(batch)
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(store.save, reversed(batches)))
    assert count(store, "crossing_events") == 8
    assert one(store, "SELECT sum(crossings) FROM traffic_aggregates") == 8
    assert one(store, "SELECT save_number FROM monitoring_sessions") == 8


# Transactions


def test_a_save_that_fails_half_way_leaves_nothing(store):
    session = new_session()
    play(session, 0, 5, crossings=2)
    batch = session.journal.take(session)
    broken = renumbered(batch.events[1], event_id=batch.events[0].event_id + "x")
    broken = renumbered(broken, crossing=renumbered(broken.crossing, class_share=7.0))
    with pytest.raises(IntegrityError, match="class_share"):
        store.save(renumbered(batch, events=[batch.events[0], broken]))
    assert [count(store, table) for table in sorted(TABLES)] == [0] * len(TABLES)
    assert store.save(batch)  # and the good one can still be saved
    assert count(store, "crossing_events") == 2


def test_a_failed_later_save_keeps_the_earlier_one_whole(store):
    session = new_session()
    play(session, 0, 5, crossings=1)
    saved(store, session)
    play(session, 5, 10, crossings=1)
    session.end()
    batch = session.journal.take(session)
    (event,) = batch.events
    bad = renumbered(event, crossing=renumbered(event.crossing, class_share=7.0))
    with pytest.raises(IntegrityError):
        store.save(renumbered(batch, events=[bad]))
    assert one(store, "SELECT status FROM monitoring_sessions") == "running"
    assert one(store, "SELECT sum(crossings) FROM traffic_aggregates") == 1
    assert one(store, "SELECT count(track_id) FROM crossing_events") == 1


def test_an_outage_is_told_apart_from_bad_data():
    store = HistoryStore("postgresql://nobody@127.0.0.1:1/none")
    with pytest.raises(OperationalError) as caught:
        store.prepare()
    assert is_outage(caught.value)
    assert not is_outage(IntegrityError("", {}, Exception()))
    store.close()


# The end of a session


def test_ending_a_session_erases_its_temporary_ids(store):
    session = new_session()
    play(session, 0, 5, crossings=2)
    saved(store, session)
    assert one(store, "SELECT count(track_id) FROM crossing_events") == 2
    play(session, 5, 10, crossings=1)
    session.end()
    saved(store, session)
    assert count(store, "crossing_events") == 3
    assert one(store, "SELECT count(track_id) FROM crossing_events") == 0
    assert one(store, "SELECT ended_at IS NOT NULL FROM monitoring_sessions")


def test_after_a_crash_the_session_is_ended_and_its_ids_erased(store):
    session = new_session()
    play(session, 0, 5, crossings=2)
    saved(store, session)
    assert store.prepare()
    assert one(store, "SELECT status FROM monitoring_sessions") == "interrupted"
    assert one(store, "SELECT ended_at = saved_at FROM monitoring_sessions")
    assert one(store, "SELECT count(track_id) FROM crossing_events") == 0
    assert count(store, "crossing_events") == 2


def test_setup_and_calibration_are_kept_for_each_period(store, read):
    second = renumbered(LINE, name="Second")
    session = new_session(lines=(LINE, second), calibration=Calibration(0, 1, 12.5))
    play(session, 0, 5)
    session.start_counting(((LINE,), ()), None)
    play(session, 5, 10)
    saved(store, session)
    (first, speed), (later, none) = read.periods(find(read, session))
    assert (first.line_count, speed.distance_m, first.started_ms) == (2, 12.5, 0)
    assert (later.line_count, none, later.started_ms) == (1, None, 5000)
    assert later.lines[0]["forward_name"] == "Toward town"


def test_deleting_removes_every_trace(store):
    session = new_session()
    play(session, 0, 5, crossings=2)
    saved(store, session)
    other = new_session(token_hash=b"o" * 32)
    play(other, 0, 5, crossings=1)
    saved(store, other)
    assert store.delete_session(other.workspace_id, session.id) is False
    assert store.delete_session(session.workspace_id, session.id) is True
    assert count(store, "crossing_events") == 1
    store.delete_workspace(other.workspace_id)
    assert count(store, "monitoring_sessions") == count(store, "traffic_aggregates") == 0
    assert count(store, "crossing_events") == 0


def test_only_old_sessions_expire(store):
    now = datetime.now(UTC)
    for days in (40, 10):
        session = new_session(token_hash=bytes([days]) * 32, start=now - timedelta(days=days))
        play(session, 0, 5, crossings=1)
        session.end()
        session.ended_at = now - timedelta(days=days)
        saved(store, session)
    with store.engine.begin() as connection:
        connection.execute(text("UPDATE workspaces SET created_at = now() - interval '50 days'"))
    assert store.expire(30) == 1
    assert count(store, "monitoring_sessions") == count(store, "crossing_events") == 1
    assert count(store, "workspaces") == 1  # the one that still has a session


def deleted_ids(store):
    with store.engine.connect() as connection:
        return set(connection.execute(text("SELECT id::text FROM deletions")).scalars())


def test_a_deletion_is_remembered_by_its_random_id_only(store):
    """A restored backup would otherwise bring it back. See infrastructure/postgres/restore.sh."""
    session, other = new_session(), new_session(token_hash=b"o" * 32)
    for each in (session, other):
        play(each, 0, 5, crossings=1)
        saved(store, each)
    assert store.delete_session(other.workspace_id, session.id) is False  # not theirs
    assert deleted_ids(store) == set()
    assert store.delete_session(session.workspace_id, session.id) is True
    store.delete_workspace(other.workspace_id)
    store.delete_workspace(other.workspace_id)  # asking again is harmless
    assert deleted_ids(store) == {session.id, other.workspace_id}
    with store.engine.connect() as connection:
        names = {c["name"] for c in inspect(connection).get_columns("deletions")}
    assert names == {"id", "deleted_at"}


def test_a_deletion_is_forgotten_when_no_backup_can_need_it(store):
    """After the retention time, the restored session would be too old to keep anyway."""
    for days, name in ((31, "a"), (29, "b")):
        with store.engine.begin() as connection:
            connection.execute(
                text("INSERT INTO deletions VALUES (:id, now() - make_interval(days => :days))"),
                {"id": uuid.UUID(name * 32), "days": days},
            )
    store.expire(30)
    assert deleted_ids(store) == {str(uuid.UUID("b" * 32))}


# Time


def test_intervals_add_up_and_show_gaps_as_missing(store, read):
    session = new_session()
    play(session, 0, 120, crossings=6)  # 10:00 and 10:01
    play(session, 120, 180)  # 10:02: observed, and nothing crossed
    play(session, 420, 450, crossings=3)  # 10:07, half of it
    saved(store, session)
    stored = find(read, session)
    minutes = read.series(stored, Interval.MINUTE, UTC_ZONE, DateRange())
    assert [m.coverage for m in minutes] == ["complete"] * 3 + ["missing"] * 4 + ["partial"]
    assert [m.crossings for m in minutes] == [3, 3, 0, 0, 0, 0, 0, 3]
    assert [m.counted for m in minutes] == [True] * 3 + [False] * 4 + [True]
    five = read.series(stored, Interval.FIVE_MINUTES, UTC_ZONE, DateRange())
    assert [(b.crossings, b.coverage) for b in five] == [(6, "partial"), (3, "partial")]
    (hour,) = read.series(stored, Interval.HOUR, UTC_ZONE, DateRange())
    assert hour.crossings == 9 == read.total(stored, DateRange()).crossings
    assert hour.classes[VehicleClass.CAR] == 9


def test_events_and_minutes_always_agree(store):
    session = new_session()
    for part in range(6):
        play(session, part * 47, part * 47 + 47, crossings=13)
        saved(store, session)
    sql = """SELECT count(*) FROM traffic_aggregates a LEFT JOIN (
        SELECT date_trunc('minute', crossed_at) AS at, count(*) AS n FROM crossing_events GROUP BY 1
    ) e ON e.at = a.bucket_start WHERE a.crossings <> coalesce(e.n, 0)"""
    assert one(store, sql) == 0
    assert count(store, "crossing_events") == 78


def test_without_a_line_there_is_no_count_rather_than_zero(store, read):
    session = new_session(lines=())
    play(session, 0, 60)
    saved(store, session)
    stored = find(read, session)
    (minute,) = read.series(stored, Interval.MINUTE, UTC_ZONE, DateRange())
    assert (minute.observed_ms, minute.counted_ms, minute.coverage) == (59_900, 0, "missing")


def test_hours_start_where_the_chosen_zone_starts_them(store, read):
    session = new_session()
    play(session, 0, 3600, crossings=60)  # 10:00 to 11:00 UTC, which is 15:30 to 16:30 in Colombo
    saved(store, session)
    stored = find(read, session)
    assert [b.crossings for b in read.series(stored, Interval.HOUR, UTC_ZONE, DateRange())] == [60]
    colombo = read.series(stored, Interval.HOUR, ZoneInfo("Asia/Colombo"), DateRange())
    assert [b.crossings for b in colombo] == [30, 30]
    assert colombo[0].minute % 60 == 30  # 15:00 there is 09:30 UTC


@pytest.mark.parametrize(
    "start, hours",
    [
        (datetime(2026, 3, 29, 0, 0, tzinfo=UTC), ["01:00", "03:00", "04:00"]),  # one is skipped
        (datetime(2026, 10, 25, 0, 0, tzinfo=UTC), ["02:00", "02:00", "03:00"]),  # one repeats
    ],
)
def test_a_change_to_or_from_summer_time_loses_nothing(store, read, start, hours):
    session = new_session(start=start)
    for hour in range(3):
        play(session, hour * 3600, hour * 3600 + 60, crossings=5)
    saved(store, session)
    berlin = ZoneInfo("Europe/Berlin")
    found = read.series(find(read, session), Interval.HOUR, berlin, DateRange())
    assert [b.crossings for b in found] == [5, 5, 5]
    epoch = datetime(1970, 1, 1, tzinfo=UTC)
    local = [(epoch + timedelta(minutes=b.minute)).astimezone(berlin) for b in found]
    assert [f"{at:%H:%M}" for at in local] == hours


def test_a_date_range_is_the_same_for_every_figure(store, read):
    session = new_session()
    play(session, 0, 600, crossings=100)
    saved(store, session)
    stored = find(read, session)
    # The odd seconds are rounded down to whole minutes, for events and totals alike.
    chosen = DateRange(START + timedelta(minutes=2, seconds=20), START + timedelta(minutes=5))
    assert read.total(stored, chosen).crossings == 30
    assert sum(c.count for c in read.line_counts(stored, chosen)) == 30
    found = read.series(stored, Interval.MINUTE, UTC_ZONE, chosen)
    assert [b.crossings for b in found] == [10, 10, 10]
    later = DateRange(START + timedelta(days=1), None)
    assert read.series(stored, Interval.MINUTE, UTC_ZONE, later) == []
    assert not read.total(stored, later).counted


def test_a_range_beginning_in_a_gap_shows_the_gap(store, read):
    session = new_session()
    play(session, 0, 60, crossings=1)
    play(session, 300, 360, crossings=1)
    saved(store, session)
    chosen = DateRange(START + timedelta(minutes=2), None)
    found = read.series(find(read, session), Interval.MINUTE, UTC_ZONE, chosen)
    assert [b.coverage for b in found] == ["missing"] * 3 + ["complete"]


def test_a_video_has_positions_and_no_dates(store, read):
    session = new_session(uses_clock=False)
    play(session, 0, 90, crossings=9)
    saved(store, session)
    assert one(store, "SELECT count(crossed_at) FROM crossing_events") == 0
    assert one(store, "SELECT count(bucket_start) FROM traffic_aggregates") == 0
    stored = find(read, session)
    found = read.series(stored, Interval.MINUTE, ZoneInfo("Asia/Colombo"), DateRange())
    assert [(b.minute, b.crossings) for b in found] == [(0, 6), (1, 3)]
    for ask in (read.total, read.line_counts):
        with pytest.raises(NoClockError):
            ask(stored, DateRange(START, None))


def test_an_answer_cannot_grow_without_limit(store, read):
    session = new_session()
    play(session, 0, 1)
    play(session, 1501 * 60, 1501 * 60 + 1)
    saved(store, session)
    with pytest.raises(TooManyBucketsError):
        read.series(find(read, session), Interval.MINUTE, UTC_ZONE, DateRange())


def test_the_unfinished_status_and_end_time_must_agree(store):
    session = new_session()
    play(session, 0, 1)
    session.status = SessionStatus.COMPLETED  # without an end time
    with pytest.raises(IntegrityError, match="ck_monitoring_sessions_ended"):
        store.save(session.journal.take(session))


def test_a_session_cannot_move_to_another_workspace(store):
    session = new_session()
    play(session, 0, 5, crossings=1)
    batch = saved(store, session)
    thief = renumbered(
        batch, workspace_id=str(uuid.uuid4()), token_hash=b"x" * 32, save_number=9, events=[]
    )
    assert store.save(thief) is False
    assert str(one(store, "SELECT workspace_id FROM monitoring_sessions")) == session.workspace_id
