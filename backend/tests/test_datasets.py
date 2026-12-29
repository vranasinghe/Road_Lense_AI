"""Dataset checks, on small invented pictures and labels."""

import hashlib
import json

import cv2
import numpy as np
import pytest

from ml.datasets import fetch, prepare, scenes
from ml.datasets.records import Box, Picture, distribution, read_coco, read_yolo, to_yolo
from ml.datasets.taxonomy import CLASSES, IGNORE, UVH_26, mapping


def coco(*boxes, categories=((1, "Sedan"), (2, "Three-wheeler"), (3, "Others"))):
    return {
        "images": [{"id": 7, "file_name": "a.png", "width": 200, "height": 100}],
        "categories": [{"id": i, "name": n} for i, n in categories],
        "annotations": [
            {"id": n, "image_id": image, "category_id": kind, "bbox": box}
            for n, (image, kind, box) in enumerate(boxes)
        ],
    }


def test_every_source_class_has_a_rule_and_all_seven_are_reached():
    assert set(UVH_26.values()) == {*CLASSES, IGNORE}
    with pytest.raises(ValueError, match="Hovercraft"):
        mapping({"Sedan", "Hovercraft"}, UVH_26)


def test_boxes_become_fractions_and_keep_their_class():
    [picture], found = read_coco(coco((7, 1, [20, 10, 40, 50]), (7, 2, [100, 0, 50, 50])), UVH_26)
    assert picture.boxes == (
        Box("car", 0.1, 0.1, 0.3, 0.6),
        Box("three_wheeler", 0.5, 0, 0.75, 0.5),
    )
    assert not found


def test_broken_labels_are_left_out_and_counted():
    nan = float("nan")
    [picture], found = read_coco(
        coco(
            (7, 1, [20, 10, 40, 50]),
            (7, 1, [20, 10, 40, 50]),  # the same vehicle again
            (7, 2, [20, 10, 40, 50]),  # another class in the same place is kept
            (7, 1, [0, 0, 3, 50]),
            (7, 1, [300, 10, 40, 50]),
            (7, 1, [10, 10, -5, 50]),
            (7, 1, [nan, 10, 40, 50]),
            (8, 1, [20, 10, 40, 50]),
            (7, 9, [20, 10, 40, 50]),
            (7, 1, [180, 10, 40, 50]),
        ),
        UVH_26,
    )
    assert found == {
        "drawn twice": 1,
        "too small or outside the picture": 4,
        "unknown picture or class": 2,
        "cut to the picture's edge": 1,
    }
    assert [b.label for b in picture.boxes] == ["car", "three_wheeler", "car"]
    assert picture.boxes[-1].right == 1


def test_yolo_lines_survive_a_round_trip_and_leave_out_ignored_vehicles():
    boxes = [Box("van", 0.1, 0.2, 0.3, 0.6), Box(IGNORE, 0.5, 0.5, 0.9, 0.9)]
    text = to_yolo(boxes)
    [back], found = read_yolo(text, dict(enumerate(CLASSES)))
    assert back.label == "van" and not found
    assert (back.left, back.bottom) == (pytest.approx(0.1), pytest.approx(0.6))
    _, found = read_yolo("9 0 0 1 1\n0 a b c d\n0 0.5 0.5 0 0.1\n", dict(enumerate(CLASSES)))
    assert found == {"unreadable line": 2, "empty or outside the picture": 1}


def test_distribution_counts_boxes_and_pictures():
    car = Box("car", 0, 0, 1, 1)
    counts = distribution([Picture("a", (car, car)), Picture("b", (car,)), Picture("c", ())])
    assert counts["car"] == {"boxes": 3, "pictures": 2}
    assert counts["bicycle"] == {"boxes": 0, "pictures": 0}


