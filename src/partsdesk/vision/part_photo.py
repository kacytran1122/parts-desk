"""Reads a photo of the part itself: the part, its data plate, and the training tag beside it."""
from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from typing import NamedTuple

import cv2
import numpy as np

from partsdesk.agents.visual import Review
from partsdesk.geometry.base import PartView, PhotoFacts, SizeEstimate, SizeEstimator, SizeUnavailable
from partsdesk.vision.detector import Detection, PartDetector
from partsdesk.vision.foreground import Foreground
from partsdesk.vision.images import decode_image, encode_png, resized
from partsdesk.vision.prompts import PLATE_NAMES
from partsdesk.vision.qr import LocatedTag, Point, find_tags
from partsdesk.vision.reference import Reference
from partsdesk.vision.template import TAG_PAGE, Box

MAX_CROP_EDGE = 1000
CROP_MARGIN = 0.06  # of the object's longer side
COMPARE_EDGE = 640  # outlines are compared at this size
MOSTLY = 0.5
MAX_TAGS_SHOWN = 4
LINE, LINE_EDGE = ((0, 215, 255), 2), ((30, 30, 30), 5)  # yellow on dark, to be seen on any part


@dataclass(frozen=True)
class SeenObject:
    """Something the detector recognized. The outline is in photo pixels, and drawn around the part on its picture."""

    name: str
    score: float | None
    outline: tuple[Point, ...]
    crop_png: bytes
    foreground: bool = False
    reference: Reference | None = None
    review: Review | None = None


@dataclass(frozen=True)
class SizeCheck:
    """A rough size with a picture of how it fits the part, or the reason why there is none."""

    estimate: SizeEstimate | None = None
    picture_png: bytes | None = None
    problem: str = ""


