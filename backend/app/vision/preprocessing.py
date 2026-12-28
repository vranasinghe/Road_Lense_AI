"""Decode one untrusted image file. Live frames have their own stricter path, services/frames.py.

Resizing for the model is letterboxing (the aspect ratio is kept) and happens in the detector,
which also converts boxes back to pixels of the image returned here.
"""

from io import BytesIO

import cv2
import numpy as np
from PIL import Image, ImageOps

from app.vision.interface import Frame

FORMATS = {"image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WEBP"}
MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_IMAGE_SIDE = 4096
MIN_IMAGE_SIDE = 32
# 16-bit and floating-point modes are left out: converting them to 8 bits would distort them.
_MODES = {"1", "L", "LA", "P", "PA", "RGB", "RGBA", "CMYK", "YCbCr"}


class ImageError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def decode_image(data: bytes) -> Frame:
    """BGR pixels, turned upright as image viewers show them.

    Size and type come from the header, before any pixels are decoded.
    """
    if len(data) > MAX_IMAGE_BYTES:
        raise ImageError("image_too_large")
    try:
        image = Image.open(BytesIO(data), formats=list(FORMATS.values()))
    except Image.DecompressionBombError as error:
        raise ImageError("bad_dimensions") from error
    except Exception as error:  # any parser failure on untrusted bytes
        raise ImageError("unsupported_image") from error
    with image:
        if max(image.size) > MAX_IMAGE_SIDE or min(image.size) < MIN_IMAGE_SIDE:
            raise ImageError("bad_dimensions")
        # Many phones append a second picture, such as an HDR map, to a JPEG. Pillow calls that MPO
        # and opens the main picture first, so it is not an animation.
        animated = getattr(image, "is_animated", False) and image.format != "MPO"
        if image.mode not in _MODES or animated:
            raise ImageError("unsupported_image")
        try:
            image.load()  # fails on truncated files, which OpenCV would fill with grey
            ImageOps.exif_transpose(image, in_place=True)
            rgb = np.asarray(image if image.mode == "RGB" else image.convert("RGB"))
        except Exception as error:
            raise ImageError("bad_image") from error
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR).astype(np.uint8, copy=False)
