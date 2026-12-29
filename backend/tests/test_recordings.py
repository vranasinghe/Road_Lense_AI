"""The register, labels, agreement and evaluation of our own recordings. All input is SYNTHETIC."""

import json
from datetime import UTC, datetime

import cv2
import numpy as np
import pytest

from app.vision.types import Detection, VehicleClass
from ml.datasets import annotations as notes
from ml.datasets import frames, recordings
from ml.datasets.annotations import Crossing, Labelled, Sheet
from ml.datasets.records import Box
from ml.datasets.taxonomy import CLASSES, IGNORE, SHARED
from ml.evaluation import agreement, promote, tracking_metrics
from ml.evaluation import evaluate_recordings as evaluation
from ml.evaluation.detection_metrics import Found, Scene
from ml.evaluation.evaluate_clips import SeenFrame
from ml.evaluation.matching import Event

NOW = datetime(2027, 1, 5, tzinfo=UTC)


def recording(name="lk-p01-a", place="lk-p01", **changes):
    facts = {
        "id": name,
        "file": f"{name}.mp4",
        "place": place,
        "place_type": "junction",
        "source": "filmed for RoadLens",
        "licence": "not published",
        "permission": "written",
        "permission_code": "PERMIT-01",
        "recorded_on": "2027-01-04",
        "light": "day",
        "weather": "dry",
        "camera": "phone on a tripod",
        "delete_raw_by": "2027-07-01",
        "lines": [[[0, 0.5], [1, 0.5]]],
        "width": 1280,
        "height": 720,
        "fps": 25.0,
        "seconds": 60.0,
        "frames": 1500,
        "sha256": recordings.hashlib.sha256(name.encode()).hexdigest(),
    }
    return recordings.Recording.model_validate(facts | changes)


