from app.tracking.tracker import SessionTracker
from app.vision.types import Detection, VehicleClass

SIZE = (720, 1280)


def car(x: float, confidence: float = 0.9) -> Detection:
    return Detection((x, 100, x + 120, 180), confidence, VehicleClass.CAR)


def test_id_is_stable_while_vehicle_moves():
    tracker = SessionTracker()
    ids = {v.track_id for i in range(20) for v in tracker.update([car(100 + 8 * i)], SIZE)}
    assert len(ids) == 1


def test_id_survives_short_occlusion():
    tracker = SessionTracker()
    before = tracker.update([car(100)], SIZE)
    for _ in range(5):
        assert tracker.update([], SIZE) == []
    after = tracker.update([car(104)], SIZE)
    assert after[0].track_id == before[0].track_id


def test_low_confidence_box_continues_existing_track():
    tracker = SessionTracker()
    first = tracker.update([car(100)], SIZE)
    second = tracker.update([car(104, confidence=0.15)], SIZE)
    assert [v.track_id for v in second] == [first[0].track_id]


def test_interleaved_sessions_do_not_share_state():
    a, b = SessionTracker(), SessionTracker()
    a.update([car(100), car(600)], SIZE)
    first_b = b.update([car(300)], SIZE)
    second_a = a.update([car(104), car(604)], SIZE)
    assert [v.track_id for v in first_b] == [1]
    assert sorted(v.track_id for v in second_a) == [1, 2]


def test_class_and_box_survive_round_trip():
    truck = Detection((10, 20, 110, 220), 0.8, VehicleClass.TRUCK)
    [vehicle] = SessionTracker().update([truck], SIZE)
    assert vehicle.detection.vehicle_class is VehicleClass.TRUCK
    assert all(abs(x - y) < 0.01 for x, y in zip(vehicle.detection.box, truck.box, strict=True))


def ids(vehicles):
    return [v.track_id for v in vehicles]


def test_new_tracker_starts_again_at_one():
    for _ in range(2):
        assert ids(SessionTracker().update([car(100)], SIZE, 0)) == [1]


def test_lost_vehicle_is_remembered_by_time_not_frames():
    """At 5 FPS a 0.6 s gap keeps the ID and a 1.6 s gap does not."""
    for missed, kept in ((2, True), (7, False)):
        tracker, now = SessionTracker(), 0.0
        for _ in range(20):
            now += 200
            before = ids(tracker.update([car(100)], SIZE, now))
        for _ in range(missed):
            now += 200
            tracker.update([], SIZE, now)
        after = []
        for _ in range(2):  # a new vehicle is confirmed on its second frame
            now += 200
            after = ids(tracker.update([car(100)], SIZE, now))
        assert (after == before) is kept, f"missed {missed} frames"


def test_long_gap_drops_tracks_without_reusing_ids():
    tracker = SessionTracker()
    tracker.update([car(100)], SIZE, 0)
    tracker.update([car(100)], SIZE, 5000)
    assert ids(tracker.update([car(100)], SIZE, 5100)) == [2]


def test_memory_is_bounded_over_many_vehicles():
    tracker = SessionTracker()
    for i in range(3000):
        # Two frames per vehicle at far-apart places: every vehicle becomes a new track.
        tracker.update([car(float((i // 2) % 5 * 250))], SIZE, i * 100.0)
    inner = tracker._tracker
    assert len(inner.tracked_stracks) + len(inner.lost_stracks) <= 60
    assert len(inner.removed_stracks) <= 1000


def test_a_new_picture_size_drops_tracks_without_reusing_ids():
    """A turned phone or another resolution moves everything, so old positions cannot match."""
    tracker = SessionTracker()
    assert ids(tracker.update([car(100)], SIZE, 0)) == [1]
    tracker.update([car(100)], (1280, 720), 66)
    assert ids(tracker.update([car(100)], (1280, 720), 133)) == [2]


def test_a_single_flicker_is_never_confirmed():
    """After the first frame, a vehicle needs two sightings before it gets an ID."""
    tracker = SessionTracker()
    tracker.update([car(100)], SIZE, 0)
    assert ids(tracker.update([car(100), car(900)], SIZE, 66)) == [1]
    assert ids(tracker.update([car(100)], SIZE, 133)) == [1]


def test_vehicles_that_pass_each_other_apart_keep_their_ids():
    tracker = SessionTracker()
    paths: dict[int, set[int]] = {}
    for i in range(60):
        rows = [
            Detection((20.0 * i, 100, 20.0 * i + 120, 180), 0.9, VehicleClass.CAR),
            Detection((1100 - 20.0 * i, 400, 1220 - 20.0 * i, 480), 0.9, VehicleClass.CAR),
        ]
        for vehicle in tracker.update(rows, SIZE, i * 66.0):
            paths.setdefault(vehicle.track_id, set()).add(int(vehicle.detection.box[1] > 250))
    assert sorted(paths) == [1, 2] and all(len(lanes) == 1 for lanes in paths.values())


def test_boxes_are_the_model_s_own_while_a_vehicle_comes_into_view():
    """The tracker's estimate of the shape lags, so a bus entering the picture looked too narrow."""
    tracker = SessionTracker()
    lag = 0.0
    for i in range(1, 40):
        bus = Detection((0, 200, min(12 * i, 400), 500), 0.9, VehicleClass.BUS)
        others = [car(700), car(900, confidence=0.15)]  # the last starts no track of its own
        found = {v.detection.vehicle_class: v for v in tracker.update([*others, bus], SIZE)}
        vehicle = found[VehicleClass.BUS]
        assert vehicle.detection.box == bus.box
        lag = max(lag, abs(vehicle.path_box[2] - bus.box[2]))
    assert lag > 20  # what used to be drawn
