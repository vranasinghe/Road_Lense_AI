"""Detection scores against small examples worked out by hand, and against Ultralytics' own."""

import json

import numpy as np
import pytest

from ml.datasets.records import Box
from ml.datasets.taxonomy import CLASSES, IGNORE, SHARED
from ml.evaluation import detection_metrics as m
from ml.evaluation import promote
from ml.evaluation.detection_metrics import Found, Scene


def box(label, x, width=0.1):
    return Box(label, x, 0.2, x + width, 0.4)


def scene(truth=(), found=(), place="p", name="n"):
    return Scene(name, place, tuple(truth), tuple(Found(b, c) for b, c in found))


def test_average_precision_worked_out_by_hand():
    """Right, wrong, right, with two labelled: precision 1 up to recall 0.5, then 2/3."""
    found = [(box("car", 0.1), 0.9), (box("car", 0.7), 0.8), (box("car", 0.4), 0.7)]
    result = m.evaluate([scene([box("car", 0.1), box("car", 0.4)], found)], ["car"], 0.75, 0)
    assert result["map50"] == pytest.approx((51 * 1 + 50 * 2 / 3) / 101)
    assert result["map50"] == result["map50_95"]  # the boxes fit exactly
    assert (result["precision"], result["recall"]) == (0.5, 0.5)  # at 0.75, two are left


def test_a_loose_box_counts_only_at_low_thresholds():
    # Shifted by a quarter of its width: overlap 0.75 / 1.25 = 0.6, so 0.50, 0.55 and 0.60 pass.
    loose = m.evaluate([scene([box("car", 0.1)], [(box("car", 0.1249), 0.9)])], ["car"], 0.25, 0)
    assert (loose["map50"], loose["map50_95"]) == (pytest.approx(1), pytest.approx(0.3))


def test_a_vehicle_found_twice_is_right_once():
    twice = [(box("car", 0.1), 0.9), (box("car", 0.101), 0.8)]
    result = m.evaluate([scene([box("car", 0.1)], twice)], ["car"], 0.25, 0)
    assert (result["precision"], result["recall"]) == (0.5, 1)


def test_detections_on_ignored_vehicles_are_neither_right_nor_wrong():
    truth = [box("car", 0.1), box(IGNORE, 0.5, 0.3)]
    found = [(box("car", 0.1), 0.9), (box("car", 0.6), 0.95), (box("car", 0.9), 0.8)]
    result = m.evaluate([scene(truth, found)], ["car"], 0.25, 0)["per_class"]["car"]
    assert (result["detections"], result["precision"], result["vehicles"]) == (2, 0.5, 1)


def test_classes_without_examples_do_not_lower_the_mean():
    result = m.evaluate(
        [scene([box("car", 0.1)], [(box("car", 0.1), 0.9)])], ["car", "van"], 0.25, 0
    )
    assert result["map50"] == pytest.approx(1)
    assert result["per_class"]["van"]["ap50"] is None


def test_nothing_found_and_nothing_there():
    assert m.evaluate([scene([box("car", 0.1)])], ["car"], 0.25, 5)["map50"] == 0
    empty = m.evaluate([scene()], ["car"], 0.25, 5)
    assert (empty["map50"], empty["precision"]) == (None, None)


def test_confusion_matches_by_position_and_adds_up():
    truth = [box("van", 0.1), box("car", 0.4), box("bus", 0.7), box(IGNORE, 0.85)]
    found = [
        (box("car", 0.1), 0.9),
        (box("car", 0.4), 0.9),
        (box("truck", 0.25), 0.9),
        (box("car", 0.7), 0.1),
        (box("truck", 0.85), 0.9),
    ]
    table = m.confusion([scene(truth, found)], CLASSES, 0.25)
    assert table["van"]["car"] == table["car"]["car"] == 1
    assert table["bus"][m.BACKGROUND] == table[m.BACKGROUND]["truck"] == 1
    assert sum(sum(row.values()) for row in table.values()) == 4


def test_the_hidden_share_needs_a_nearer_vehicle():
    far, near = Box("car", 0.1, 0.1, 0.3, 0.3), Box("bus", 0.2, 0.1, 0.5, 0.6)
    assert m.hidden_share(far, [far, near]) == pytest.approx(0.5)
    assert m.hidden_share(near, [far, near]) == 0


def test_recall_of_chosen_vehicles():
    truth = [box("car", 0.1), box("car", 0.4), box("van", 0.7)]
    found = [(box("car", 0.1), 0.9), (box("car", 0.7), 0.9)]
    result = m.recall_of([scene(truth, found)], CLASSES, 0.25, lambda b, _: b.left > 0.3)
    assert result == {"recall": 0, "vehicles": 2}


