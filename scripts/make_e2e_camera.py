"""Write fake camera files for the browser tests. SYNTHETIC: built from one real photo (bus.jpg).

still.mjpeg  one repeated frame, with the bus position computed directly by the model
pan.mjpeg    the same scene with camera motion
cross.mjpeg  the bus drives across the picture in each direction, once per 12 s loop
cross.webm   one loop of the same, as a video file to upload
"""

import json
import sys
from pathlib import Path

import cv2
import numpy as np
from benchmark import crossing_jpegs, panned_jpegs

from app.core.config import get_settings
from app.vision.detector import VehicleDetector


def main() -> None:
    output = Path(sys.argv[1])
    output.mkdir(parents=True, exist_ok=True)
    frames = panned_jpegs(150)
    (output / "pan.mjpeg").write_bytes(b"".join(frames))
    (output / "still.mjpeg").write_bytes(frames[0] * 30)

    crossing = crossing_jpegs()
    (output / "cross.mjpeg").write_bytes(b"".join(crossing))
    first = cv2.imdecode(np.frombuffer(crossing[0], np.uint8), cv2.IMREAD_COLOR)
    size = first.shape[1], first.shape[0]
    video = cv2.VideoWriter(str(output / "cross.webm"), cv2.VideoWriter.fourcc(*"VP80"), 30, size)
    for jpeg in crossing:
        video.write(cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR))
    video.release()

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
