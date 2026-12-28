import struct

import pytest
from conftest import JPEG, make_jpeg, packet

from roadlens.sessions.frames import (
    MAX_JPEG_BYTES,
    FrameError,
    ProtocolError,
    decode_jpeg,
    parse_packet,
)
from roadlens.sessions.processor import normalise_box


def test_valid_frame_decodes_to_bgr():
    parsed = parse_packet(packet(7, 123.5))
    assert (parsed.sequence, parsed.captured_ms) == (7, 123.5)
    assert decode_jpeg(parsed).shape == (480, 640, 3)


@pytest.mark.parametrize(
    "jpeg",
    [
        b"",
        b"not an image",
        b"\x89PNG\r\n\x1a\n" + b"0" * 50,
        JPEG[: len(JPEG) // 2],  # truncated
        b"\xff\xd8" + b"\x00" * 100 + b"\xff\xd9",  # markers only
    ],
)
def test_bad_images_are_rejected(jpeg):
    with pytest.raises(FrameError) as caught:
        decode_jpeg(parse_packet(packet(3, jpeg=jpeg)))
    assert (caught.value.sequence, caught.value.code) == (3, "bad_image")


@pytest.mark.parametrize("size", [(1281, 100), (100, 1281), (63, 100)])
def test_bad_dimensions(size):
    with pytest.raises(FrameError, match="bad_dimensions"):
        decode_jpeg(parse_packet(packet(1, jpeg=make_jpeg(*size))))


@pytest.mark.parametrize(("side", "code"), [(5000, "bad_dimensions"), (60000, "bad_image")])
def test_declared_huge_image_is_rejected_before_decoding(monkeypatch, side, code):
    data = bytearray(JPEG)
    marker = data.index(b"\xff\xc0")
    data[marker + 5 : marker + 9] = struct.pack(">HH", side, side)
    monkeypatch.setattr("cv2.imdecode", lambda *_: pytest.fail("decoded an oversized image"))
    with pytest.raises(FrameError, match=code):
        decode_jpeg(parse_packet(packet(1, jpeg=bytes(data))))


@pytest.mark.parametrize("captured", [float("nan"), float("inf"), -1.0])
def test_bad_capture_time(captured):
    with pytest.raises(FrameError, match="bad_time"):
        parse_packet(packet(1, captured))


@pytest.mark.parametrize(("size", "code"), [(5, 4400), (13 + MAX_JPEG_BYTES, 4413)])
def test_bad_message_size_is_fatal(size, code):
    with pytest.raises(ProtocolError) as caught:
        parse_packet(b"\x00" * size)
    assert caught.value.close_code == code


def test_box_is_normalised_by_each_axis():
    assert normalise_box((64, 48, 320, 480), 640, 480) == (0.1, 0.1, 0.5, 1.0)


def test_box_is_clipped_to_the_frame():
    assert normalise_box((-10, -5, 700, 240), 640, 480) == (0, 0, 1, 0.5)


def test_box_outside_the_frame_is_dropped():
    assert normalise_box((-50, 10, -5, 40), 640, 480) is None
