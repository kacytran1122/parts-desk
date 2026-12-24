"""Draws fictional part photos: a steel bushing on a bench, beside its training tag and a data plate.

Every size and the camera are known exactly, so the same drawings test the size estimates.
World units are millimetres: x to the right, y away from the camera, z up from the bench.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace

import cv2
import numpy as np

from partsdesk.vision.template import TAG_PAGE, TAG_QR

BENCH = (150, 140, 130)  # blue, green, red
STEEL = np.float32([1.0, 0.985, 0.965])
LAMP = np.array([-0.52, -0.38, 0.765])  # the direction towards the light
MM_PER_M = 1000
QR_WIDTH = 35.0  # of the printed code, as an inspector would measure it with a ruler


@dataclass(frozen=True)
class Bushing:
    """An upright hollow cylinder."""

    x: float
    y: float
    outer: float
    inner: float
    height: float

    def rims(self) -> np.ndarray:
        """Points on the lower and upper outside edge. Together they give the outline from any side."""
        turn = np.linspace(0, 2 * np.pi, 180, endpoint=False)
        ring = np.column_stack([self.x + self.outer * np.cos(turn), self.y + self.outer * np.sin(turn)])
        return np.vstack([np.column_stack([ring, np.full(len(ring), z)]) for z in (0, self.height)])


@dataclass(frozen=True)
class Sheet:
    """A flat picture on the bench, such as a tag or a plate. `turn` is in degrees."""

    picture: np.ndarray = field(repr=False)
    x: float
    y: float
    width: float
    turn: float = 0

    def corners(self) -> np.ndarray:
        """Top left, top right, bottom right and bottom left on the bench."""
        half_width = self.width / 2
        half_height = half_width * self.picture.shape[0] / self.picture.shape[1]
        angle = np.deg2rad(self.turn)
        across, up = np.array([np.cos(angle), np.sin(angle)]), np.array([-np.sin(angle), np.cos(angle)])
        return np.array([(self.x, self.y) + sx * half_width * across + sy * half_height * up
                         for sx, sy in ((-1, 1), (1, 1), (1, -1), (-1, -1))])


@dataclass(frozen=True)
class Camera:
    """A pinhole camera at `position` that looks at `target` on the bench."""

    position: tuple[float, float, float]
    target: tuple[float, float, float] = (0, 0, 0)
    width: int = 1600
    height: int = 1200
    focal: float = 1500

    def axes(self) -> np.ndarray:
        """Camera x, y and z axes in the world, as columns: right, down, forward."""
        forward = np.subtract(self.target, self.position, dtype=float)
        forward /= np.linalg.norm(forward)
        right = np.cross(forward, (0, 0, 1) if abs(forward[2]) < 0.999 else (0, 1, 0))
        right /= np.linalg.norm(right)
        return np.column_stack([right, np.cross(forward, right), forward])

    def project(self, points: np.ndarray) -> np.ndarray:
        """World points to photo pixels."""
        seen = (np.atleast_2d(points) - self.position) @ self.axes()
        return seen[:, :2] / seen[:, 2:] * self.focal + (self.width / 2, self.height / 2)

    def pose(self) -> dict:
        """The camera as the upload form's JSON: pixels, and metres for the position."""
        matrix = np.eye(4)
        matrix[:3, :3], matrix[:3, 3] = self.axes(), np.divide(self.position, MM_PER_M)
        return {"width": self.width, "height": self.height, "fx": self.focal, "fy": self.focal,
                "cx": self.width / 2, "cy": self.height / 2, "camera_to_world": matrix.tolist(),
                "gravity": [0.0, 0.0, -1.0]}


@dataclass(frozen=True)
class Scene:
    camera: Camera
    bushing: Bushing | None
    sheets: tuple[Sheet, ...] = ()

    def seen_from(self, *position: float) -> Scene:
        return replace(self, camera=replace(self.camera, position=position))

    def draw(self, smooth: int = 1) -> np.ndarray:
        """The photo as OpenCV sees it. `smooth` draws at a larger size first, for clean edges."""
        large = replace(self.camera, width=self.camera.width * smooth, height=self.camera.height * smooth,
                        focal=self.camera.focal * smooth)
        photo = _bench(large, self.sheets, self.bushing)
        if self.bushing:
            photo = _add_bushing(photo, large, self.bushing)
        if smooth > 1:
            photo = cv2.resize(photo, (self.camera.width, self.camera.height), interpolation=cv2.INTER_AREA)
        return np.clip(photo, 0, 255).astype(np.uint8)


