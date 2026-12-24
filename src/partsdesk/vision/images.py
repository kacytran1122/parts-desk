"""Bounded image decoding. Only JPEG and PNG are accepted."""
from __future__ import annotations

import io

import cv2
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_BYTES = 12 * 1024 * 1024
MAX_PIXELS = 25_000_000  # newer phones take 24.5 megapixels
MAX_SIDE_RATIO = 10
STRIP_ROWS = 512


class CaptureError(ValueError):
    """The capture cannot be read; the message is safe to show the operator."""


def image_type(data: bytes) -> str:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    raise CaptureError("Use a JPEG or PNG image.")


def _check_size(photo: Image.Image) -> None:
    """Runs before any pixels are loaded. Rows cost memory too: a strip one pixel wide can need over 1 GB."""
    if photo.format not in {"JPEG", "PNG"} or photo.width * photo.height > MAX_PIXELS:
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
    image_type(data)
    try:
        with Image.open(io.BytesIO(data)) as source:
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


def encode_png(image: np.ndarray) -> bytes:
    ok, buffer = cv2.imencode(".png", image)
    if not ok:
        raise CaptureError("Could not encode the evidence crop.")
    return buffer.tobytes()
