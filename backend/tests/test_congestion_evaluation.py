"""The congestion evaluation itself: scores, and when supervised models may be compared."""

import json

import pytest
from evaluate_congestion import LABELS, readiness, score

from app.analytics.congestion import LEVELS, Level
from app.analytics.counting.geometry import Point, Region

FREE, LIGHT, MODERATE, HEAVY, SEVERE = LEVELS


def test_scores_against_a_worked_example():
    found = score([(FREE, FREE), (FREE, LIGHT), (LIGHT, LIGHT), (HEAVY, FREE)])
    assert (found["same_level"], found["within_one_level"]) == (2, 3)
    # free 2*1/(2+1+1) = 0.5; light 2*1/(2+1) = 0.667; heavy 0
    assert found["macro_f1"] == pytest.approx((0.5 + 2 / 3 + 0) / 3, abs=0.001)
    assert sum(row["windows"] for row in found["confusion"]) == 4


def test_a_missing_estimate_is_counted_as_wrong():
    found = score([(FREE, FREE), (HEAVY, Level.INSUFFICIENT_DATA)])
    assert found["without_estimate"] == 1
    assert found["same_level"] == 1
    assert found["macro_f1"] == 0.5


def test_perfect_and_empty():
    assert score([(level, level) for level in LEVELS])["macro_f1"] == 1
    assert score([])["macro_f1"] is None


def enough():
    return [(f"site {i % 5}", level) for level in LEVELS for i in range(20)]


def test_enough_labels_are_accepted():
    assert readiness(enough(), 2) == []


@pytest.mark.parametrize(
    ("labels", "labellers", "missing"),
    [
        (enough()[:99], 2, "99 of 100"),
        ([("one place", level) for _, level in enough()], 2, "1 of 5 sites"),
        (enough(), 1, "1 of 2 independent labellers"),
        ([(site, FREE) for site, _ in enough()], 2, "0 of 15 windows of severe"),
        (
            [("site 0" if level is SEVERE else site, level) for site, level in enough()],
            2,
            "severe at more than one site",
        ),
    ],
)
def test_too_few_labels_are_refused(labels, labellers, missing):
    assert any(missing in reason for reason in readiness(labels, labellers))


def test_the_stored_labels_are_valid_and_not_enough_for_supervised_models():
    stored = json.loads(LABELS.read_text(encoding="utf-8"))
    for window in stored["windows"]:
        Region(tuple(Point(*p) for p in window["region"]))
        assert window["level"] in stored["definitions"]
        assert 15_000 < window["to_ms"] - window["from_ms"] <= 30_000
    labels = [(w["site"], Level(w["level"])) for w in stored["windows"]]
    assert readiness(labels, 1)
