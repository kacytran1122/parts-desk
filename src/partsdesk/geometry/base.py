"""What a size estimator gets and gives. A size is rough, in millimetres, and only shown to the inspector."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol

import cv2
import numpy as np

from partsdesk.geometry.camera import CameraPose
from partsdesk.vision.qr import LocatedTag, Point

SIZE_TOLERANCE = 2  # pixels, for a photo that was made smaller
COMPARE_EDGE = 400  # pixels, to compare two outlines


class SizeUnavailable(Exception):
    """This photo gives no size. The message is our own sentence and safe to show."""


class Shape(StrEnum):
    """What the numbers of an estimate describe."""

    ROUND = "round"  # an upright round part
    BOX = "box"  # a box around the part
    COVERED = "covered"  # the area that the part hides of the surface it lies on


@dataclass(frozen=True)
class PhotoFacts:
    """What is known about a photo besides its pixels."""

    camera: CameraPose | None = None
    qr_width_mm: float | None = None  # the printed code, without the white border


@dataclass(frozen=True)
class PartView:
    """One part in one photo. The outline is in photo pixels."""

    photo: np.ndarray = field(repr=False)
    outline: tuple[Point, ...]
    tag: LocatedTag | None
    facts: PhotoFacts

    def known_lens(self) -> np.ndarray | None:
        """The camera matrix for the photo at its present size, when its camera is known."""
        camera, (height, width) = self.facts.camera, self.photo.shape[:2]
        if camera is None:
            return None
        scale = width / camera.width
        if abs(camera.height * scale - height) > SIZE_TOLERANCE:
            raise SizeUnavailable("The camera data belongs to a photo with another shape.")
        return np.array([[camera.fx * scale, 0, camera.cx * scale], [0, camera.fy * scale, camera.cy * scale],
                         [0, 0, 1]])


@dataclass(frozen=True)
class SizeEstimate:
    """Millimetres. The drawing holds closed lines in photo pixels, so that a person can check the fit."""

    shape: Shape
    length: float
    width: float
    height: float | None  # None when the photo cannot show it
    method: str
    drawing: tuple[tuple[Point, ...], ...]

    def __post_init__(self) -> None:
        if not all(math.isfinite(edge) and edge >= 0 for edge in (self.length, self.width, self.height or 0)):
            raise ValueError("A size needs finite lengths.")


def overlap(first: np.ndarray, second: np.ndarray) -> float:
    """How well two outlines cover each other: the shared area as a part of the whole area."""
    both = np.vstack([first, second])
    low, scale = both.min(axis=0), COMPARE_EDGE / max(np.ptp(both, axis=0).max(), 1)
    areas = []
    for outline in (first, second):
        area = np.zeros((COMPARE_EDGE + 1, COMPARE_EDGE + 1), np.uint8)
        cv2.fillPoly(area, [np.int32(np.rint((outline - low) * scale))], 1)
        areas.append(area.astype(bool))
    return float((areas[0] & areas[1]).sum() / (areas[0] | areas[1]).sum())


def as_line(points: np.ndarray) -> tuple[Point, ...]:
    return tuple((float(x), float(y)) for x, y in points)


class SizeEstimator(Protocol):
    def estimate(self, view: PartView) -> SizeEstimate:
        """Raises SizeUnavailable when this photo gives no size."""
