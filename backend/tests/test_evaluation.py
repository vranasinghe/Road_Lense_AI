"""Scoring rules, on small examples worked out by hand."""

import pytest

from roadlens.counting.counter import Direction
from roadlens.evaluation.matching import Event, score
from roadlens.vision.types import VehicleClass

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
