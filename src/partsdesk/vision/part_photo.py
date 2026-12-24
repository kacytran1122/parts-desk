"""Reads a photo of the part itself: the part, its data plate, and the training tag beside it."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

import cv2
import numpy as np

from partsdesk.vision.detector import Detection, PartDetector
from partsdesk.vision.images import decode_image, encode_png
from partsdesk.vision.prompts import PLATE_NAMES
from partsdesk.vision.qr import LocatedTag, Point, find_tags
from partsdesk.vision.template import TAG_PAGE

MAX_CROP_EDGE = 1000
CROP_MARGIN = 0.06  # of the object's longer side
COMPARE_EDGE = 640  # outlines are compared at this size
MOSTLY = 0.5
MAX_TAGS_SHOWN = 4


@dataclass(frozen=True)
class SeenObject:
    """Something the detector recognized. The outline is in photo pixels."""

    name: str
    score: float
    outline: tuple[Point, ...]
    crop_png: bytes


@dataclass(frozen=True)
class PartReading:
    part: SeenObject | None  # the clearest one
    other_parts: int
    plate: SeenObject | None
    tags: tuple[LocatedTag, ...]
    tag_png: bytes | None


class _Canvas:
    """Compares areas of one photo at a reduced size."""

    def __init__(self, photo: np.ndarray) -> None:
        height, width = photo.shape[:2]
        self._scale = COMPARE_EDGE / max(height, width)
        self._size = round(height * self._scale) + 1, round(width * self._scale) + 1

    def _area(self, outline: Iterable[Point]) -> np.ndarray:
        area = np.zeros(self._size, np.uint8)
        cv2.fillPoly(area, [np.int32(np.rint(np.array(list(outline)) * self._scale))], 1)
        return area.astype(bool)

    def share(self, outline: Iterable[Point], other: Iterable[Point]) -> float:
        """How much of the first area lies on the second one."""
        first, second = self._area(outline), self._area(other)
        return float((first & second).sum() / max(first.sum(), 1))


def _is_the_tag(item: Detection, tag: LocatedTag, canvas: _Canvas) -> bool:
    """The detector takes the paper tag for a plate, and sometimes its QR code for a part.

    A small part may lie on its tag, and a tag may lie on a large part. Both are still parts.
    """
    if canvas.share(item.outline, tag.corners) > MOSTLY:
        return True
    on_the_paper = canvas.share(item.outline, tag.outline) > MOSTLY
    return on_the_paper and (item.name in PLATE_NAMES or canvas.share(tag.outline, item.outline) > MOSTLY)


def _distinct(parts: Iterable[Detection], canvas: _Canvas) -> tuple[Detection, ...]:
    """One entry for each part, clearest first. A rim inside a whole bushing is the same part."""
    kept: list[Detection] = []
    for item in parts:
        if not any(max(canvas.share(item.outline, other.outline), canvas.share(other.outline, item.outline)) > MOSTLY
                   for other in kept):
            kept.append(item)
    return tuple(kept)


def _bounded(image: np.ndarray) -> np.ndarray:
    scale = MAX_CROP_EDGE / max(image.shape[:2])
    return image if scale >= 1 else cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)


def _cut_out(photo: np.ndarray, item: Detection) -> SeenObject:
    height, width = photo.shape[:2]
    x1, y1, x2, y2 = item.box
    margin = round(CROP_MARGIN * max(x2 - x1, y2 - y1)) + 1
    crop = photo[max(y1 - margin, 0):min(y2 + margin, height), max(x1 - margin, 0):min(x2 + margin, width)]
    return SeenObject(item.name, item.score, item.outline, encode_png(_bounded(crop)))


def _straightened(photo: np.ndarray, tags: tuple[LocatedTag, ...]) -> bytes | None:
    """Every tag as if seen from straight above, one below the other."""
    if not tags:
        return None
    width, height = TAG_PAGE
    page = np.float32([[0, 0], [width, 0], [width, height], [0, height]])
    return encode_png(np.vstack([
        cv2.warpPerspective(photo, cv2.getPerspectiveTransform(np.float32(tag.outline), page), TAG_PAGE)
        for tag in tags[:MAX_TAGS_SHOWN]]))


class PartPhotoReader:
    def __init__(self, detector: PartDetector) -> None:
        self._detector = detector

    def __call__(self, data: bytes) -> PartReading:
        photo = decode_image(data)
        tags, seen, canvas = find_tags(photo), self._detector.detect(photo), _Canvas(photo)

        def without_tags(items: tuple[Detection, ...]) -> list[Detection]:
            return [item for item in items if not any(_is_the_tag(item, tag, canvas) for tag in tags)]

        parts, plates = _distinct(without_tags(seen.parts), canvas), without_tags(seen.plates)
        return PartReading(_cut_out(photo, parts[0]) if parts else None, max(len(parts) - 1, 0),
                           _cut_out(photo, plates[0]) if plates else None, tags, _straightened(photo, tags))
