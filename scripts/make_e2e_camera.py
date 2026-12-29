"""Write fake camera files for the browser tests. SYNTHETIC: built from one real photo (bus.jpg).

still.mjpeg  one repeated frame, with the bus position computed directly by the model
pan.mjpeg    the same scene with camera motion
cross.mjpeg  the bus drives across the picture in each direction, once per 12 s loop
cross.webm   one loop of the same, as a video file to upload
queue.mjpeg  six copies of the bus standing still
speed.webm   the bus drives past 7 times at exactly SPEED_PX pixels per second
"""

import json
import math
import sys
from collections.abc import Iterable, Iterator
from pathlib import Path

import cv2
import numpy as np
from benchmark import crossing_jpegs, panned_jpegs

from app.core.config import get_settings
from app.vision.detector import VehicleDetector

SIZE = (1280, 720)
SPEED_PX = 640


def bus_picture(width: int, height: int) -> np.ndarray:
    from ultralytics.utils import ASSETS

    photo = cv2.imread(str(ASSETS / "bus.jpg"))
    assert photo is not None  # noqa: S101
    return cv2.resize(photo[225:760, 0:810], (width, height))


def street() -> np.ndarray:
    """A road between two strips of random blocks, so a still camera can be recognised as still."""
    random = np.random.default_rng(1)
    blocks = random.integers(60, 200, (24, 43, 1), np.uint8).repeat(3, axis=2)
    picture = cv2.resize(blocks, SIZE, interpolation=cv2.INTER_NEAREST)
    picture[120:640] = 112
    return picture


def write_video(path: Path, frames: Iterable[np.ndarray]) -> None:
    video = cv2.VideoWriter(str(path), cv2.VideoWriter.fourcc(*"VP80"), 30, SIZE)
    for frame in frames:
        video.write(frame)
    video.release()


def queue_frame() -> np.ndarray:
    frame, bus = street(), bus_picture(330, 218)
    for x in (60, 475, 890):
        for y in (140, 400):
            frame[y : y + 218, x : x + 330] = bus
    return frame


def passing_frames(times: int = 7) -> Iterator[np.ndarray]:
    road, width = street(), 400
    bus = bus_picture(width, 264)
    yield from [road] * 75  # results are not trusted in the first two seconds
    for _ in range(times):
        for i in range(math.ceil((SIZE[0] + width) * 30 / SPEED_PX) + 12):
            x = round(-width + i * SPEED_PX / 30)
            left, right = max(x, 0), min(x + width, SIZE[0])
            frame = road.copy()
            if right > left:
                frame[250:514, left:right] = bus[:, left - x : right - x]
            yield frame


def main() -> None:
    output = Path(sys.argv[1])
    output.mkdir(parents=True, exist_ok=True)
    queue = cv2.imencode(".jpg", queue_frame())[1].tobytes()
    (output / "queue.mjpeg").write_bytes(queue * 30)
    write_video(output / "speed.webm", passing_frames())
    frames = panned_jpegs(150)
    (output / "pan.mjpeg").write_bytes(b"".join(frames))
    (output / "still.mjpeg").write_bytes(frames[0] * 30)
    (output / "photo.jpg").write_bytes(frames[0])

    crossing = crossing_jpegs()
    (output / "cross.mjpeg").write_bytes(b"".join(crossing))
    write_video(
        output / "cross.webm",
        (cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR) for jpeg in crossing),
    )

    settings = get_settings()
    detector = VehicleDetector(settings.weights_path, settings.weights_sha256, "cpu", 640)
    image = cv2.imdecode(np.frombuffer(frames[0], np.uint8), cv2.IMREAD_COLOR)
    height, width = image.shape[:2]
    bus = max(detector.detect(image), key=lambda d: d.confidence)
    box = [
        value / size for value, size in zip(bus.box, (width, height, width, height), strict=True)
    ]
    expected = {"class": bus.vehicle_class, "box": box, "confidence": bus.confidence}
    (output / "expected.json").write_text(json.dumps(expected))
    print(expected)


if __name__ == "__main__":
    main()
