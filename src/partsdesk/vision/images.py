"""Bounded image decoding. Only JPEG and PNG are accepted."""
from __future__ import annotations

import io
import re
import warnings

import cv2
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_BYTES = 12 * 1024 * 1024
MAX_PIXELS = 25_000_000  # newer phones take 24.5 megapixels
MAX_SIDE_RATIO = 10
STRIP_ROWS = 512
MAX_PASSES = 32  # over the whole picture; a progressive JPEG has about ten
MAX_PARTS = 500  # a JPEG with a map of distances inside has up to 200
JPEG_QUALITY = 88  # of 100

# The byte after 0xFF names the next part of a JPEG. Zero and 0xD0 to 0xD7 belong to the pixels around them.
_MARK = re.compile(rb"\xff+([^\x00\xff\xd0-\xd7])")
_PASS, _END = 0xDA, 0xD9
_WITHOUT_LENGTH = frozenset({0x01, 0xC8, 0xD8, _END, *range(0xF0, 0xFE)})

# Pillow's warnings quote the photo. A visitor could fill the log of a public server with them.
warnings.filterwarnings("ignore", module="PIL")


class CaptureError(ValueError):
    """The capture cannot be read; the message is safe to show the operator."""


def image_type(data: bytes) -> str:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    raise CaptureError("Use a JPEG or PNG image.")


def _check_parts(jpeg: bytes) -> None:
    """Runs before the decoders. 42 bytes can ask for another pass over the whole picture, which takes 10 ms.

    Pillow reads the parts up to the first pass, and libjpeg those up to the end mark. A phone may add a video there.
    """
    at, parts, passes = 2, 0, 0
    while found := _MARK.search(jpeg, at):
        mark, at = found[1][0], found.end()
        if mark == _END and passes:
            return
        if mark not in _WITHOUT_LENGTH:
            at += max(int.from_bytes(jpeg[at:at + 2], "big"), 2)
        parts, passes = parts + 1, passes + (mark == _PASS)
        if parts > MAX_PARTS or passes > MAX_PASSES:
            raise CaptureError("This JPEG is stored in an unusual way. Take a new photo, or save it as a PNG.")


def _check_size(photo: Image.Image) -> None:
    """Runs before any pixels are loaded. Rows cost memory too: a strip one pixel wide can need over 1 GB."""
    if photo.width * photo.height > MAX_PIXELS:
        raise CaptureError("Use a JPEG or PNG under 25 megapixels.")
    if max(photo.size) > MAX_SIDE_RATIO * min(photo.size):
        raise CaptureError("This is a long strip. Use a normal photo.")


def _pixels(photo: Image.Image) -> np.ndarray:
    """Blue, green and red. Copied in strips, because each full copy of a large photo needs up to 100 MB."""
    pixels = np.empty((photo.height, photo.width, 3), np.uint8)
    for top in range(0, photo.height, STRIP_ROWS):
        strip = photo.crop((0, top, photo.width, min(top + STRIP_ROWS, photo.height)))
        pixels[top:top + STRIP_ROWS] = np.asarray(strip)[..., ::-1]
    return pixels


def decode_image(data: bytes) -> np.ndarray:
    """The photo the right way up, as OpenCV expects it."""
    if not data or len(data) > MAX_BYTES:
        raise CaptureError("Use a JPEG or PNG under 12 MB.")
    if image_type(data) == "jpeg":
        _check_parts(data)
    try:
        # A phone photo with a second picture inside, which Pillow calls MPO, is opened as a JPEG too.
        with Image.open(io.BytesIO(data), formats=("JPEG", "PNG")) as source:
            _check_size(source)
            ImageOps.exif_transpose(source, in_place=True)
            return _pixels(source if source.mode == "RGB" else source.convert("RGB"))
    except CaptureError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
        raise CaptureError("The image could not be read. Retake it as a JPEG or PNG.") from error


def resized(image: np.ndarray, scale: float) -> np.ndarray:
    method = cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC
    return cv2.resize(image, None, fx=scale, fy=scale, interpolation=method)


def as_jpeg(png: bytes) -> bytes:
    """One of our own pictures for the way to a browser. It is about a tenth of the size, and looks the same."""
    image = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)
    return cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])[1].tobytes()


def encode_png(image: np.ndarray) -> bytes:
    ok, buffer = cv2.imencode(".png", image)
    if not ok:
        raise CaptureError("Could not encode the evidence crop.")
    return buffer.tobytes()
