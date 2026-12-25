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
MAX_CODES = 8  # in one photo; a part with its tag shows one
MARKS_PER_CODE = 3  # the squares in the corners of a QR code
DECODE_MARGIN = 0.2  # of the code's size
SEARCH_EDGE = 3200  # a tag beside a part is small in the photo, so it is searched at a large size
# How far a code may lean and how uneven its squares may look. OpenCV's defaults miss tags seen from the side.
MAX_LEAN, MAX_UNEVENNESS = 0.4, 2.5

Point = tuple[float, float]


@dataclass(frozen=True, order=True)
class TagReading:
    part: str
    serial: str

    @property
    def payload(self) -> str:
        """The text inside the printed QR code."""
        return f"PD1|{self.part}|{self.serial}"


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


def _count_marks(photo: np.ndarray) -> int:
    """The square marks that OpenCV's reader will try to group into codes, found with its own settings."""
    mark = np.ones((5, 5), np.uint8)
    mark[1:4, 1:4] = 0
    settings = cv2.aruco.DetectorParameters()
    settings.minMarkerPerimeterRate = 0.02
    marks = cv2.aruco.Dictionary(cv2.aruco.Dictionary.getByteListFromBits(mark), 5, 4)
    return len(cv2.aruco.ArucoDetector(marks, settings).detectMarkers(photo)[0])


def _decode(reader: cv2.QRCodeDetectorAruco, photo: np.ndarray, corners: np.ndarray) -> str:
    """The text of one code. The reader copies the whole picture for each code, so it only gets a small part."""
    margin = DECODE_MARGIN * np.ptp(corners, axis=0).max()
    left, top = np.maximum(corners.min(axis=0) - margin, 0).astype(int)
    right, bottom = (corners.max(axis=0) + margin).astype(int)
    return reader.decode(photo[top:bottom, left:right].copy(), np.float32(corners - (left, top))[None])[0]


def find_tags(photo: np.ndarray) -> CodesInPhoto:
    """Every training tag in a photo of something else. Codes with any other text are ignored."""
    longest = max(photo.shape[:2])
    result = _search(photo, SEARCH_EDGE / longest)
    if not result.tags and not result.unread and longest < SEARCH_EDGE:
        # Upsampling can hide the small alignment marks in an oblique view.
        return _search(photo, 1.0)
    return result


def _search(photo: np.ndarray, scale: float) -> CodesInPhoto:
    reader = _side_view_detector()
    grey = cv2.cvtColor(photo if scale == 1 else resized(photo, scale), cv2.COLOR_BGR2GRAY)
    if _count_marks(grey) > MARKS_PER_CODE * MAX_CODES:
        # This comes first, because the time to group marks into codes grows very fast with their number.
        raise CaptureError("The photo shows too many codes. Show one part with its own tag.")
    found, corners = reader.detectMulti(grey)
    codes = [(_decode(reader, grey, points), _points(points / scale)) for points in corners] if found else []
    matches = [(re.fullmatch(QR_PAYLOAD, text), points) for text, points in codes]
    return CodesInPhoto(tuple(LocatedTag(TagReading(match[1], match[2]), points) for match, points in matches if match),
                        tuple(points for text, points in codes if not text))