@dataclass(frozen=True)
class PartReading:
    part: SeenObject | None  # the one nearest to the tag, or the largest one
    other_parts: int
    plate: SeenObject | None
    tags: tuple[LocatedTag, ...]  # one of each different tag, in a fixed order
    tag_png: bytes | None  # the same tags, straightened, one below the other
    unread_codes: int
    unread_png: bytes | None  # the first of them
    size: SizeCheck | None = None  # None when there was nothing to measure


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

    def nearest_first(self, items: Iterable[Detection], tags: Iterable[LocatedTag]) -> tuple[Detection, ...]:
        """The tag lies beside its part, so it shows which object is meant."""
        elsewhere = ~np.logical_or.reduce([self._area(tag.outline) for tag in tags])
        distance = cv2.distanceTransform(elsewhere.astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
        return tuple(sorted(items, key=lambda item: distance[self._area(item.outline)].min()))

    def largest_first(self, items: Iterable[Detection]) -> tuple[Detection, ...]:
        return tuple(sorted(items, key=lambda item: self._area(item.outline).sum(), reverse=True))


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


class _CloseUp(NamedTuple):
    picture: np.ndarray
    scale: float
    corner: tuple[int, int]


def _close_up(photo: np.ndarray, box: Box) -> _CloseUp:
    height, width = photo.shape[:2]
    x1, y1, x2, y2 = box
    margin = round(CROP_MARGIN * max(x2 - x1, y2 - y1)) + 1
    left, top = max(x1 - margin, 0), max(y1 - margin, 0)
    crop = photo[top:min(y2 + margin, height), left:min(x2 + margin, width)]
    scale = min(MAX_CROP_EDGE / max(crop.shape[:2]), 1)
    return _CloseUp(resized(crop, scale), scale, (left, top))


def _crop(photo: np.ndarray, box: Box) -> bytes:
    return encode_png(_close_up(photo, box).picture)


def _drawn_on(photo: np.ndarray, outline: tuple[Point, ...], lines: tuple[tuple[Point, ...], ...]) -> bytes:
    """The part and these lines around it, so that a person can see how well they fit."""
    limits, points = photo.shape[1::-1], np.vstack([outline, *lines])
    (x1, y1), (x2, y2) = (np.clip(corner, 0, limits).astype(int).tolist()
                          for corner in (points.min(axis=0), points.max(axis=0)))
    view = _close_up(photo, (x1, y1, x2, y2))
    picture = view.picture.copy()
    for color, thickness in (LINE_EDGE, LINE):
        cv2.polylines(picture, [np.int32(np.rint((np.array(line) - view.corner) * view.scale)) for line in lines], True,
                      color, thickness, cv2.LINE_AA)
    return encode_png(picture)


def _first(items: Iterable[Detection], picture_of: Callable[[Detection], bytes]) -> SeenObject | None:
    best = next(iter(items), None)
    return SeenObject(best.name, best.score, best.outline, picture_of(best)) if best else None


def _unread(photo: np.ndarray, codes: tuple[tuple[Point, ...], ...]) -> bytes | None:
    if not codes:
        return None
    (x1, y1), (x2, y2) = np.min(codes[0], axis=0).astype(int).tolist(), np.max(codes[0], axis=0).astype(int).tolist()
    return _crop(photo, (x1, y1, x2, y2))


def _area(tag: LocatedTag) -> float:
    return cv2.contourArea(np.float32(tag.corners))


def _one_of_each(tags: tuple[LocatedTag, ...]) -> tuple[LocatedTag, ...]:
    """The largest picture of each different tag."""
    largest = {item.tag: item for item in sorted(tags, key=_area)}
    return tuple(largest[tag] for tag in sorted(largest))


def _straightened(photo: np.ndarray, tags: tuple[LocatedTag, ...]) -> bytes | None:
    if not tags:
        return None
    width, height = TAG_PAGE
    page = np.float32([[0, 0], [width, 0], [width, height], [0, height]])
    return encode_png(np.vstack([
        cv2.warpPerspective(photo, cv2.getPerspectiveTransform(np.float32(tag.outline), page), TAG_PAGE)
        for tag in tags[:MAX_TAGS_SHOWN]]))


def _keep_shape(part: SeenObject | Detection | None, family: str | None,
                outline: tuple[Point, ...], canvas: _Canvas) -> bool:
    """Keep a strong geometric hint when both models agree and CLIP abstains."""
    return (not family and part is not None and part.score is not None and part.score >= 0.75
            and canvas.share(part.outline, outline) > 0.85 and canvas.share(outline, part.outline) > 0.85)


def _assembly(part: SeenObject | Detection | None, outline: tuple[Point, ...], canvas: _Canvas) -> tuple[Point, ...]:
    """Saliency can stop at a hub. Prefer a containing object when the masks agree on the core.

    Require near-total containment and bound the extra area to avoid switching to a broad background.
    """
    if part and canvas.share(outline, part.outline) > 0.95 and 1 / 3 < canvas.share(part.outline, outline) < 0.9:
        return part.outline
    return outline


class PartPhotoReader:
    def __init__(self, detector: PartDetector, estimator: SizeEstimator | None = None,
                 foreground: Foreground | None = None) -> None:
        self._foreground = foreground
        self._detector, self._estimator = detector, estimator

    def __call__(self, data: bytes, facts: PhotoFacts = PhotoFacts()) -> PartReading:
        photo = decode_image(data)
        codes, seen, canvas = find_tags(photo), self._detector.detect(photo), _Canvas(photo)

        def without_tags(items: tuple[Detection, ...]) -> list[Detection]:
            return [item for item in items if not any(_is_the_tag(item, tag, canvas) for tag in codes.tags)]

        parts, tags = _distinct(without_tags(seen.parts), canvas), _one_of_each(codes.tags)
        ordered = canvas.nearest_first(parts, tags) if tags else canvas.largest_first(parts)
        candidate = next(iter(ordered), None)
        part = None
        review = None
        result = None
        if self._foreground and not tags and not codes.unread:
            result = self._foreground.find(photo)
            if result is not None:
                edge, family, (vector, tokens) = result
                if self._foreground.index:
                    detail = self._foreground.detail(photo, edge)
                    review = self._foreground.index.review(vector, self._foreground.embed(detail), tokens)
                outline = tuple(map(tuple, edge.tolist()))
                # Require independent evidence of a part. Saliency alone also outlines people and paper.
                supported = family or (review and review.family) or any(
                    max(canvas.share(item.outline, outline), canvas.share(outline, item.outline)) > MOSTLY
                    for item in parts)
                if supported and not _keep_shape(candidate, family, outline, canvas):
                    if family not in {"rotor", "test specimen"}:
                        outline = _assembly(candidate, outline, canvas)
                    part = SeenObject(family or "unclassified object", None, outline,
                                      _drawn_on(photo, outline, (outline,)), True)
                    parts = tuple(item for item in parts if canvas.share(item.outline, outline) <= MOSTLY)
                    parts = (part, *parts)
        if part is None:
            part = _first(ordered, lambda item: _drawn_on(photo, item.outline, (item.outline,)))
            if (part and result is None and not tags and not codes.unread
                    and self._foreground and self._foreground.index):
                # A detector box is enough for a second view when saliency has no usable edge.
                detail = self._foreground.detail(photo, np.array(part.outline))
                vector, tokens = self._foreground.encode(photo)
                review = self._foreground.index.review(vector, self._foreground.embed(detail), tokens)
        if part and review:
            part = replace(part, review=review)
        plate = _first(without_tags(seen.plates), lambda item: _crop(photo, item.box))
        return PartReading(part, max(len(parts) - 1, 0), plate, tags,
                           _straightened(photo, tags), len(codes.unread), _unread(photo, codes.unread),
                           self._size(photo, part, codes.tags, facts, canvas))

    def _size(self, photo: np.ndarray, part: SeenObject | None, tags: tuple[LocatedTag, ...], facts: PhotoFacts,
              canvas: _Canvas) -> SizeCheck | None:
        if part is None or self._estimator is None:
            return None
        # A tag that lies on the part is higher than the surface around it, so it is no ruler.
        beside = [tag for tag in tags if canvas.share(tag.outline, part.outline) <= MOSTLY]
        try:
            size = self._estimator.estimate(PartView(photo, part.outline, max(beside, key=_area, default=None), facts))
        except SizeUnavailable as problem:
            return SizeCheck(problem=str(problem))
        return SizeCheck(size, _drawn_on(photo, part.outline, size.drawing))