def film(path, count=60, size=(1280, 720), shift=0, still=False):
    """A noisy street with one bright block driving through it."""
    ground = np.random.default_rng(3).integers(60, 160, (size[1] // 8, size[0] // 8, 3), np.uint8)
    ground = cv2.resize(ground, size, interpolation=cv2.INTER_NEAREST)
    video = cv2.VideoWriter(str(path), cv2.VideoWriter.fourcc(*"mp4v"), 25, size)
    for n in range(count):
        picture = np.roll(ground, shift * n, axis=1).copy()
        x = 0 if still else n * 12
        picture[300:400, x : x + 200] = 250
        video.write(picture)
    video.release()


# --- Register ---


def test_the_public_register_can_be_read():
    assert isinstance(recordings.read(), list)


@pytest.mark.parametrize(
    "change",
    [
        {"source": "camera at 6.92710, 79.86120"},
        {"place_type": "shop, call +94 77 123 4567"},
        {"camera": "lent by someone@example.com"},
        {"place": "Galle Road"},
        {"permission": "none"},
        {"delete_raw_by": "2026-12-01"},
        {"lines": [[[0, 5], [1, 0.5]]]},
        {"owner": "a name"},
    ],
)
def test_private_or_senseless_details_are_refused(change):
    with pytest.raises(ValueError):
        recording(**change)


def test_a_register_with_the_same_video_twice_is_not_written(tmp_path):
    path = tmp_path / "recordings.json"
    recordings.write([recording()], path)
    twin = recording("lk-p02-a", "lk-p02", sha256=recording().sha256)
    with pytest.raises(ValueError, match="same sha256"):
        recordings.write([recording(), twin], path)
    assert [r.id for r in recordings.read(path)] == ["lk-p01-a"]


def test_a_sound_video_is_measured_and_a_short_one_is_noticed(tmp_path, monkeypatch):
    film(tmp_path / "a.mp4")
    facts, problems = recordings.probe(tmp_path / "a.mp4")
    assert (facts["width"], facts["height"], facts["frames"]) == (1280, 720, 60)
    assert facts["fps"] == pytest.approx(25, abs=0.1)
    assert problems == ["2 s is shorter than 60 s"]
    monkeypatch.setattr(recordings, "MIN_SECONDS", 1)
    assert recordings.probe(tmp_path / "a.mp4")[1] == []


def test_bad_videos_are_noticed(tmp_path, monkeypatch):
    monkeypatch.setattr(recordings, "MIN_SECONDS", 1)
    film(tmp_path / "small.mp4", size=(640, 360))
    assert any("below 1280x720" in p for p in recordings.probe(tmp_path / "small.mp4")[1])
    film(tmp_path / "moved.mp4", shift=2)
    assert "the camera seems to have moved" in recordings.probe(tmp_path / "moved.mp4")[1]
    film(tmp_path / "still.mp4", still=True)
    assert any("repeat" in p for p in recordings.probe(tmp_path / "still.mp4")[1])
    (tmp_path / "broken.mp4").write_bytes((tmp_path / "moved.mp4").read_bytes()[:2000])
    assert recordings.probe(tmp_path / "broken.mp4")[0] == {}


# --- Splits and freezing ---


def test_whole_places_are_assigned_once_and_the_test_set_comes_first():
    three = [recording(f"lk-p0{n}-{x}", f"lk-p0{n}") for n in (1, 2, 3) for x in "ab"]
    first = recordings.assign(three, NOW)
    assert {r.split for r in first} == {"test"}
    more = [recording(f"lk-p{n}-a", f"lk-p{n}") for n in range(10, 27)]
    second = recordings.assign([*first, *more], NOW)
    assert second[: len(first)] == first  # earlier decisions stay
    places = {s: {r.place for r in second if r.split == s} for s in recordings.SPLITS}
    assert {s: len(p) for s, p in places.items()} == {"train": 8, "val": 2, "test": 10}
    assert recordings.split_problems(second) == []
    again = recordings.assign([*first, *reversed(more)], NOW)
    assert {r.id: r.split for r in again} == {r.id: r.split for r in second}


def test_the_first_places_are_enough_to_compare_models():
    ten = [recording(f"lk-p{n}-a", f"lk-p{n}") for n in range(10, 20)]
    rules = json.loads(promote.RULES.read_text(encoding="utf-8"))["rules"]
    tested = sum(r.split == "test" for r in recordings.assign(ten, NOW))
    assert tested == 10 == rules["better_on_shared_classes"]["min_places"]


def test_a_place_in_two_splits_and_a_small_test_set_are_problems():
    both = [recording(split="test"), recording("lk-p01-b", split="train")]
    assert recordings.split_problems(both) == [
        "lk-p01 is in test and train",
        "the test set has 1 of 3 places",
    ]


def street(seed):
    noise = np.random.default_rng(seed).integers(0, 255, (45, 80, 3), np.uint8)
    return cv2.resize(noise, (1280, 720), interpolation=cv2.INTER_NEAREST)


def sheets_of(name, count=2, size=(1280, 720)):
    facts = f'width="{size[0]}" height="{size[1]}"'
    images = "".join(f'<image id="{k}" name="{name}_{k}.jpg" {facts}/>' for k in range(count))
    return f"<annotations><version>1.1</version>{images}</annotations>"


@pytest.fixture
def folder(tmp_path):
    """Three test places and one for training, each with a video, two pictures and labels."""
    made = []
    for n in range(1, 5):
        name = f"lk-p0{n}-a"
        for kind in ("raw", f"pictures/{name}", f"labels/{name}"):
            (tmp_path / kind).mkdir(parents=True, exist_ok=True)
        (tmp_path / "raw" / f"{name}.mp4").write_bytes(name.encode())
        for k in range(2):
            view = street(n)
            view[100 * k : 100 * k + 80, :200] = 255
            cv2.imwrite(str(tmp_path / "pictures" / name / f"{name}_{k}.jpg"), view)
        (tmp_path / "labels" / name / "boxes-final.xml").write_text(sheets_of(name))
        split = "train" if n == 4 else "test"
        facts = {"split": split, "labels": {"boxes": "final"}, "assigned_on": NOW}
        made.append(recording(name, f"lk-p0{n}", privacy="blurred", **facts))
    (tmp_path / "private").mkdir()
    (tmp_path / "private" / "PERMIT-01.pdf").write_bytes(b"SYNTHETIC")
    return tmp_path, made


def test_a_frozen_version_notices_every_change(folder):
    data, made = folder
    manifest = recordings.freeze("v1", made, data, data / "manifests")
    assert manifest["places"]["test"] == ["lk-p01", "lk-p02", "lk-p03"]
    recordings.verify("v1", made, data, data / "manifests")
    with pytest.raises(SystemExit, match="never changed"):
        recordings.freeze("v1", made, data, data / "manifests")
    label = data / "labels" / "lk-p02-a" / "boxes-final.xml"
    label.write_text(sheets_of("lk-p02-a") + " ")
    with pytest.raises(SystemExit, match="lk-p02-a"):
        recordings.verify("v1", made, data, data / "manifests")
    label.write_text(sheets_of("lk-p02-a"))
    moved = [made[0].model_copy(update={"split": "train"}), *made[1:]]
    with pytest.raises(SystemExit, match="lk-p01-a"):
        recordings.verify("v1", moved, data, data / "manifests")


def test_the_same_view_in_two_splits_stops_the_freezing(folder):
    data, made = folder
    for k in range(2):
        view = np.roll(street(1), 6, axis=1)
        view[300:380, 300 * k : 300 * k + 250] = 0
        cv2.imwrite(str(data / "pictures" / "lk-p04-a" / f"lk-p04-a_{k}.jpg"), view)
    with pytest.raises(SystemExit, match="look like one place"):
        recordings.freeze("v1", made, data, data / "manifests")


def test_one_road_under_two_test_codes_stops_the_freezing(folder):
    """Otherwise one place could be counted as the three independent ones that a result needs."""
    data, made = folder
    for k in range(2):
        view = np.roll(street(1), 6, axis=1)
        view[300:380, 300 * k : 300 * k + 250] = 0
        cv2.imwrite(str(data / "pictures" / "lk-p02-a" / f"lk-p02-a_{k}.jpg"), view)
    with pytest.raises(SystemExit, match="lk-p01-a .* lk-p02-a .* look like one place"):
        recordings.freeze("v1", made, data, data / "manifests")


def test_the_same_picture_under_two_test_codes_stops_the_freezing(folder):
    data, made = folder
    copy = (data / "pictures" / "lk-p01-a" / "lk-p01-a_0.jpg").read_bytes()
    (data / "pictures" / "lk-p03-a" / "lk-p03-a_0.jpg").write_bytes(copy)
    with pytest.raises(SystemExit, match="lk-p03-a_0.jpg is also in lk-p01-a"):
        recordings.freeze("v1", made, data, data / "manifests")


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        (sheets_of("lk-p01-a", 1), "1 pictures have no labels, such as lk-p01-a_1.jpg"),
        (sheets_of("lk-p01-a", 3), "labels for 1 unknown pictures, such as lk-p01-a_2.jpg"),
        (sheets_of("lk-p01-a", size=(640, 360)), "lk-p01-a_0.jpg was labelled at another size"),
        ("<annotations/>", "not a CVAT 1.1 file"),
        ("<annotations>", "no element found"),
    ],
)
def test_labels_that_do_not_fit_the_pictures_stop_the_freezing(folder, text, problem):
    data, made = folder
    (data / "labels" / "lk-p01-a" / "boxes-final.xml").write_text(text)
    with pytest.raises(SystemExit, match=problem):
        recordings.freeze("v1", made, data, data / "manifests")


