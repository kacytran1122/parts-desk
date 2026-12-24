"""Measures a part against the QR code on the tag beside it. Needs nothing but OpenCV."""
from __future__ import annotations

from typing import NamedTuple

import cv2
import numpy as np

from partsdesk.geometry.base import PartView, Shape, SizeEstimate, SizeUnavailable, as_line, overlap
from partsdesk.geometry.ruler import METHOD, Ruler, read_ruler
from partsdesk.vision.qr import Point

MAX_REACH = 40  # code widths; anything that seems further away is close to the horizon
STEEPEST_VIEW = 65  # degrees above the surface; from higher up, a height can hardly be seen
WIDEST_ANGLE = 75  # degrees; half of what the part covers around the point below the camera
# With the real part model, drawn cubes, blocks and parts that lie on their side stayed below this. With a perfect
# outline a cube can pass, seen from a low angle, so the finding says "if the part is round".
MIN_FIT = 0.9
# Of the width. The upper face of a tall part has the same outline as a larger disc without any height, and the part
# model sometimes finds only that face. Drawn washers came out at 0.05, such faces at 0.02 or less.
MIN_HEIGHT = 0.025
RING_POINTS = 72


class _RoundPart(NamedTuple):
    center: np.ndarray
    radius: float
    height: float

    def rings(self) -> tuple[np.ndarray, np.ndarray]:
        """Its lower and its upper edge."""
        turn = np.linspace(0, 2 * np.pi, RING_POINTS, endpoint=False)
        ring = self.center + self.radius * np.column_stack([np.cos(turn), np.sin(turn)])
        lower, upper = (np.column_stack([ring, np.full(RING_POINTS, z)]) for z in (0, self.height))
        return lower, upper


def _on_the_surface(outline: tuple[Point, ...], to_surface: np.ndarray, code_width: float) -> np.ndarray:
    """The points of the surface that lie behind the outline, seen from the camera."""
    points = np.column_stack([np.array(outline), np.ones(len(outline))]) @ to_surface.T
    if points[:, 2].min() <= 0 or np.abs(points[:, :2] / points[:, 2:]).max() > MAX_REACH * code_width:
        raise SizeUnavailable("The photo was taken from too low. Hold the camera higher.")
    return points[:, :2] / points[:, 2:]


def _upright_round_part(covered: np.ndarray, camera: np.ndarray) -> _RoundPart | None:
    """The upright round part that hides this area of the surface from the camera.

    Seen from the point below the camera, the part covers an angle that depends on its radius and distance.
    The area starts at the part's near edge, and its upper edge hides the surface up to the far end.
    """
    away = covered - camera[:2]
    distance, middle = np.hypot(*away.T), away.mean(axis=0)
    if not middle.any():  # the camera is exactly above the part
        return None
    middle = middle / np.linalg.norm(middle)
    sideways = np.array([-middle[1], middle[0]])
    side = np.arctan2(away @ sideways, away @ middle)
    half_angle, direction = (side.max() - side.min()) / 2, (side.max() + side.min()) / 2
    if half_angle > np.deg2rad(WIDEST_ANGLE):
        return None
    to_center = distance.min() / (1 - np.sin(half_angle))
    if np.arctan2(camera[2], to_center) > np.deg2rad(STEEPEST_VIEW):
        return None
    radius = to_center * np.sin(half_angle)
    height = camera[2] * (1 - (to_center + radius) / distance.max())
    center = camera[:2] + to_center * (middle * np.cos(direction) + sideways * np.sin(direction))
    return _RoundPart(center, radius, max(height, 0.0))


def _round_size(view: PartView, covered: np.ndarray, ruler: Ruler) -> SizeEstimate | None:
    camera = ruler.camera
    part = _upright_round_part(covered, camera.position) if camera else None
    if camera is None or part is None or part.height < MIN_HEIGHT * 2 * part.radius:
        return None
    lower, upper = (camera.project(ring) for ring in part.rings())
    shape = cv2.convexHull(np.float32(np.vstack([lower, upper])))[:, 0]
    if overlap(shape, np.array(view.outline)) < MIN_FIT:
        return None
    return SizeEstimate(Shape.ROUND, 2 * part.radius, 2 * part.radius, part.height, ruler.method,
                        (as_line(lower), as_line(upper), as_line(ruler.corners)))


def _covered_size(covered: np.ndarray, ruler: Ruler) -> SizeEstimate:
    rectangle = cv2.minAreaRect(np.float32(covered))
    in_photo = cv2.perspectiveTransform(cv2.boxPoints(rectangle)[None], np.linalg.inv(ruler.to_surface))[0]
    length, width = sorted(rectangle[1], reverse=True)
    return SizeEstimate(Shape.COVERED, length, width, None, METHOD, (as_line(in_photo), as_line(ruler.corners)))


class QrScaleEstimator:
    def estimate(self, view: PartView) -> SizeEstimate:
        ruler = read_ruler(view)
        covered = _on_the_surface(view.outline, ruler.to_surface, ruler.code_width)
        return _round_size(view, covered, ruler) or _covered_size(covered, ruler)