def street(seed, shift=(0, 0), vehicles=0):
    """SYNTHETIC: random blocks stand for buildings, and moving circles for vehicles."""
    dice = np.random.default_rng(seed)
    image = np.full((720, 1280, 3), 120, np.uint8)
    for _ in range(140):
        x, y = dice.integers(0, 1250), dice.integers(0, 700)
        w, h = dice.integers(15, 120, 2)
        color = tuple(int(c) for c in dice.integers(0, 255, 3))
        cv2.rectangle(image, (int(x), int(y)), (int(x + w), int(y + h)), color, -1)
    move = np.float32([[1, 0, shift[0]], [0, 1, shift[1]]])
    image = cv2.warpAffine(image, move, (1280, 720), borderValue=(120, 120, 120))
    other = np.random.default_rng(1000 + vehicles)
    for _ in range(vehicles):
        cv2.circle(image, tuple(int(v) for v in other.integers(100, 600, 2)), 45, (20, 20, 200), -1)
    return cv2.convertScaleAbs(image, alpha=1 - 0.04 * vehicles, beta=vehicles)


def save(path, image):
    path.write_bytes(cv2.imencode(".jpg", image)[1].tobytes())


def test_pictures_of_one_place_are_grouped_despite_traffic_light_and_a_moved_camera(tmp_path):
    pictures = {
        "a1": street(1),
        "b1": street(2),
        "a2": street(1, shift=(40, 15), vehicles=5),
        "a3": street(1, vehicles=3),
        "c1": street(3),
    }
    looks = []
    for name, image in pictures.items():
        save(tmp_path / f"{name}.jpg", image)
        looks.append(scenes.describe(tmp_path / f"{name}.jpg"))
    labels, info = prepare.find_places(looks, workers=1)
    assert labels[0] == labels[2] == labels[3]
    assert len({labels[0], labels[1], labels[4]}) == 3
    assert (info["groups"], info["largest_group"], info["pictures_alone"]) == (3, 3, 2)


def test_links_are_followed_through_a_shared_picture():
    groups = scenes.Groups(5)
    groups.join(0, 3)
    groups.join(3, 4)
    assert groups.labels() == [0, 1, 2, 0, 0]


def test_exact_and_near_duplicates():
    assert scenes.exact_duplicates(["x", "y", "x", "z", "x"]) == [[0, 2, 4]]
    image = cv2.cvtColor(street(1), cv2.COLOR_BGR2GRAY)
    noisy = cv2.add(image, np.random.default_rng(0).integers(0, 4, image.shape, np.uint8))
    other = cv2.cvtColor(street(2), cv2.COLOR_BGR2GRAY)
    prints = np.stack([scenes.fingerprint(i) for i in (image, other, noisy)])
    assert scenes.near_duplicates(prints) == {(0, 2)}


@pytest.mark.parametrize(
    ("damage", "reason"),
    [
        (lambda p, d: p.unlink(), "missing"),
        (lambda p, d: p.write_bytes(d[:-500]), "changed since it was downloaded"),
        (lambda p, d: None, None),
    ],
)
def test_changed_or_missing_pictures_are_found(tmp_path, damage, reason):
    path = tmp_path / "x.jpg"
    save(path, street(1))
    data = path.read_bytes()
    damage(path, data)
    assert prepare.problem(path, hashlib.sha256(data).hexdigest(), (1280, 720)) == reason


@pytest.mark.parametrize(
    ("data", "reason"),
    [
        (b"not a picture", "unreadable"),
        (cv2.imencode(".jpg", street(1)[:300])[1].tobytes(), "wrong size"),
        (cv2.imencode(".jpg", np.full((720, 1280, 3), 90, np.uint8))[1].tobytes(), "blank"),
    ],
)
def test_corrupt_pictures_are_found_even_when_the_checksum_is_right(tmp_path, data, reason):
    path = tmp_path / "x.jpg"
    path.write_bytes(data)
    assert prepare.problem(path, hashlib.sha256(data).hexdigest(), (1280, 720)) == reason


def test_splits_are_repeatable_have_the_asked_size_and_keep_groups_whole():
    names = [str(n) for n in range(5000)]
    first = [scenes.split_of(n, 1, prepare.SPLITS) for n in names]
    assert first == [scenes.split_of(n, 1, prepare.SPLITS) for n in names]
    assert first != [scenes.split_of(n, 2, prepare.SPLITS) for n in names]
    for split, share in prepare.SPLITS.items():
        assert first.count(split) / 5000 == pytest.approx(share, abs=0.02)