def test_crossings_and_tracks_outside_the_video_stop_the_freezing(folder):
    data, made = folder
    labels = data / "labels" / "lk-p01-a"
    row = "time_ms\tline\tdirection\tclass\n{}\t{}\tforward\tcar\n"
    done = recordings.Labels(boxes="final", crossings="final", tracks="final")
    made[0] = made[0].model_copy(update={"labels": done})
    (labels / "crossings-final.tsv").write_text(row.format(61000, 1))
    (labels / "tracks-final.xml").write_text(VIDEO.replace('frame="1"', 'frame="1500"'))
    with pytest.raises(SystemExit) as stopped:
        recordings.freeze("v1", made, data, data / "manifests")
    for problem in ("61000 ms is outside", "no line 1", "another size", "frame 1500"):
        assert problem in str(stopped.value)


def test_pictures_that_were_not_blurred_or_permitted_are_not_frozen(folder):
    data, made = folder
    made[0] = made[0].model_copy(update={"privacy": "not done"})
    (data / "private" / "PERMIT-01.pdf").unlink()
    with pytest.raises(SystemExit) as stopped:
        recordings.freeze("v1", made, data, data / "manifests")
    assert "lk-p01-a: faces and plates" in str(stopped.value)
    assert "PERMIT-01 is not in private/" in str(stopped.value)


def test_a_recording_without_a_permission_is_refused():
    facts = recording().model_dump(mode="json")
    for name in ("permission", "permission_code"):
        with pytest.raises(ValueError, match=name):
            recordings.Recording.model_validate({k: v for k, v in facts.items() if k != name})


def test_the_quality_report_says_what_the_pilot_still_needs():
    nothing = recordings.quality([])
    assert not nothing["pilot"]["complete"]
    assert len(nothing["pilot"]["missing"]) == 1
    long = {"split": "test", "seconds": 900.0}
    day = [recording(f"lk-p0{n}-a", f"lk-p0{n}", **long) for n in (1, 2, 3)]
    found = recordings.quality(day)
    assert found["pilot"]["missing"] == [f"lk-p0{n}: 0 of 15 minutes at dusk" for n in (1, 2, 3)]
    dusk = [recording(f"lk-p0{n}-b", f"lk-p0{n}", light="dusk", **long) for n in (1, 2, 3)]
    assert recordings.quality(day + dusk)["pilot"] == {"complete": True, "missing": []}
    short = recordings.quality([*day, *dusk[:2], recording("lk-p03-b", "lk-p03", light="dusk")])
    assert short["pilot"]["missing"] == ["lk-p03: 1 of 15 minutes at dusk"]


