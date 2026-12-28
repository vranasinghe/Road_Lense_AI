"""Validate and decode untrusted live frames.

Wire format: uint32 sequence, float64 capture time in ms (both big-endian), then a JPEG.
"""

import struct
from dataclasses import dataclass
from io import BytesIO

import cv2
import numpy as np
from PIL import Image

from roadlens.vision.detector import Frame

HEADER = struct.Struct(">Id")
MAX_JPEG_BYTES = 512 * 1024
MAX_SIDE = 1280
MIN_SIDE = 64
MAX_CAPTURED_MS = 1e12  # about 30 years; keeps time arithmetic exact


class FrameError(Exception):
    """One unusable frame. The stream continues."""

    def __init__(self, sequence: int, code: str) -> None:
        super().__init__(code)
        self.sequence = sequence
        self.code = code


class ProtocolError(Exception):
    """The client broke the protocol. The connection must close."""

    def __init__(self, close_code: int, reason: str) -> None:
        super().__init__(reason)
        self.close_code = close_code
        self.reason = reason


@dataclass(frozen=True, slots=True)
class FramePacket:
    sequence: int
    captured_ms: float
    jpeg: bytes


def parse_packet(message: bytes) -> FramePacket:
    if len(message) > HEADER.size + MAX_JPEG_BYTES:
        raise ProtocolError(4413, "frame too large")
    if len(message) < HEADER.size:
        raise ProtocolError(4400, "frame header missing")
    sequence, captured_ms = HEADER.unpack_from(message)
    if not 0 <= captured_ms <= MAX_CAPTURED_MS:  # also rejects NaN
        raise FrameError(sequence, "bad_time")
    return FramePacket(sequence, captured_ms, message[HEADER.size :])


def decode_jpeg(packet: FramePacket) -> Frame:
    """Check size from the JPEG header before decoding, so a small file cannot expand hugely."""
    data = packet.jpeg
    # A missing end marker means a truncated file, which OpenCV would decode as partly grey.
    if not data.startswith(b"\xff\xd8") or not data.endswith(b"\xff\xd9"):
        raise FrameError(packet.sequence, "bad_image")
    try:
        with Image.open(BytesIO(data), formats=["JPEG"]) as header:
            width, height = header.size
    except Exception as error:  # any parser failure on untrusted bytes means a bad image
        raise FrameError(packet.sequence, "bad_image") from error
    if max(width, height) > MAX_SIDE or min(width, height) < MIN_SIDE:
        raise FrameError(packet.sequence, "bad_dimensions")
    try:
        image = cv2.imdecode(
            np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION
        )
    except cv2.error as error:
        raise FrameError(packet.sequence, "bad_image") from error
    if image is None or image.shape[:2] != (height, width):
        raise FrameError(packet.sequence, "bad_image")
    return image.astype(np.uint8, copy=False)
