"""Decode the training tag QR. Identifiers stay strings so leading zeros survive."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import NamedTuple

import cv2
import numpy as np

from partsdesk.vision.images import CaptureError, decode_image, resized
from partsdesk.vision.template import QR_PAYLOAD, TAG_PAGE, TAG_QR, Box

MAX_DECODE_EDGE = 1800
MIN_QR_EDGE = 60
SEARCH_EDGE = 3200  # a tag beside a part is small in the photo, so it is searched at a large size
# How far a code may lean and how uneven its squares may look. OpenCV's defaults miss tags seen from the side.
MAX_LEAN, MAX_UNEVENNESS = 0.4, 2.5

Point = tuple[float, float]


@dataclass(frozen=True, order=True)
class TagReading:
    part: str
    serial: str


@dataclass(frozen=True)
class LocatedTag:
    """A training tag seen in a larger photo. Points are photo pixels, clockwise from the tag's own top left."""

    tag: TagReading
    corners: tuple[Point, ...]  # of the QR code

    @property
    def outline(self) -> tuple[Point, ...]:
        """The four corners of the whole printed tag."""
        place = cv2.getPerspectiveTransform(_rectangle(TAG_QR), np.float32(self.corners))
        return _points(cv2.perspectiveTransform(_rectangle((0, 0, *TAG_PAGE))[None], place)[0])


class CodesInPhoto(NamedTuple):
    tags: tuple[LocatedTag, ...]
    unread: tuple[tuple[Point, ...], ...]  # corners of codes that were seen but could not be read


def _rectangle(box: Box) -> np.ndarray:
    x1, y1, x2, y2 = box
    return np.float32([[x1, y1], [x2, y1], [x2, y2], [x1, y2]])


def _points(values: np.ndarray) -> tuple[Point, ...]:
    return tuple((float(x), float(y)) for x, y in values)


def _downscale(image: np.ndarray) -> np.ndarray:
    longest = max(image.shape[:2])
    if longest <= MAX_DECODE_EDGE:
        return image
    scale = MAX_DECODE_EDGE / longest
    return cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)


def read_tag(data: bytes) -> TagReading:
    image = _downscale(decode_image(data))
    text, points, _ = cv2.QRCodeDetector().detectAndDecode(image)
    match = re.fullmatch(QR_PAYLOAD, text or "")
    if not match or points is None:
        raise CaptureError("No readable training QR. Show the full code, closer to the camera.")
    corners = points[0]
    if min(np.linalg.norm(corners - np.roll(corners, 1, axis=0), axis=1)) < MIN_QR_EDGE:
        raise CaptureError("The QR code is too small in frame. Move closer.")
    return TagReading(part=match[1], serial=match[2])


def _side_view_detector() -> cv2.QRCodeDetectorAruco:
    settings = cv2.QRCodeDetectorAruco_Params()
    settings.maxRotation, settings.maxModuleSizeMismatch = MAX_LEAN, MAX_UNEVENNESS
    return cv2.QRCodeDetectorAruco(settings)


def find_tags(photo: np.ndarray) -> CodesInPhoto:
    """Every training tag in a photo of something else. Codes with any other text are ignored."""
    scale = SEARCH_EDGE / max(photo.shape[:2])
    found, texts, corners, _ = _side_view_detector().detectAndDecodeMulti(resized(photo, scale))
    codes = [(text, _points(points / scale)) for text, points in zip(texts, corners, strict=True)] if found else []
    matches = [(re.fullmatch(QR_PAYLOAD, text), points) for text, points in codes]
    return CodesInPhoto(tuple(LocatedTag(TagReading(match[1], match[2]), points) for match, points in matches if match),
                        tuple(points for text, points in codes if not text))