def test_test_labels_by_one_person_are_not_frozen(folder):
    data, made = folder
    made[0] = made[0].model_copy(update={"labels": recordings.Labels(boxes="one person")})
    with pytest.raises(SystemExit, match="not agreed by two people"):
        recordings.freeze("v1", made, data, data / "manifests")


# --- Pictures ---


def test_standing_traffic_gives_no_repeated_pictures(tmp_path):
    film(tmp_path / "drive.mp4")
    film(tmp_path / "queue.mp4", still=True)
    assert frames.extract(tmp_path / "drive.mp4", tmp_path / "drive", 0.4)["kept"] == 6
    found = frames.extract(tmp_path / "queue.mp4", tmp_path / "queue", 0.4)
    assert found == {"kept": 1, "left_out_as_alike": 5}


def test_blur_removes_the_detail_and_leaves_the_rest():
    image = np.random.default_rng(1).integers(0, 255, (100, 200, 3), np.uint8)
    mark = Box("private", 0.25, 0.5, 0.5, 0.8)
    result = frames.blur(image, [mark])
    assert len(np.unique(result[50:80, 50:100].reshape(-1, 3), axis=0)) <= 6
    result[50:80, 50:100] = image[50:80, 50:100]
    assert np.array_equal(result, image)


def test_a_vehicle_that_the_blur_covers_is_reported():
    small, large = Labelled(Box("car", 0, 0, 0.2, 0.2)), Labelled(Box("bus", 0.5, 0, 1, 1))
    sheet = Sheet("a.jpg", 100, 100, (small, large))
    marks = [Box("private", 0, 0, 0.1, 0.1), Box("private", 0.6, 0.5, 0.7, 0.55)]
    assert frames.too_hidden(sheet, marks) == [small]


# --- Labels ---

IMAGES = """<annotations><version>1.1</version><meta/>
<image id="0" name="x/a.jpg" width="200" height="100">
<box label="car" occluded="1" xtl="20" ytl="10" xbr="60" ybr="60" z_order="0">
<attribute name="truncated">false</attribute></box>
<box label="private" occluded="0" xtl="30" ytl="40" xbr="40" ybr="45" z_order="0"/>
</image><image id="1" name="x/b.jpg" width="200" height="100"/></annotations>"""
VIDEO = """<annotations><version>1.1</version><meta><task><original_size><width>200</width>
<height>100</height></original_size></task></meta>
<track id="4" label="van">
<box frame="0" outside="0" occluded="0" keyframe="1" xtl="0" ytl="0" xbr="40" ybr="50"/>
<box frame="1" outside="0" occluded="0" keyframe="0" xtl="2" ytl="0" xbr="42" ybr="50"/>
<box frame="2" outside="1" occluded="0" keyframe="1" xtl="4" ytl="0" xbr="44" ybr="50"/>
</track></annotations>"""


def saved(tmp_path, text, name="labels.xml"):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def test_boxes_and_tracks_are_read_from_cvat(tmp_path):
    sheets = notes.read_sheets(saved(tmp_path, IMAGES))
    assert sheets["a.jpg"].vehicles == (Labelled(Box("car", 0.1, 0.1, 0.3, 0.6), True, False),)
    assert sheets["a.jpg"].private == (Box("private", 0.15, 0.4, 0.2, 0.45),)
    assert sheets["b.jpg"].vehicles == ()
    tracks = notes.read_tracks(saved(tmp_path, VIDEO))
    assert {f: [n for n, _ in items] for f, items in tracks.frames.items()} == {0: [4], 1: [4]}


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ('label="car"', 'label="tuk"'),
        ('xbr="60"', 'xbr="10"'),
        ('xbr="60"', 'xbr="300"'),
        ("<version>1.1", "<version>9"),
        ("<annotations>", '<!DOCTYPE a [<!ENTITY b "c">]><annotations>'),
        ("x/b.jpg", "x/a.jpg"),
    ],
)
def test_wrong_label_files_are_refused(tmp_path, old, new):
    with pytest.raises(ValueError):
        notes.read_sheets(saved(tmp_path, IMAGES.replace(old, new)))


@pytest.mark.parametrize(
    ("old", "new", "problem"),
    [
        ('ybr="60" z', 'ybr="60" rotation="45.00" z', "turned"),
        ("</image><image", '<polygon label="car" points="1,1;5,5;9,1"/></image><image', "polygon"),
        ("</image><image", '<tag label="car"/></image><image', "tag"),
        ("</annotations>", '<track id="0" label="car"/></annotations>', "for images"),
    ],
)
def test_shapes_that_would_be_misread_are_refused(tmp_path, old, new, problem):
    with pytest.raises(ValueError, match=problem):
        notes.read_sheets(saved(tmp_path, IMAGES.replace(old, new)))


