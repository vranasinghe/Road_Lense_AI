"""Scoring rules, on small examples worked out by hand."""

import json

import evaluate_clips
import pytest
from evaluate_clips import LABELS

from app.analytics.counting.counter import Direction
from app.analytics.counting.geometry import Line, Point
from app.vision.types import VehicleClass
from matching import Event, score

F, R = Direction.FORWARD, Direction.REVERSE
CAR, BUS = VehicleClass.CAR, VehicleClass.BUS


def test_scores_worked_out_by_hand():
    labelled = [Event(1000, 0, F, CAR), Event(5000, 0, F, CAR), Event(9000, 0, R, BUS)]
    counted = [
        Event(1900, 0, F, CAR),  # match
        Event(5900, 0, F, BUS),  # match, wrong type
        Event(9100, 0, F, BUS),  # wrong direction
        Event(20000, 0, F, CAR),  # false
    ]
    result = score(counted, labelled)
    assert (result.matched, result.false_positives, result.false_negatives) == (2, 2, 1)
    assert (result.precision, result.recall) == (0.5, pytest.approx(2 / 3))
    assert result.f1 == pytest.approx(4 / 7)
    assert result.count_error == pytest.approx(1 / 3)
    assert result.class_accuracy == 0.5
    assert result.direction_accuracy == pytest.approx(2 / 3)


def test_one_label_matches_one_event_only():
    result = score([Event(1000, 0, F, CAR), Event(1100, 0, F, CAR)], [Event(1050, 0, F, CAR)])
    assert (result.matched, result.false_positives) == (1, 1)


def test_pairing_gives_the_most_matches():
    """The first event must take the first label, though the second label is nearer to it."""
    counted = [Event(1000, 0, F, CAR), Event(2500, 0, F, CAR)]
    labelled = [Event(200, 0, F, CAR), Event(1550, 0, F, CAR)]
    assert score(counted, labelled).matched == 2


def test_tolerance_and_line_are_required():
    label = [Event(1000, 0, F, CAR)]
    assert score([Event(2000, 0, F, CAR)], label).matched == 1
    assert score([Event(2001, 0, F, CAR)], label).matched == 0
    assert score([Event(1000, 1, F, CAR)], label).matched == 0


def test_nothing_to_score_is_unknown_not_perfect():
    result = score([], [])
    assert (result.precision, result.recall, result.f1, result.count_error) == (None,) * 4


def test_clip_labels_are_valid():
    manifest = json.loads(LABELS.with_name("clips.json").read_text("utf-8"))
    clips = {clip["file"] for clip in manifest["samples"]}
    labels = json.loads(LABELS.read_text("utf-8"))["clips"]
    assert {label["file"] for label in labels} == clips
    for label in labels:
        Line(*(Point(*p) for p in label["line"]))
        times = [t for t, _, _ in label["crossings"]]
        assert times == sorted(times)
        assert label["from_ms"] <= times[0] and times[-1] <= label["to_ms"]
        kinds = {kind for _, _, kind in label["crossings"]}
        assert kinds <= {"van", *VehicleClass}


def test_a_lower_frame_rate_leaves_frames_out():
    frames = [evaluate_clips.SeenFrame(i * 1000 / 30, []) for i in range(300)]
    assert evaluate_clips.thin(frames, None) == frames
    for fps in (15, 10, 5):
        assert len(evaluate_clips.thin(frames, fps)) == pytest.approx(10 * fps, abs=1)
    kept = evaluate_clips.thin(frames, 12)  # does not divide 30 evenly
    assert len(kept) == pytest.approx(120, abs=2)


def test_clip_comparison_lists_every_error():
    def seen(ms, direction="forward", vehicle="car"):
        return evaluate_clips.Event(ms, 0, Direction(direction), VehicleClass(vehicle))

    label = {
        "from_ms": 1000,
        "to_ms": 9000,
        "crossings": [[2000, "forward", "car"], [4000, "reverse", "van"], [6000, "forward", "bus"]],
    }
    events = [seen(500), seen(2300, vehicle="truck"), seen(4100, "reverse"), seen(8000), seen(9500)]
    result = evaluate_clips.compare(events, label)
    assert result["missed"] == [[6000, "forward", "bus"]]
    assert result["false"] == [[8000, "forward", "car"]]
    total = evaluate_clips.summary([result, result])
    assert (total["labelled"], total["counted"], total["matched"]) == (6, 6, 4)
    assert (total["precision"], total["recall"]) == (0.667, 0.667)
    assert (total["same_type"], total["typed"]) == (0, 2)  # vans are left out of type accuracy