def paper_tag(picture: np.ndarray, x: float, y: float, turn: float = 0) -> Sheet:
    """A printed training tag whose QR code is QR_WIDTH wide."""
    return Sheet(picture, x, y, QR_WIDTH * TAG_PAGE[0] / (TAG_QR[2] - TAG_QR[0]), turn)


def data_plate(lines: tuple[str, ...]) -> np.ndarray:
    """A brushed metal plate with four rivets."""
    brushed = np.random.default_rng(1).normal(0, 5, (330, 1, 1))
    plate = np.clip(np.full((330, 620, 3), (176, 180, 182)) + brushed, 0, 255).astype(np.uint8)
    cv2.rectangle(plate, (16, 16), (603, 313), (62, 66, 70), 4)
    for x, y in ((42, 42), (577, 42), (42, 287), (577, 287)):
        cv2.circle(plate, (x, y), 12, (70, 73, 76), -1)
        cv2.circle(plate, (x - 3, y - 3), 5, (150, 153, 156), -1)
    for row, line in enumerate(lines):
        cv2.putText(plate, line, (76, 92 + 64 * row), cv2.FONT_HERSHEY_SIMPLEX, 1.35 if row < 3 else 0.95,
                    (38, 40, 44), 4, cv2.LINE_AA)
    return plate


def training_scene(tag: np.ndarray, part: str, serial: str) -> Scene:
    """The bushing of the training photo, 48 mm wide and 36 mm high, with its tag and plate."""
    plate = data_plate(("TRAINING PLATE", f"P/N {part}", f"S/N {serial}", "FICTIONAL RECORD"))
    return Scene(Camera((-6, -148, 160), (2, -5, 8)), Bushing(-50, 8, outer=24, inner=16, height=36),
                 (paper_tag(tag, 42, 24, -5), Sheet(plate, 32, -40, 60, 4)))


def _rays(camera: Camera) -> np.ndarray:
    x, y = np.meshgrid(np.arange(camera.width) + 0.5 - camera.width / 2,
                       np.arange(camera.height) + 0.5 - camera.height / 2)
    return np.stack([x / camera.focal, y / camera.focal, np.ones_like(x)], -1) @ camera.axes().T


def _lit(normal: np.ndarray, ray: np.ndarray) -> np.ndarray:
    """Brightness of a satin steel surface under one wide lamp."""
    ray = ray / np.linalg.norm(ray, axis=-1, keepdims=True)
    mirror = ray - 2 * (ray * normal).sum(-1, keepdims=True) * normal
    glare = np.clip(mirror @ LAMP, 0, 1) ** 5
    return 46 + 104 * np.clip(normal @ LAMP, 0, 1) + 22 * np.clip(normal @ (LAMP * (-1, -1, 1)), 0, 1) + 90 * glare


def _turned(point: np.ndarray) -> np.ndarray:
    """Brightness of the flat end, with the fan of light that lathe marks give."""
    toward_lamp = np.arctan2(LAMP[1], LAMP[0])
    fan = np.abs(np.cos(np.arctan2(point[..., 1], point[..., 0]) - toward_lamp)) ** 6
    grooves = 4 * np.sin(np.hypot(point[..., 0], point[..., 1]) * 9)
    return 150 + 78 * fan + grooves


def _bench(camera: Camera, sheets: tuple[Sheet, ...], bushing: Bushing | None) -> np.ndarray:
    size = (camera.width, camera.height)
    noise = np.random.default_rng(7)
    grain = cv2.GaussianBlur(noise.normal(0, 7, (camera.height, camera.width)).astype(np.float32), (0, 0), 1.6)
    x, y = np.meshgrid(np.linspace(-1, 1, camera.width), np.linspace(-1, 1, camera.height))
    light = 1.08 - 0.16 * (x * 0.7 + y * 0.4) - 0.14 * (x ** 2 + y ** 2)
    photo = (np.float32(BENCH) * light[..., None] + grain[..., None]).astype(np.float32)
    if bushing:
        photo *= 1 - _shadow(camera, bushing)[..., None]
    for sheet in sheets:
        photo = _lay(photo, camera, sheet, size)
    return photo


