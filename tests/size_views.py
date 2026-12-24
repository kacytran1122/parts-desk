"""Drawn photos of parts whose true size is known, as the size estimators get them."""
from __future__ import annotations

import json
from dataclasses import replace
from functools import cache

import cv2
import numpy as np
from bench_scene import QR_WIDTH, Bushing, Camera, Scene, training_scene
from make_fixtures import NOTICE_PART, SERIAL
from make_fixtures import tag as printed_tag

from partsdesk.geometry.base import PartView, PhotoFacts
from partsdesk.inputs.upload import parse_camera
from partsdesk.vision.qr import find_tags

SCENE = training_scene(cv2.cvtColor(np.asarray(printed_tag()), cv2.COLOR_RGB2BGR), NOTICE_PART, SERIAL)


# A phone that is held upright, 35 degrees above the table. The horizon is in its photo.
PHONE = Camera((-6, -197, 138), (0, 0, 8), width=1500, height=2000, focal=1440)


def block(length: float, width: float, height: float, turn: float = 15) -> np.ndarray:
    """The corners of a block that lies where the bushing stands."""
    cos, sin = np.cos(np.deg2rad(turn)), np.sin(np.deg2rad(turn))
    return np.array([(x * cos - y * sin - 50, x * sin + y * cos + 8, z) for x in (-length / 2, length / 2)
                     for y in (-width / 2, width / 2) for z in (0, height)])


TALL_PART = block(20, 20, height=PHONE.position[2] - 6)  # almost as tall as the phone is high


def hull(points: np.ndarray) -> np.ndarray:
    return cv2.convexHull(np.float32(points))[:, 0]


@cache  # drawing takes longer than measuring
def _photo(camera: Camera, bushing: Bushing) -> np.ndarray:
    """Slightly blurred and noisy, like a real one."""
    noise = np.random.default_rng(1).normal(0, 3, (camera.height, camera.width, 3))
    drawing = replace(SCENE, camera=camera, bushing=bushing).draw()
    return np.clip(cv2.GaussianBlur(drawing, (0, 0), 0.7) + noise, 0, 255).astype(np.uint8)


def view_of(scene: Scene, solid: np.ndarray | None = None, pose: dict | None = None) -> PartView:
    """A photo of the training scene, with the outline that the bushing or another solid has in it."""
    photo = _photo(scene.camera, scene.bushing)
    outline = hull(scene.camera.project(scene.bushing.rims() if solid is None else solid))
    camera = parse_camera(json.dumps(pose)) if pose else None
    return PartView(photo, tuple(map(tuple, outline.tolist())), find_tags(photo).tags[0], PhotoFacts(camera, QR_WIDTH))
