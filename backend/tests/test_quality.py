"""Data quality checks, on SYNTHETIC frame times and SYNTHETIC pictures."""

import cv2
import numpy as np
import pytest

from app.analytics.congestion import Reason
from app.analytics.counting.geometry import Point, Region
from app.analytics.intelligence import TrafficIntelligence
from app.analytics.quality import SPEED_BLOCKING, Issue, QualityMonitor, first_blocking, shift
from app.vision.stability import CameraWatch
from app.vision.types import MAX_GAP_MS, CameraPose

STILL = (1.0, 0.0, 0.0, 0.0, 1.0, 0.0)


def moved(x=0.0, y=0.0, known=True):
    return CameraPose((1.0, 0.0, x, 0.0, 1.0, y), known)


def run(fps, seconds=10, seen=3, missed=0, monitor=None, start=0.0, pose=None):
    monitor = monitor or QualityMonitor()
    for i in range(int(fps * seconds) + 1):
        monitor.update(start + i * 1000 / fps, seen, missed, 1.0, pose or moved())
    return monitor


def test_good_video_has_no_issues():
    assert run(15).issues() == []


@pytest.mark.parametrize(
    ("fps", "issue"),
    [(9, Issue.LOW_FPS), (4.5, Issue.LOW_FPS), (3, Issue.VERY_LOW_FPS), (1, Issue.VERY_LOW_FPS)],
)
def test_low_frame_rates_are_reported(fps, issue):
    assert run(fps).issues() == [issue]


def test_the_first_seconds_are_not_enough():
    assert run(30, seconds=1.5).issues() == [Issue.INSUFFICIENT_FRAMES]
    assert QualityMonitor().issues()[0] is Issue.INSUFFICIENT_FRAMES


def test_a_gap_starts_again():
    monitor = run(15)
    monitor.update(10_000 + MAX_GAP_MS + 1, 3, 0, 1.0, moved())
    assert monitor.issues() == [Issue.INSUFFICIENT_FRAMES]


def test_old_frames_leave_the_window():
    monitor = run(30)
    run(5, seconds=10, monitor=monitor, start=10_100)
    assert monitor.issues() == [Issue.LOW_FPS]


def test_bridged_sightings_are_reported():
    assert Issue.UNSTABLE_DETECTIONS in run(15, seen=3, missed=1).issues()
    assert Issue.UNSTABLE_DETECTIONS not in run(15, seen=10, missed=1).issues()
    assert run(15, seen=0).missed_share is None


def test_failed_frames_are_reported_and_then_blocking():
    monitor = run(10)
    for i in range(20):
        monitor.failed(10_000 + i)
    assert Issue.SOME_DETECTIONS_FAILED in monitor.issues()
    for i in range(100):
        monitor.failed(10_020 + i)
    assert first_blocking(monitor.issues()) is Issue.DETECTION_FAILING
    run(10, monitor=monitor, start=25_000)
    assert monitor.issues() == []


def test_one_failed_frame_is_not_a_pattern():
    monitor = QualityMonitor()
    monitor.failed(0)
    assert monitor.issues()[0] is Issue.INSUFFICIENT_FRAMES


# Camera


def test_a_moving_camera_blocks_until_it_has_been_still():
    monitor = run(20)
    monitor.update(10_050, 3, 0, 1.0, moved(0.025))
    assert Issue.CAMERA_MOVING in monitor.issues()
    run(20, seconds=4, monitor=monitor, start=10_100, pose=moved(0.025))
    assert Issue.CAMERA_MOVING in monitor.issues()
    run(20, seconds=2, monitor=monitor, start=14_150, pose=moved(0.025))
    assert monitor.issues() == []


def test_slow_drift_adds_up():
    monitor = QualityMonitor()
    seen = {}
    for second in range(40):
        for tenth in range(10):  # the camera is checked once a second
            pose = moved(0.0049 * second) if tenth == 0 else None
            monitor.update(second * 1000.0 + tenth * 100, 3, 0, 1.0, pose)
        for issue in monitor.issues():
            seen.setdefault(issue, second)
    assert seen[Issue.CAMERA_DRIFTED] == 7  # more than 0.03
    assert seen[Issue.CAMERA_MOVED] == 31  # more than 0.15
    assert Issue.CAMERA_MOVING not in seen


def test_drift_blocks_speed_but_not_congestion():
    assert first_blocking([Issue.CAMERA_DRIFTED]) is None
    assert first_blocking([Issue.CAMERA_DRIFTED], SPEED_BLOCKING) is Issue.CAMERA_DRIFTED


def test_movement_is_measured_from_when_the_setup_was_saved():
    assert run(10, pose=moved(5.0)).camera_shift == 0


def test_an_uncheckable_background_is_reported():
    assert run(15, pose=moved(known=False)).issues() == [Issue.CAMERA_UNCHECKED]


def test_zoom_and_rotation_count_as_movement():
    assert shift(STILL, (1.1, 0, 0, 0, 1.1, 0), 1.0) == pytest.approx(0.075 * 2**0.5)
    assert shift(STILL, (0.0, -1.0, 1.0, 1.0, 0.0, 0.0), 1.0) > 0.4


# Following the background


