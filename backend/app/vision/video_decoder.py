"""Decode one uploaded video in a process of its own: python -m app.vision.video_decoder.

The file is untrusted and OpenCV's decoder is native code. Here it can crash, hang or run out of
memory without touching live sessions, and the parent can stop it at any moment.

Output: one JSON line describing the video, or {"error": code}. Then for each kept frame a HEADER
and its BGR pixels, in presentation order, and finally a HEADER with a code other than FRAME.
"""

import json
import math
import os
import struct
import sys
from collections.abc import Iterator

# Only these containers and local files, whatever the content claims to be. FFmpeg would otherwise
# also open playlists, which can point at other files or addresses. Read when a file is opened.
os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = (
    "protocol_whitelist;file|format_whitelist;mov,matroska|enable_drefs;0"
)

import cv2

HEADER = struct.Struct(">BdI")  # code, video time in ms, frames decoded so far
FRAME, END, TOO_LONG, DAMAGED = range(4)

CODECS = {
    b"h264",
    b"avc1",
    b"hevc",
    b"hvc1",
    b"hev1",
    b"VP80",
    b"vp08",
    b"VP90",
    b"vp09",
    b"AV01",
    b"av01",
}
MIN_SIDE, MAX_SIDE, MAX_SHORT_SIDE = 64, 1920, 1088  # 1080p is often stored as 1088 lines
ANALYSED_SIDE = 1280  # the same as live video, and as the accuracy measurements
MAX_DURATION_MS = 5 * 60 * 1000
MAX_DECODED = 5 * 60 * 240  # stops files whose timestamps barely move
THREADS = 2
MAX_MEMORY = 1536 * 1024 * 1024  # address space, of which far less is really used


class FrameSampler:
    """Keep at most max_fps frames per second of video, evenly spread. Slower videos keep all."""

    def __init__(self, max_fps: float) -> None:
        self._interval = 1000 / max_fps
        self._due = -math.inf

    def keep(self, time_ms: float) -> bool:
        if time_ms < self._due - 1:  # WebM rounds times to whole milliseconds
            return False
        following = self._due + self._interval
        self._due = following if following > time_ms else time_ms + self._interval
        return True


def describe(capture: cv2.VideoCapture) -> dict[str, float | str | None]:
    """Checked before any frame is decoded, so a huge picture is never allocated."""
    if not capture.isOpened():
        return {"error": "bad_video"}
    codec = (int(capture.get(cv2.CAP_PROP_FOURCC)) & 0xFFFFFFFF).to_bytes(4, "little")
    if codec not in CODECS:
        return {"error": "unsupported_video"}
    width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
    short, long = sorted((width, height))
    if short < MIN_SIDE or short > MAX_SHORT_SIDE or long > MAX_SIDE:
        return {"error": "bad_video_dimensions"}
    fps, count = capture.get(cv2.CAP_PROP_FPS), capture.get(cv2.CAP_PROP_FRAME_COUNT)
    # An estimate from the file's own claims. Browser recordings often have none.
    known = 0 < fps < 1000 and 0 < count < 1e7
    duration = count / fps * 1000 if known else None
    if duration is not None and duration > MAX_DURATION_MS * 1.02:
        return {"error": "video_too_long"}
    scale = min(1, ANALYSED_SIDE / long)
    return {
        "width": width,
        "height": height,
        "analysed_width": round(width * scale),
        "analysed_height": round(height * scale),
        "source_fps": round(fps, 3) if 0 < fps < 1000 else None,
        "duration_ms": None if duration is None else round(duration),
    }


def frames(
    capture: cv2.VideoCapture, size: tuple[int, int], analysed: tuple[int, int], max_fps: float
) -> Iterator[tuple[int, float, int, bytes | memoryview]]:
    sampler = FrameSampler(max_fps)
    last, decoded = -1.0, 0
    while capture.grab():
        decoded += 1
        time_ms = capture.get(cv2.CAP_PROP_POS_MSEC)
        if time_ms > MAX_DURATION_MS * 1.02 or decoded > MAX_DECODED:
            yield TOO_LONG, last, decoded, b""
            return
        # Repeated or missing times cannot be placed on the clock that counting depends on.
        if not math.isfinite(time_ms) or time_ms <= last or not sampler.keep(time_ms):
            continue
        ok, image = capture.retrieve()
        if not ok or image.shape != (size[1], size[0], 3):
            yield DAMAGED, last, decoded, b""
            return
        if analysed != size:
            image = cv2.resize(image, analysed, interpolation=cv2.INTER_AREA)
        last = time_ms
        yield FRAME, time_ms, decoded, image.data
    yield (END if last >= 0 else DAMAGED), last, decoded, b""


def confine() -> None:
    """On Linux, bound this process, and make it the first to go if memory runs out."""
    if sys.platform == "linux":
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (MAX_MEMORY, MAX_MEMORY))
        with open("/proc/self/oom_score_adj", "w") as score:
            score.write("1000")


def main() -> None:
    confine()
    path, max_fps = sys.argv[1], float(sys.argv[2])
    output = sys.stdout.buffer
    capture = cv2.VideoCapture(path, cv2.CAP_FFMPEG, [cv2.CAP_PROP_N_THREADS, THREADS])
    info = describe(capture)
    output.write(json.dumps(info).encode() + b"\n")
    output.flush()
    if "error" in info:
        return
    size = int(info["width"] or 0), int(info["height"] or 0)
    analysed = int(info["analysed_width"] or 0), int(info["analysed_height"] or 0)
    for code, time_ms, decoded, pixels in frames(capture, size, analysed, max_fps):
        output.write(HEADER.pack(code, time_ms, decoded))
        output.write(pixels)
        output.flush()


if __name__ == "__main__":
    main()