def _shadow(camera: Camera, bushing: Bushing) -> np.ndarray:
    """A soft shadow, away from the lamp."""
    turn, shadow = np.linspace(0, 2 * np.pi, 60), np.zeros((camera.height, camera.width), np.float32)
    for lift in np.linspace(0, bushing.height, 24):
        slide = -LAMP[:2] / LAMP[2] * lift
        ring = np.column_stack([bushing.x + bushing.outer * np.cos(turn) + slide[0],
                                bushing.y + bushing.outer * np.sin(turn) + slide[1], np.zeros_like(turn)])
        cv2.fillPoly(shadow, [np.int32(camera.project(ring))], 1)
    return 0.5 * cv2.GaussianBlur(shadow, (0, 0), camera.width / 130)


def _lay(photo: np.ndarray, camera: Camera, sheet: Sheet, size: tuple[int, int]) -> np.ndarray:
    """Put one flat picture on the bench. OpenCV counts from pixel centers, hence the half pixels."""
    height, width = sheet.picture.shape[:2]
    corners = camera.project(np.column_stack([sheet.corners(), np.zeros(4)]))
    shrink = min(1, 1.5 * np.linalg.norm(corners[1] - corners[0]) / width)  # so fine print does not turn into noise
    small = cv2.resize(sheet.picture, None, fx=shrink, fy=shrink, interpolation=cv2.INTER_AREA)
    right, bottom = small.shape[1], small.shape[0]
    place = cv2.getPerspectiveTransform(np.float32([[0, 0], [right, 0], [right, bottom], [0, bottom]]) - 0.5,
                                        np.float32(corners - 0.5))
    cover = cv2.warpPerspective(np.ones((bottom, right), np.float32), place, size)[..., None]
    return photo * (1 - cover) + cv2.warpPerspective(small, place, size).astype(np.float32) * cover


def _add_bushing(photo: np.ndarray, camera: Camera, part: Bushing) -> np.ndarray:
    ray, eye = _rays(camera), np.subtract(camera.position, (part.x, part.y, 0))
    nearest, shade = np.full(ray.shape[:2], np.inf), np.zeros(ray.shape[:2])

    def paint(distance: np.ndarray, hit: np.ndarray, light: np.ndarray) -> None:
        nonlocal nearest, shade
        closer = hit & (distance > 0) & (distance < nearest)
        nearest, shade = np.where(closer, distance, nearest), np.where(closer, light, shade)

    for radius, side in ((part.outer, -1), (part.inner, 1)):  # the near outside wall and the far inside wall
        a, b = (ray[..., :2] ** 2).sum(-1), (ray[..., :2] * eye[:2]).sum(-1)
        root = b ** 2 - a * (eye[0] ** 2 + eye[1] ** 2 - radius ** 2)
        distance = (-b + side * np.sqrt(np.maximum(root, 0))) / a
        point = eye + ray * distance[..., None]
        normal = np.concatenate([point[..., :2] * -side / radius, np.zeros_like(point[..., :1])], -1)
        depth = np.clip(point[..., 2] / part.height, 0, 1)
        shaded = 0.72 + 0.28 * depth ** 0.5 if side < 0 else 0.25 + 0.6 * depth
        paint(distance, (root > 0) & (point[..., 2] >= 0) & (point[..., 2] <= part.height), _lit(normal, ray) * shaded)
    distance = (part.height - eye[2]) / ray[..., 2]
    point = eye + ray * distance[..., None]
    from_axis = np.hypot(point[..., 0], point[..., 1])
    paint(distance, (from_axis <= part.outer) & (from_axis >= part.inner), _turned(point))
    steel = np.isfinite(nearest)[..., None]
    return np.where(steel, shade[..., None] * STEEL, photo).astype(np.float32)
