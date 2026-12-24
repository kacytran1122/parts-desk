"""The QR code of a training tag as a ruler: its printed width is known, so it gives the scale.

It assumes that the tag lies flat on the surface that the part stands on.
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from partsdesk.geometry.base import PartView, SizeUnavailable
from partsdesk.geometry.camera import CameraPose
from partsdesk.vision.images import resized
from partsdesk.vision.qr import LocatedTag

METHOD, WITH_CAMERA = "QR code as a ruler", ", with camera data"
# The outline of a part that is cut off came within 3.4 of the detector's pixels of the edge, on drawn photos. Whole
# parts, a hundredth of the photo away from the edge, stayed at least 6 away.
EDGE = 5 / 640  # of the photo's longer side, which has 640 of these pixels
MAX_TILT = 15  # degrees between gravity and the surface
CELL = 8  # pixels for each small square in our own drawing of the code
BORDER_CELLS = 2  # the white border that OpenCV's encoder adds
CLOSE_UP_MARGIN = 0.3  # of the code's size
CLOSE_UP_SCALE = 1.5  # the largest size of the code in the close-up, compared with our drawing
MIN_MATCH = 0.8  # 1 is a perfect match
MATCH_STEPS = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 60, 1e-6)
MATCH_BLUR = 5
FOCAL_LENGTHS = (0.4, 4.0)  # from very wide to strong zoom, as a share of the photo's longer side


def _drawn_code(payload: str) -> tuple[np.ndarray, np.ndarray]:
    """The code as it was printed, slightly soft like a photo, and its corners in that drawing."""
    code = cv2.QRCodeEncoder_create().encode(payload)
    drawing = cv2.resize(code, None, fx=CELL, fy=CELL, interpolation=cv2.INTER_NEAREST)
    low, high = BORDER_CELLS * CELL - 0.5, (len(code) - BORDER_CELLS) * CELL - 0.5
    return cv2.GaussianBlur(drawing, (0, 0), CELL / 3), np.float32([[low, low], [high, low], [high, high], [low, high]])


def sharp_corners(photo: np.ndarray, tag: LocatedTag) -> np.ndarray:
    """The corners of the code to a fraction of a pixel, found by laying our own drawing of it over the photo."""
    corners, (drawing, square) = np.float32(tag.corners), _drawn_code(tag.tag.payload)
    size = np.ptp(corners, axis=0).max()
    left, top = np.maximum(corners.min(axis=0) - CLOSE_UP_MARGIN * size, 0).astype(int)
    right, bottom = (corners.max(axis=0) + CLOSE_UP_MARGIN * size).astype(int)
    around = photo[top:bottom, left:right]
    close_up = resized(around, min(CLOSE_UP_SCALE * len(drawing) / size, 1))
    # OpenCV counts from the middle of the first pixel, and its edge is half a pixel before that.
    shrink, edge = np.float32(close_up.shape[1::-1]) / around.shape[1::-1], np.float32([left, top]) - 0.5
    place = cv2.getPerspectiveTransform(square, np.float32((corners - edge) * shrink - 0.5)).astype(np.float32)
    try:
        match, place = cv2.findTransformECC(drawing, cv2.cvtColor(close_up, cv2.COLOR_BGR2GRAY), place,
                                            cv2.MOTION_HOMOGRAPHY, MATCH_STEPS, None, MATCH_BLUR)
    except cv2.error:  # the two pictures do not match at all
        match = 0.0
    if match < MIN_MATCH:
        raise SizeUnavailable("The code on the tag is not sharp enough to measure with.")
    return np.float32((cv2.perspectiveTransform(square[None], place)[0] + 0.5) / shrink + edge)


def lens_from_code(corners: np.ndarray, width: int, height: int) -> np.ndarray | None:
    """The camera matrix that makes the distorted code square again, for an uncropped photo.

    None when the code is seen almost straight on, because then it is hardly distorted.
    """
    unit, middle = np.float32([[0, 0], [1, 0], [1, 1], [0, 1]]), np.float32([width / 2, height / 2])
    across, down = cv2.getPerspectiveTransform(unit, np.float32(corners) - middle).T[:2]
    # The sides of a square are at right angles and equally long. Each fact gives 1 / focal length squared.
    size = np.linalg.norm(across) * np.linalg.norm(down)
    known = np.array([across[:2] @ down[:2], across[:2] @ across[:2] - down[:2] @ down[:2]]) / size
    wanted = -np.array([across[2] * down[2], across[2] ** 2 - down[2] ** 2]) / size
    inverse_square = known @ wanted / max(known @ known, np.finfo(float).tiny)
    if inverse_square <= 0:
        return None
    focal, (shortest, longest) = inverse_square ** -0.5, np.array(FOCAL_LENGTHS) * max(width, height)
    if not shortest < focal < longest:
        return None
    return np.array([[focal, 0, width / 2], [0, focal, height / 2], [0, 0, 1]])


class SurfaceCamera:
    """Where a photo was taken from, in millimetres from the middle of the code. z points up from the surface."""

    def __init__(self, lens: np.ndarray, corners: np.ndarray, square: np.ndarray) -> None:
        points = np.column_stack([square, np.zeros(len(square))])
        _, turn, shift = cv2.solvePnP(points, corners, lens, None, flags=cv2.SOLVEPNP_IPPE_SQUARE)
        self._turn, self._shift = cv2.solvePnPRefineLM(points, corners, lens, None, turn, shift)
        self.lens = lens
        self.axes = cv2.Rodrigues(self._turn)[0].T  # its columns point right, down and forward in the photo
        self.position = -self.axes @ self._shift.ravel()

    def project(self, points: np.ndarray) -> np.ndarray:
        return cv2.projectPoints(points, self._turn, self._shift, self.lens, None)[0][:, 0]


@dataclass(frozen=True, eq=False)
class Ruler:
    """What the code on the tag tells about the surface and the camera."""

    method: str  # for a size that also depends on the camera
    code_width: float  # millimetres
    corners: np.ndarray  # of the code, in photo pixels
    to_surface: np.ndarray  # turns photo pixels into millimetres on the surface
    camera: SurfaceCamera | None  # None when the focal length is not known


def _reaches_the_edge(view: PartView) -> bool:
    height, width = view.photo.shape[:2]
    outline, margin = np.array(view.outline), EDGE * max(height, width)
    return bool(outline.min() < margin or (outline > np.array([width, height]) - margin).any())


def _to_surface(corners: np.ndarray, square: np.ndarray) -> np.ndarray:
    """Turns photo pixels into places on the surface. The third number is above zero below the horizon."""
    matrix = cv2.getPerspectiveTransform(corners, square)
    return matrix * np.sign(matrix[2] @ (*corners.mean(axis=0), 1))  # OpenCV takes the first pixel as the reference


def _check_gravity(known: CameraPose | None, camera: SurfaceCamera) -> None:
    """Both the camera data and the tag say which way is up in the photo."""
    if known is None or known.gravity is None:
        return
    up = -np.array(known.gravity) @ np.array(known.camera_to_world)[:3, :3]
    if up @ camera.axes[2] < np.cos(np.deg2rad(MAX_TILT)):
        raise SizeUnavailable("The direction of gravity in the camera data does not fit a tag that lies flat.")


def read_ruler(view: PartView) -> Ruler:
    if view.tag is None:
        raise SizeUnavailable("There is no readable tag beside the part to compare it with.")
    code_width = view.facts.qr_width_mm
    if code_width is None:
        raise SizeUnavailable("The printed width of the QR codes is not set on this server.")
    if _reaches_the_edge(view):
        raise SizeUnavailable("The part reaches the edge of the photo. Show all of it, with some space around it.")
    (height, width), known_lens, half = view.photo.shape[:2], view.known_lens(), code_width / 2
    corners = sharp_corners(view.photo, view.tag)
    square = np.float32([[-half, half], [half, half], [half, -half], [-half, -half]])
    lens = lens_from_code(corners, width, height) if known_lens is None else known_lens
    camera = None if lens is None else SurfaceCamera(lens, corners, square)
    if camera:
        _check_gravity(view.facts.camera, camera)
    return Ruler(METHOD if known_lens is None else METHOD + WITH_CAMERA, code_width, corners,
                 _to_surface(corners, square), camera)