def many(seed, skill):
    dice = np.random.default_rng(seed)
    scenes = []
    for n in range(60):
        truth = [
            Box(str(dice.choice(["car", "bus"])), x, y, x + 0.12, y + 0.15)
            for x, y in dice.uniform(0, 0.85, (6, 2))
        ]
        found = []
        for b in truth:
            if dice.random() < skill:
                dx, dy = dice.normal(0, 0.012, 2)
                moved = Box(b.label, b.left + dx, b.top + dy, b.right + dx, b.bottom + dy)
                found.append((moved, float(dice.uniform(0.3, 1))))
        for x, y in dice.uniform(0, 0.85, (3, 2)):
            found.append((Box("car", x, y, x + 0.1, y + 0.1), float(dice.uniform(0, 0.8))))
        scenes.append(scene(truth, found, place=str(n // 3), name=str(n)))
    return scenes


def test_agrees_with_the_scores_that_ultralytics_computes():
    from ultralytics.utils.metrics import ap_per_class

    scenes, names = many(1, 0.8), ["car", "bus"]
    right, confidence, kinds, labels = [], [], [], []
    for s in scenes:
        for number, name in enumerate(names):
            found = sorted((f for f in s.found if f.box.label == name), key=lambda f: -f.confidence)
            truth = [b for b in s.truth if b.label == name]
            array = [m._array([f.box for f in found]), m._array(truth), m._array([])]
            right.append((m.match(*array, m.THRESHOLDS)[0] >= 0).T)
            confidence += [f.confidence for f in found]
            kinds += [number] * len(found)
            labels += [number] * len(truth)
    ap = ap_per_class(np.vstack(right), np.array(confidence), np.array(kinds), np.array(labels))[5]
    ours = m.evaluate(scenes, names, 0.25, 0)
    # Ultralytics interpolates between recall points, so the last digits differ.
    assert ours["map50"] == pytest.approx(ap[:, 0].mean(), abs=0.01)
    assert ours["map50_95"] == pytest.approx(ap.mean(), abs=0.01)


def test_intervals_contain_the_score_and_a_real_gain_is_told_from_none():
    weak, strong = many(1, 0.5), many(1, 0.95)
    names, places = ["car", "bus"], [s.place for s in weak]
    result = m.evaluate(weak, names, 0.25, 100)
    low, high = result["intervals_95"]["map50"]
    assert low < result["map50"] < high
    before, after = ({c: m.collect(s, c) for c in names} for s in (weak, strong))
    assert m.gain(before, after, places, 100)["interval_95"][0] > 0
    assert m.gain(before, before, places, 100)["interval_95"] == [0, 0]


RULES = json.loads(promote.RULES.read_text(encoding="utf-8"))["rules"]


def report(**changes):
    """INVENTED numbers, for testing the decision only."""

    def model(ap, classes):
        per_class = {c: {"ap50": ap, "vehicles": 500} for c in classes}
        return {"per_class": per_class}

    result = {
        "models": {
            "old": {"shared_classes": model(0.5, SHARED)},
            "new": {
                "shared_classes": model(0.7, SHARED),
                "all_seven_classes": model(0.7, CLASSES),
                "speed": {"cpu": {"p95_ms": 50}},
            },
        },
        "gain_over_old": {"new": {"map50_gain": 0.2, "interval_95": [0.1, 0.3]}},
        "sri_lanka": {
            "new": {"vehicles": 3500, "places": 4, "map50": 0.6, **model(0.6, CLASSES)},
        },
    }
    new = result["models"]["new"]
    if "interval" in changes:
        result["gain_over_old"]["new"]["interval_95"] = changes["interval"]
    if "bus" in changes:
        new["shared_classes"]["per_class"]["bus"]["ap50"] = changes["bus"]
    if "vans" in changes:
        result["sri_lanka"]["new"]["per_class"]["van"]["vehicles"] = changes["vans"]
    if "low_van" in changes:
        result["sri_lanka"]["new"]["per_class"]["van"]["ap50"] = changes["low_van"]
    if "places" in changes:
        result["sri_lanka"]["new"]["places"] = changes["places"]
    if "cpu" in changes:
        new["speed"]["cpu"]["p95_ms"] = changes["cpu"]
    if "sri_lanka" in changes:
        result["sri_lanka"] = changes["sri_lanka"]
    return result


@pytest.mark.parametrize(
    ("changes", "failed"),
    [
        ({}, set()),
        ({"interval": [-0.01, 0.3]}, {"better_on_shared_classes"}),
        ({"bus": 0.4}, {"no_shared_class_much_worse"}),
        ({"vans": 99}, {"every_class_usable"}),
        ({"cpu": 91}, {"fast_enough"}),
        ({"low_van": 0.49}, {"every_class_usable"}),
        ({"low_van": None}, {"every_class_usable"}),
        ({"places": 2}, {"shown_in_sri_lanka"}),
        ({"sri_lanka": {}}, {"every_class_usable", "shown_in_sri_lanka"}),
        (
            {"sri_lanka": {"new": {"vehicles": 400, "places": 4, "map50": 0.9, "per_class": None}}},
            {"every_class_usable"},
        ),
    ],
)
def test_every_promotion_rule_can_stop_a_model(changes, failed):
    decision = promote.decide("new", "old", report(**changes), RULES)
    assert {rule for rule, d in decision.items() if not d["passed"]} == failed


def test_scores_from_india_do_not_decide_whether_every_class_is_usable():
    indian = report()
    for result in indian["models"]["new"]["all_seven_classes"]["per_class"].values():
        result.update(ap50=0.1, vehicles=1)
    assert promote.decide("new", "old", indian, RULES)["every_class_usable"]["passed"]


def test_a_record_needs_the_tested_checkpoint_and_the_test_set():
    experiment = {
        "checkpoint": {"sha256": "a", "file": "x.pt"},
        "dataset": {"digest": "d", "version": "v"},
    }
    tested = {"models": {"x": {"sha256": "b"}}, "split": "test", "dataset_digest": "d"}
    with pytest.raises(SystemExit, match="another checkpoint"):
        promote.record_of("x", experiment, tested, "r", True)
    tested["models"]["x"]["sha256"] = "a"
    for wrong in ({"split": "val"}, {"dataset_digest": "e"}):
        with pytest.raises(SystemExit, match="needs the test set"):
            promote.record_of("x", experiment, tested | wrong, "r", True)