@pytest.mark.parametrize(
    ("old", "new", "problem"),
    [
        ('frame="1"', 'frame="0"', "twice in frame 0"),
        ('frame="1"', 'frame="-1"', "frame -1"),
        ('ybr="50"/>', 'ybr="50" rotation="10"/>', "turned"),
        ("</annotations>", '<image id="0" name="a.jpg"/></annotations>', "for video"),
        ("</track>", '<points frame="0" points="1,1"/></track>', "points"),
        ("200</width>", "0</width>", "size"),
        ("<task>", "<task><frame_filter>step=2</frame_filter>", "every picture"),
    ],
)
def test_wrong_track_files_are_refused(tmp_path, old, new, problem):
    with pytest.raises(ValueError, match=problem):
        notes.read_tracks(saved(tmp_path, VIDEO.replace(old, new)))


@pytest.mark.parametrize("time", ["nan", "inf", "-5", "", "soon"])
def test_a_crossing_needs_a_real_time(tmp_path, time):
    table = f"time_ms\tline\tdirection\tclass\n{time}\t0\tforward\tcar\n"
    with pytest.raises(ValueError):
        notes.read_crossings(saved(tmp_path, table, "c.tsv"))


def test_doubtful_labels_are_listed(tmp_path):
    sheet = Sheet(
        "a.jpg",
        1000,
        500,
        (
            Labelled(Box("car", 0.1, 0.1, 0.2, 0.3)),
            Labelled(Box("van", 0.1, 0.1, 0.2, 0.3)),
            Labelled(Box("bus", 0.5, 0.5, 0.6, 0.51)),
            Labelled(Box("truck", 0.7, 0.5, 0.8, 0.7), truncated=True),
        ),
    )
    assert len(notes.sheet_problems(sheet)) == 3
    table = "time_ms\tline\tdirection\tclass\n5000\t0\tforward\tcar\n5050\t0\tforward\tcar\n"
    read = notes.read_crossings(saved(tmp_path, table + "90000\t3\treverse\tignore\n", "c.tsv"))
    assert len(notes.crossing_problems(read, 60, 1)) == 3
    with pytest.raises(ValueError, match="not allowed"):
        notes.read_crossings(saved(tmp_path, table + "9\t0\tup\tcar\n", "d.tsv"))


# --- Agreement ---


def test_kappa_worked_out_by_hand():
    pairs = [("a", "a")] * 20 + [("a", "b")] * 5 + [("b", "a")] * 10 + [("b", "b")] * 15
    assert agreement.kappa(pairs, "ab") == pytest.approx(0.4)
    assert agreement.kappa([("a", "a")] * 5, "ab") is None  # says nothing
    levels = ("low", "mid", "high")
    near = [("low", "low"), ("mid", "low"), ("high", "high")]
    far = [("low", "low"), ("high", "low"), ("high", "high")]
    assert agreement.kappa(near, levels, ordered=True) > agreement.kappa(far, levels, ordered=True)


def test_two_people_and_their_boxes():
    car, van = Box("car", 0.1, 0.1, 0.3, 0.3), Box("van", 0.5, 0.1, 0.7, 0.3)
    one = {"a": Sheet("a", 9, 9, (Labelled(car), Labelled(van)))}
    other = Sheet("a", 9, 9, (Labelled(car), Labelled(Box("car", 0.5, 0.1, 0.7, 0.3))))
    result = agreement.boxes(one, {"a": other})
    assert (result["drawn_by_both"], result["same_class"], result["enough"]) == (1, 0.5, False)
    assert result["differences"] == [{"picture": "a", "first": "van", "second": "car"}]
    alone = agreement.boxes(one, {"a": Sheet("a", 9, 9, (Labelled(car),))})
    assert alone["differences"] == [{"picture": "a", "only": "first", "class": "van"}]


def test_two_people_and_their_crossings():
    one = [Crossing(1000, 0, "forward", "car"), Crossing(9000, 0, "forward", "van")]
    other = [Crossing(1400, 0, "reverse", "car"), Crossing(20000, 0, "forward", "van")]
    result = agreement.crossings(one, other)
    assert (result["seen_by_both"], result["same_direction"]) == (0.5, 0)
    assert result["median_time_difference_ms"] == 400
    assert len(result["differences"]) == 3
    same = [*one, Crossing(12000, 1, "reverse", "bus")]
    assert agreement.crossings(same, same)["enough"]
    assert agreement.crossings([], [])["seen_by_both"] is None


