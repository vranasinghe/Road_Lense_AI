"""Decoding of untrusted image files. SYNTHETIC images."""

from io import BytesIO

import numpy as np
import pytest
from PIL import Image

from app.vision import preprocessing
from app.vision.preprocessing import MAX_IMAGE_BYTES, ImageError, decode_image


def encode(image, kind="PNG", **options):
    out = BytesIO()
    image.save(out, kind, **options)
    return out.getvalue()


def picture(width=80, height=48):
    """Red at the top left, blue elsewhere."""
    pixels = np.zeros((height, width, 3), np.uint8)
    pixels[:, :, 2] = 255
    pixels[: height // 2, : width // 2] = (255, 0, 0)
    return Image.fromarray(pixels)


@pytest.mark.parametrize("kind", ["JPEG", "PNG", "WEBP"])
def test_supported_formats_become_bgr(kind):
    frame = decode_image(encode(picture(), kind))
    assert (frame.shape, frame.dtype) == ((48, 80, 3), np.uint8)
    assert frame[5, 5, 2] > 200 > 60 > frame[5, 5, 0]  # red is the last channel
    assert frame[40, 70, 0] > 200 > 60 > frame[40, 70, 2]


@pytest.mark.parametrize("mode", ["L", "P", "RGBA", "1"])
def test_other_eight_bit_modes_are_converted(mode):
    assert decode_image(encode(picture().convert(mode))).shape == (48, 80, 3)


@pytest.mark.parametrize("kind", ["JPEG", "PNG", "WEBP"])
def test_stored_rotation_is_applied(kind):
    exif = Image.Exif()
    exif[274] = 6  # shown turned a quarter clockwise
    frame = decode_image(encode(picture(), kind, exif=exif))
    assert frame.shape == (80, 48, 3)
    assert frame[5, 40, 2] > 200  # red is now at the top right


def test_phone_jpeg_with_a_second_picture_uses_the_first():
    data = encode(picture(), "MPO", save_all=True, append_images=[Image.new("RGB", (40, 24))])
    assert data.startswith(b"\xff\xd8")
    frame = decode_image(data)
    assert frame.shape == (48, 80, 3) and frame[5, 5, 2] > 200


@pytest.mark.parametrize("kind", ["JPEG", "PNG", "WEBP"])
def test_truncated_file(kind):
    noise = Image.fromarray(np.random.default_rng(0).integers(0, 255, (200, 200, 3), np.uint8))
    data = encode(noise, kind)
    with pytest.raises(ImageError) as caught:
        decode_image(data[: len(data) // 2])
    assert caught.value.code in {"bad_image", "unsupported_image"}


@pytest.mark.parametrize(
    "data",
    [b"", b"not an image", encode(picture(), "GIF"), encode(picture(), "BMP")],
    ids=["empty", "text", "gif", "bmp"],
)
def test_unsupported_files(data):
    with pytest.raises(ImageError, match="unsupported_image"):
        decode_image(data)


def test_sixteen_bit_and_animated_images_are_refused():
    deep = Image.fromarray(np.full((48, 80), 40_000, np.uint16))
    moving = encode(picture(), "WEBP", save_all=True, append_images=[picture().rotate(90)])
    for data in (encode(deep), moving):
        with pytest.raises(ImageError, match="unsupported_image"):
            decode_image(data)


@pytest.mark.parametrize("size", [(4097, 40), (40, 4097), (31, 100), (20_000, 20_000)])
def test_size_is_checked_before_decoding(size, monkeypatch):
    data = encode(Image.new("L", size))
    monkeypatch.setattr(
        "PIL.ImageFile.ImageFile.load", lambda *_: pytest.fail("decoded before checking")
    )
    with pytest.raises(ImageError, match="bad_dimensions"):
        decode_image(data)


def test_file_over_the_byte_limit():
    with pytest.raises(ImageError, match="image_too_large"):
        decode_image(b"\xff\xd8" + bytes(MAX_IMAGE_BYTES))


def test_extreme_shape_at_the_limit_is_accepted():
    assert decode_image(encode(Image.new("RGB", (4096, 32)))).shape == (32, 4096, 3)
    assert preprocessing.MAX_IMAGE_SIDE == 4096