@pytest.fixture
def dataset(tmp_path, monkeypatch):
    """Twelve invented places with three pictures each, one exact copy and one broken file."""
    folder = tmp_path / "uvh"
    remotes, files = [], {}
    images, boxes = [], []
    for n in range(12):
        for k in range(3):
            name = f"{n}{k}.png"
            files[name] = cv2.imencode(".png", street(n + 1, shift=(k * 9, 0), vehicles=k))[1]
    files["copy.png"] = files["00.png"]
    for i, (name, data) in enumerate(files.items()):
        raw = data.tobytes()
        remotes.append(fetch.Remote(name, name, hashlib.sha256(raw).hexdigest()))
        images.append({"id": i, "file_name": name, "width": 1280, "height": 720})
        boxes.append({"id": i, "image_id": i, "category_id": 1, "bbox": [100, 100, 90, 60]})
    folder.mkdir()
    failed = fetch.fetch_images(folder, remotes, 2, lambda url, sha: files[url].tobytes())
    assert failed == []
    document = {"images": images, "annotations": boxes, "categories": [{"id": 1, "name": "Van"}]}
    (folder / "UVH-26-MV-Train.json").write_text(json.dumps(document))
    empty = {"images": [], "annotations": [], "categories": []}
    (folder / "UVH-26-MV-Val.json").write_text(json.dumps(empty))
    (folder / "images" / "31.jpg").write_bytes(b"broken")
    monkeypatch.setattr(prepare, "FOLDER", folder)
    monkeypatch.setattr(prepare, "PREPARED", tmp_path / "prepared")
    monkeypatch.setattr(prepare, "MANIFESTS", tmp_path / "manifests")
    return folder


def test_preparing_a_whole_dataset(dataset, tmp_path):
    items, checks, _ = prepare.prepare(37, 2)
    assert checks["unusable_pictures"] == {"31.png": "changed since it was downloaded"}
    assert len(checks["exact_duplicates_removed"]) == 1
    assert len(items) == 35
    # No place may be in two splits.
    for n in range(12):
        same = [i for i in items if i.picture.name[:-5] == str(n) or i.picture.name == "copy.png"]
        same = [i for i in same if i.picture.name != "copy.png" or n == 0]
        assert len({i.group for i in same}) == len({i.split for i in same}) == 1

    summary = prepare.write("v1", items, checks)
    assert sum(s["pictures"] for s in summary["splits"].values()) == 35
    given_to_trainer = (tmp_path / "prepared" / "v1" / "dataset.yaml").read_text()
    assert "train.txt" in given_to_trainer and "val.txt" in given_to_trainer
    assert "test" not in given_to_trainer.replace(str(tmp_path.as_posix()), "")
    label = dataset / "labels" / f"{items[0].file[:-4]}.txt"
    assert label.read_text() == "5 0.113281 0.180556 0.070312 0.083333\n"

    again, _, _ = prepare.prepare(37, 1)
    assert prepare.digest(again) == summary["digest"]


def test_the_manifest_changes_when_a_label_does():
    item = prepare.Item(Picture("a", (Box("car", 0, 0, 0.5, 0.5),)), "a.jpg", "s", "t", "g", "val")
    moved = prepare.Item(Picture("a", (Box("car", 0, 0, 0.5, 0.6),)), "a.jpg", "s", "t", "g", "val")
    assert prepare.digest([item]) != prepare.digest([moved])


def test_unreadable_downloads_are_reported_and_retried_later(tmp_path):
    remotes = [fetch.Remote("a.png", "bad", "0")]
    assert (
        "not a readable picture" in fetch.fetch_images(tmp_path, remotes, 1, lambda u, s: b"?")[0]
    )
    good = cv2.imencode(".png", np.zeros((1080, 1920, 3), np.uint8))[1].tobytes()
    assert fetch.fetch_images(tmp_path, remotes, 1, lambda u, s: good) == []
    [line] = (tmp_path / "index.jsonl").read_text().splitlines()
    stored = json.loads(line)
    assert (stored["source_size"], stored["size"]) == ([1920, 1080], [1280, 720])


def test_only_approved_sources_from_known_hosts_can_be_fetched():
    assert fetch.source("uvh-26")["license"] == "CC BY 4.0"
    for rejected in ("idd", "autorickshaw-bd", "coco", "sri-lanka-local"):
        with pytest.raises(SystemExit, match="not approved"):
            fetch.source(rejected)
    with pytest.raises(ValueError, match="Unexpected address"):
        fetch.download("https://example.com/file.zip")