# --- Tracking ---


def moving(numbers):
    """One vehicle followed for as many frames as there are numbers; None is a missed frame."""
    result = []
    for n, number in enumerate(numbers):
        box = Box("car", 0.1 + n * 0.01, 0.2, 0.2 + n * 0.01, 0.3)
        found = [] if number is None else [(number, box)]
        result.append(tracking_metrics.frame_of([(7, box)], found))
    return tracking_metrics.evaluate({"clip": result})["clip"]


def test_a_vehicle_followed_perfectly():
    result = moving([1] * 8)
    assert result["hota"] == result["idf1"] == result["mota"] == pytest.approx(1)
    assert (result["identity_switches"], result["broken_tracks"]) == (0, 0)


def test_a_new_number_halfway():
    """Every box is right, so detection is perfect; each half explains half of the vehicle."""
    result = moving([1] * 4 + [2] * 4)
    assert result["detection_accuracy"] == pytest.approx(1)
    assert result["association_accuracy"] == pytest.approx(0.5)
    assert result["hota"] == pytest.approx(0.5**0.5)
    assert (result["idf1"], result["identity_switches"]) == (0.5, 1)


def test_a_gap_is_not_a_switch():
    other = Box("car", 0.8, 0.8, 0.9, 0.9)
    clip = []
    for n in range(6):
        box = Box("car", 0.1, 0.2, 0.2, 0.3)
        found = [(5, other)] + ([] if n in (2, 3) else [(1, box)])
        clip.append(tracking_metrics.frame_of([(7, box), (8, other)], found))
    result = tracking_metrics.evaluate({"clip": clip})["clip"]
    assert (result["identity_switches"], result["broken_tracks"]) == (0, 1)
    assert result["recall"] == pytest.approx(10 / 12)


def test_tracks_on_ignored_vehicles_are_left_out():
    ignored, car = Box(IGNORE, 0.5, 0.5, 0.9, 0.9), Box("car", 0.1, 0.1, 0.2, 0.2)
    frame = tracking_metrics.frame_of(
        [(1, car), (2, ignored)], [(1, car), (9, Box("car", 0.6, 0.6, 0.7, 0.7))]
    )
    assert (list(frame.truth), list(frame.found)) == ([1], [1])


# --- Evaluation ---


def view(place, truth, found, **facts):
    vehicles = tuple(Labelled(b, **facts) for b in truth)
    name = f"{place}-{len(truth)}-{len(found)}"
    scene = Scene(name, place, tuple(truth), tuple(found))
    return evaluation.View(scene, vehicles, "day", "dry", 720)


def test_three_places_give_a_warning_and_missing_classes_give_no_score():
    car, van = Box("car", 0.1, 0.1, 0.3, 0.4), Box("van", 0.5, 0.1, 0.7, 0.4)
    seen = [Found(car, 0.9), Found(van, 0.8)]
    good = [view(p, [car, van], seen) for p in ("lk-p01", "lk-p02", "lk-p03")]
    basic = [view(v.scene.place, [car, van], seen[:1]) for v in good]
    report = evaluation.detection({"old": basic, "new": good}, {"old": SHARED, "new": CLASSES})
    old, new = report["models"]["old"], report["models"]["new"]
    assert (old["all_seven_classes"], old["cannot_report"]) == (None, ["three_wheeler", "van"])
    assert old["shared_classes"]["map50"] == pytest.approx(1)  # the van is not held against it
    assert new["all_seven_classes"]["intervals_95"]["map50"] == pytest.approx([1, 1])
    assert "Only 3 places" in new["all_seven_classes"]["interval_note"]  # looks exact, is not
    local = report["local"]["new"]
    assert (local["vehicles"], local["places"], local["map50"]) == (6, 3, pytest.approx(1))
    assert local["per_class"].keys() == set(CLASSES)
    assert sum(c["vehicles"] for c in local["per_class"].values()) == 6
    assert report["local"]["old"]["map50"] is report["local"]["old"]["per_class"] is None
    assert report["too_few_to_judge"] == list(CLASSES)
    assert len(new["all_seven_classes"]["precision_at_recall_0_to_1"]["car"]) == 101


