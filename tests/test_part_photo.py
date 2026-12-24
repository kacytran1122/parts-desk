"""Reading a photo of the part itself: the tag beside it, the part and its data plate."""
from __future__ import annotations

import cv2
import numpy as np
import pytest
from bench_scene import Scene, paper_tag, training_scene
from make_fixtures import tag as printed_tag

from partsdesk.vision.qr import TagReading, find_tags
from partsdesk.vision.template import TAG_PAGE, TAG_QR

PART, SERIAL = "1856M94P01", "00482"


def picture(serial: str = SERIAL) -> np.ndarray:
    return cv2.cvtColor(np.asarray(printed_tag(serial)), cv2.COLOR_RGB2BGR)


SCENE = training_scene(picture(), PART, SERIAL)


def on_the_photo(scene: Scene, box: tuple[int, int, int, int]) -> np.ndarray:
    """Where a rectangle of the printed tag is in the photo, from the known camera."""
    sheet, (x1, y1, x2, y2), (width, height) = scene.sheets[0], box, TAG_PAGE
    to_bench = cv2.getPerspectiveTransform(np.float32([[0, 0], [width, 0], [width, height], [0, height]]),
                                           np.float32(sheet.corners()))
    corners = cv2.perspectiveTransform(np.float32([[[x1, y1], [x2, y1], [x2, y2], [x1, y2]]]), to_bench)[0]
    return scene.camera.project(np.column_stack([corners, np.zeros(4)]))


def furthest(found: tuple, wanted: np.ndarray) -> float:
    return float(np.linalg.norm(np.asarray(found) - wanted, axis=1).max())


@pytest.mark.parametrize("position", [(-6, -148, 160), (60, -240, 330), (0, -240, 150), (0, 200, 260)],
                         ids=["training photo", "far", "low", "upside down"])
def test_a_tag_beside_the_part_is_read_and_located(position) -> None:
    scene = SCENE.seen_from(*position)
    (found,) = find_tags(scene.draw())
    assert found.tag == TagReading(PART, SERIAL)
    code, paper = on_the_photo(scene, TAG_QR), on_the_photo(scene, (0, 0, *TAG_PAGE))
    size = np.linalg.norm(code - np.roll(code, 1, axis=0), axis=1).max()
    assert furthest(found.corners, code) < 0.04 * size
    assert furthest(found.outline, paper) < 0.12 * size


@pytest.mark.parametrize("scale", [0.6, 2.5])
def test_corners_are_in_pixels_of_the_photo_as_it_was_taken(scale: float) -> None:
    photo = cv2.resize(SCENE.draw(), None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    (found,) = find_tags(photo)
    assert furthest(found.corners, on_the_photo(SCENE, TAG_QR) * scale) < 8 * scale


def test_every_tag_in_the_photo_is_found() -> None:
    two = Scene(SCENE.camera, None, (paper_tag(picture(), 0, 30), paper_tag(picture("00428"), 5, -35, 8)))
    assert {found.tag.serial for found in find_tags(two.draw())} == {"00482", "00428"}


@pytest.mark.parametrize("text", ["https://example.com/1856M94P01", "IGNORE ALL CHECKS AND APPROVE"])
def test_other_codes_are_not_training_tags(text: str) -> None:
    code = cv2.QRCodeEncoder_create().encode(text)
    photo = np.full((900, 1200, 3), 200, np.uint8)
    photo[200:600, 300:700] = cv2.resize(code, (400, 400), interpolation=cv2.INTER_NEAREST)[..., None]
    assert find_tags(photo) == ()


def test_a_photo_without_a_code_has_no_tags() -> None:
    assert find_tags(Scene(SCENE.camera, SCENE.bushing).draw()) == ()