@pytest.fixture(scope="module")
def scene():
    """A SYNTHETIC street: random blocks, much larger than the view."""
    random = np.random.default_rng(1)
    picture = np.full((900, 1500, 3), 110, np.uint8)
    for _ in range(500):
        x, y = random.integers(0, 1450), random.integers(0, 850)
        w, h = random.integers(10, 80, 2)
        colour = [int(c) for c in random.integers(0, 255, 3)]
        cv2.rectangle(picture, (int(x), int(y)), (int(x + w), int(y + h)), colour, -1)
    return cv2.GaussianBlur(picture, (3, 3), 0)


def view(scene, x=300, y=200, width=640, height=480):
    return scene[y : y + height, x : x + width].copy()


def follow(pictures, vehicles=()):
    watch = CameraWatch()
    return [watch.check(p, i * 1000.0, vehicles) for i, p in enumerate(pictures)]


def test_a_still_camera_stays_at_zero_despite_noise(scene):
    random = np.random.default_rng(2)
    noisy = [
        np.clip(view(scene) + random.normal(0, 6, (480, 640, 3)), 0, 255).astype(np.uint8)
        for _ in range(10)
    ]
    poses = follow(noisy)
    assert all(p.known for p in poses)
    assert max(shift(poses[0].transform, p.transform, 4 / 3) for p in poses) < 0.003


@pytest.mark.parametrize(("dx", "dy"), [(24, 0), (0, -12), (48, 24), (-96, 0)])
def test_a_known_movement_is_measured(scene, dx, dy):
    first, second = follow([view(scene), view(scene, 300 + dx, 200 + dy)])
    assert second.known
    found = shift(first.transform, second.transform, 4 / 3)
    assert found == pytest.approx(np.hypot(dx, dy) / 480, abs=0.003)


def test_a_long_pan_adds_up_across_followed_frames(scene):
    poses = follow([view(scene, 100 + 24 * i) for i in range(25)])
    assert shift(poses[0].transform, poses[-1].transform, 4 / 3) == pytest.approx(1.2, abs=0.02)


def test_slow_change_of_light_is_not_movement(scene):
    pictures = [(view(scene) * (1 - 0.006 * i)).astype(np.uint8) for i in range(100)]
    poses = follow(pictures)
    assert shift(poses[0].transform, poses[-1].transform, 4 / 3) < 0.01


def test_vehicles_do_not_look_like_camera_movement(scene):
    """A lorry covering a third of the view drives past a still camera."""
    pictures, watch, poses = [], CameraWatch(), []
    lorry = view(scene, 900, 50, 220, 300)
    for i in range(12):
        x = 30 * i
        picture = view(scene)
        picture[100:400, x : x + 220] = lorry
        pictures.append(picture)
        poses.append(watch.check(picture, i * 1000.0, [(x, 100, x + 220, 400)]))
    assert max(shift(poses[0].transform, p.transform, 4 / 3) for p in poses) < 0.005


def test_a_hidden_background_is_unknown_not_moved(scene):
    watch = CameraWatch()
    first = watch.check(view(scene), 0, [])
    for i in range(1, 6):
        hidden = np.full((480, 640, 3), 60, np.uint8)
        pose = watch.check(hidden, i * 1000.0, [(0, 0, 640, 480)])
        assert not pose.known
        assert pose.transform == first.transform
    assert watch.check(view(scene), 6000, []).known


def test_another_view_is_a_large_movement(scene):
    poses = follow([view(scene, 0, 0), *[view(scene, 800, 400)] * 3])
    assert shift(poses[0].transform, poses[-1].transform, 4 / 3) > 0.5


def test_a_turned_phone_is_a_large_movement(scene):
    poses = follow([view(scene), view(scene, width=480, height=640)])
    assert shift(poses[0].transform, poses[1].transform, 1.0) > 0.5


def test_a_blank_picture_proves_nothing():
    poses = follow([np.full((480, 640, 3), 5, np.uint8)] * 5)
    assert not any(p.known for p in poses)


def test_it_checks_about_once_a_second(scene):
    watch = CameraWatch()
    checked = [watch.check(view(scene), i * 100.0, []) for i in range(50)]
    assert sum(pose is not None for pose in checked) == 5


# Together


def test_failing_detection_withdraws_earlier_results():
    traffic = TrafficIntelligence([Region((Point(0, 0), Point(1, 0), Point(1, 1)))])
    for i in range(50):
        traffic.update(i * 100.0, [], [], 1.0, moved())
    assert traffic.congestion.current.reason is Reason.NOT_ENOUGH_OBSERVED
    for i in range(60):
        traffic.failed(5000 + i * 100.0)
    assert traffic.congestion.current.reason is Issue.DETECTION_FAILING
    assert traffic.issues[0] is Issue.DETECTION_FAILING


def test_issues_name_what_is_missing():
    traffic = TrafficIntelligence()
    for i in range(50):
        traffic.update(i * 100.0, [], [], 1.0, moved())
    assert traffic.issues == [Issue.NOT_CALIBRATED, Issue.NO_REGION]


def test_a_repeated_frame_changes_nothing():
    traffic = TrafficIntelligence()
    traffic.update(100, [], [], 1.0, None)
    traffic.update(100, [], [], 1.0, None)
    assert traffic.samples == 1