def test_errors_and_conditions_are_counted():
    car, far = Box("car", 0.1, 0.1, 0.3, 0.4), Box("car", 0.6, 0.6, 0.62, 0.62)
    views = [view("lk-p01", [car, far], [Found(car, 0.9), Found(Box("car", 0.8, 0, 1, 0.3), 0.8)])]
    result = evaluation.score_scenes([v.scene for v in views], ["car"])["per_class"]["car"]
    assert (result["false_positives"], result["false_negatives"], result["f1"]) == (1, 1, 0.5)
    recall = evaluation.conditions(views, ["car"])["recall"]
    assert recall["small: under 32 px high at 640"] == {"vehicles": 1, "recall": 0}
    assert recall["mostly visible"] == {"vehicles": 2, "recall": 0.5}
    assert recall["cut by the edge"]["recall"] is None


def test_detection_is_given_for_each_density():
    def row(count):
        boxes = [Box("car", n / 25, 0.1, n / 25 + 0.03, 0.2) for n in range(count)]
        return view(f"lk-p{count:02d}", boxes, [])

    result = evaluation.conditions([row(n) for n in (0, 9, 10, 20)], ["car"])
    found = {k: v["vehicles"] for k, v in result.items() if k.startswith("density")}
    assert found == {
        "density: sparse, 0 to 9 vehicles": 9,
        "density: medium, 10 to 19 vehicles": 10,
        "density: dense, 20 or more vehicles": 20,
    }


def event(time, kind="car", way="forward"):
    return Event(time, 0, evaluation.Direction(way), VehicleClass(kind))


def test_counting_worked_out_by_hand():
    truth = [
        Crossing(1000, 0, "forward", "car"),
        Crossing(5000, 0, "forward", "van"),
        Crossing(9000, 0, "reverse", "bus"),
        Crossing(15000, 0, "forward", IGNORE),
    ]
    events = [
        event(1100),
        event(1300),  # the same car again
        event(5200),  # the van, called a car
        event(15100, "truck"),  # on an ignored vehicle
        event(30000),  # nothing there
    ]
    clip = evaluation.Counted("lk-p01-a", "lk-p01", events, truth)
    result = evaluation.count_scores([clip], SHARED)
    assert (result["labelled"], result["counted"], result["matched"]) == (3, 4, 2)
    assert (result["precision"], result["recall"]) == (0.5, pytest.approx(2 / 3))
    assert result["counted_twice_rate"] == 0.25
    assert result["class_accuracy_of_classes_it_knows"] == 1  # it cannot know the van
    assert result["per_class"]["car"]["error"] == 3
    assert result["per_class"]["van"]["relative_error"] == -1
    assert result["per_class"]["truck"]["relative_error"] is None


def test_events_of_different_clips_are_never_paired():
    clips = [
        evaluation.Counted("a", "lk-p01", [event(1000)], []),
        evaluation.Counted("b", "lk-p02", [], [Crossing(1000, 0, "forward", "car")]),
    ]
    assert evaluation.count_scores(clips, SHARED)["matched"] == 0


def clips(places, each, lights=("day", "dusk"), kind="car"):
    """Perfect counts: one clip for each place and light."""
    times = [2000 * n for n in range(each)]
    return [
        evaluation.Counted(
            f"{p}-{light}",
            p,
            [event(t) for t in times],
            [Crossing(t, 0, "forward", kind) for t in times],
            light,
        )
        for p in places
        for light in lights
    ]


@pytest.mark.parametrize(
    ("given", "missing"),
    [
        (clips("abc", 50), None),
        (clips("abc", 49), "crossings"),
        (clips("ab", 80, ("day", "dusk", "night")), "places"),
        (clips("abcd", 100, ("day",)), "clips"),
        (clips("abcdef", 60, ("day",)), "lighting_conditions"),
        (clips("abc", 50, kind="van"), "type_at_crossing"),  # right count, wrong type
    ],
)
def test_the_counting_requirement_is_the_one_of_the_specification(given, missing):
    result = evaluation.counting(given, SHARED)
    assert result["met"] is (missing is None)
    if missing:
        assert result["requirement"][missing] is False
    assert result["intervals_95"]["recall"] == [1, 1]


def test_counts_are_given_for_each_light_and_each_recording():
    given = clips("abc", 50)
    given[0] = evaluation.Counted("a-day", "a", [], given[0].truth, "day")
    result = evaluation.counting(given, SHARED)
    assert {k: v["recall"] for k, v in result["lights"].items()} == {"day": 100 / 150, "dusk": 1}
    assert (result["recordings"]["a-day"]["recall"], len(result["recordings"])) == (0, 6)


def test_types_with_few_examples_do_not_enter_the_mean():
    few = clips("a", 29) + clips("b", 5, kind="van")
    assert evaluation.types_at_crossing(few)["f1"].keys() == {"car"}  # 58 cars, 10 vans


def test_tracking_uses_only_labelled_frames():
    def seen(n):
        box = (100.0 + n * 4, 200.0, 220.0 + n * 4, 300.0)
        return SeenFrame(n * 40.0, [Detection(box, 0.9, VehicleClass.CAR)])

    def label(n):
        return Labelled(
            Box("car", (100 + n * 4) / 1280, 200 / 720, (220 + n * 4) / 1280, 300 / 720)
        )

    truth = {n: ((3, label(n)),) for n in range(10, 20)}
    found = evaluation.track_frames([(n, seen(n)) for n in range(30)], truth, (1280, 720))
    result = tracking_metrics.evaluate({"clip": found})["clip"]
    assert (result["frames"], result["identity_switches"]) == (10, 0)
    assert result["hota"] == pytest.approx(1)


# --- Approval ---


SUMS = {"new": "abc", "old": "def"}


def local_report(**changes):
    return {
        "dataset": "lk-v1",
        "dataset_digest": "d",
        "split": "test",
        "checkpoints": {"new": "abc"},
        "local": {"new": {"vehicles": 400, "places": 3, "map50": 0.6}},
    } | changes


@pytest.mark.parametrize(
    ("changes", "places", "problem"),
    [
        ({"split": "val"}, ["lk-p01"], "frozen"),
        ({"dataset_digest": "other"}, ["lk-p01"], "frozen"),
        ({"checkpoints": {"new": "other"}}, ["lk-p01"], "checkpoint"),
        ({}, ["in-p01"], "not in Sri Lanka"),
        ({"dataset": "missing"}, ["lk-p01"], "manifest"),
    ],
)
def test_only_a_frozen_sri_lankan_test_can_support_an_approval(tmp_path, changes, places, problem):
    manifest = {"digest": "d", "places": {"test": places}}
    (tmp_path / "lk-v1.json").write_text(json.dumps(manifest))
    with pytest.raises(SystemExit, match=problem):
        promote.local_result("new", "old", SUMS, local_report(**changes), tmp_path)


def test_a_model_without_a_seven_class_score_gets_zero(tmp_path):
    manifest = {"digest": "d", "places": {"test": ["lk-p01", "lk-p02", "lk-p03"]}}
    (tmp_path / "lk-v1.json").write_text(json.dumps(manifest))
    report = local_report(local={"new": {"vehicles": 400, "places": 3, "map50": None}})
    assert promote.local_result("new", "old", SUMS, report, tmp_path)["map50"] == 0


def test_the_comparison_comes_from_the_sri_lankan_report_with_the_same_baseline(tmp_path):
    manifest = {"digest": "d", "places": {"test": ["lk-p01", "lk-p02", "lk-p03"]}}
    (tmp_path / "lk-v1.json").write_text(json.dumps(manifest))
    names = ("old", "new")
    car = Box("car", 0.1, 0.1, 0.3, 0.3)
    scenes = [Scene(f"{n}.jpg", f"lk-p0{n}", (car,), (Found(car, 0.9),)) for n in (1, 2, 3)]
    views = [evaluation.View(s, (Labelled(car),), "day", "dry", 720) for s in scenes]
    measured = evaluation.detection(dict.fromkeys(names, views), dict.fromkeys(names, CLASSES))
    report = local_report() | measured | {"checkpoints": SUMS}
    found = promote.local_result("new", "old", SUMS, report, tmp_path)
    assert found["places"] == 3
    assert found["comparison"]["old"]["gain"]["map50_gain"] == 0
    assert found["comparison"]["old"]["drops"]["bus"] is None  # there was none to find
    with pytest.raises(SystemExit, match="another checkpoint"):
        wrong = report | {"checkpoints": SUMS | {"old": "other"}}
        promote.local_result("new", "old", SUMS, wrong, tmp_path)


def test_the_approval_rules_are_the_ones_written_before_training():
    rules = json.loads(promote.RULES.read_text(encoding="utf-8"))["rules"]
    assert rules["every_class_usable"]["min_vehicles"] == evaluation.MIN_EACH == 100
    assert rules["every_class_usable"]["min_ap50"] == 0.5
    assert rules["every_class_usable"]["measured_on"] == "the frozen Sri Lankan test set"
    assert rules["no_shared_class_much_worse"]["max_drop_ap50"] == 0.03
    assert rules["better_on_shared_classes"]["min_gain_lower_bound"] == 0
    for rule in ("better_on_shared_classes", "no_shared_class_much_worse"):
        assert rules[rule]["min_places"] == 10
        assert rules[rule]["measured_on"] == "the frozen Sri Lankan test set"
    assert rules["fast_enough"]["max_cpu_p95_ms"] == 90
    local = rules["shown_in_sri_lanka"]
    assert (local["min_vehicles"], local["min_places"], local["min_ap50"]) == (300, 3, 0.5)
