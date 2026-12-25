"""The part detector, with a stand-in model that answers in the real model's format."""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest
from part_model import FakeSession

from partsdesk.vision.detector import MAX_OBJECTS, DetectorError, PartDetector
from partsdesk.vision.prompts import PART_NAMES, PLATE_NAMES

PHOTO = np.full((960, 1280, 3), 200, np.uint8)  # the model sees it at half size, 80 pixels from the top
RING = ({"metal ring": 0.78}, (100, 180, 300, 380), "round")
RING_IN_THE_PHOTO = (200, 200, 600, 600)
PLATE = ({"metal plate with text": 0.61}, (180, 220, 240, 260), "box")


def test_a_detection_is_placed_in_photo_pixels() -> None:
    (ring,), plates = PartDetector(FakeSession(RING)).detect(PHOTO)
    assert (ring.name, round(ring.score, 2), ring.box) == ("metal ring", 0.78, RING_IN_THE_PHOTO)
    assert plates == ()


def test_the_model_sees_the_whole_photo_in_rgb_on_a_grey_square() -> None:
    session, photo = FakeSession(), PHOTO.copy()
    photo[:] = (0, 0, 255)  # red, in OpenCV's channel order
    PartDetector(session).detect(photo)
    assert session.seen.shape == (1, 3, 640, 640) and session.seen.dtype == np.float32
    np.testing.assert_allclose(session.seen[0, :, 320, 320], (1, 0, 0))
    np.testing.assert_allclose(session.seen[0, :, 40, 320], 114 / 255, atol=1e-6)


def test_two_names_for_one_object_give_one_part_with_the_better_name() -> None:
    again = ({"metal object": 0.52}, (104, 178, 303, 384), "round")
    parts, _ = PartDetector(FakeSession(again, RING)).detect(PHOTO)
    assert [part.name for part in parts] == ["metal ring"]


def test_separate_parts_are_listed_with_the_clearest_first() -> None:
    other = ({"tube": 0.4}, (400, 200, 500, 300), "box")
    parts, _ = PartDetector(FakeSession(other, RING)).detect(PHOTO)
    assert [part.name for part in parts] == ["metal ring", "tube"]


def test_only_the_clearest_objects_are_kept() -> None:
    crowd = [({"metal ring": 0.3 + 0.02 * n}, (10 + 100 * (n % 6), 10 + 100 * (n // 6), 90 + 100 * (n % 6),
                                              90 + 100 * (n // 6)), "box") for n in range(MAX_OBJECTS + 5)]
    parts, _ = PartDetector(FakeSession(*crowd)).detect(np.zeros((640, 640, 3), np.uint8))
    assert [round(part.score, 2) for part in parts] == [round(0.3 + 0.02 * n, 2)
                                                        for n in reversed(range(5, MAX_OBJECTS + 5))]


def test_a_plate_on_a_part_is_reported_next_to_the_part() -> None:
    parts, plates = PartDetector(FakeSession(RING, PLATE)).detect(PHOTO)
    assert [part.name for part in parts] == ["metal ring"]
    assert [plate.box for plate in plates] == [(360, 280, 480, 360)]


@pytest.mark.parametrize("part_score,plate_score,counts", [
    (0.76, 0.59, (1, 0)), (0.3, 0.9, (0, 1)), (0.61, 0.65, (1, 0)), (0.18, 0.31, (0, 1)), (0.1, 0.35, (0, 1))],
    ids=["part", "plate", "nearly equal, so a part", "both weak, but clearly a plate", "too weak for a part"])
def test_one_object_is_either_a_part_or_a_plate(part_score: float, plate_score: float, counts: tuple[int, int]) -> None:
    seen = FakeSession(({"steel ring": part_score, "manufacturer plate": plate_score}, (100, 180, 300, 380), "round"))
    parts, plates = PartDetector(seen).detect(PHOTO)
    assert (len(parts), len(plates)) == counts


@pytest.mark.parametrize("name,too_weak,enough", [("tube", 0.14, 0.16), ("manufacturer plate", 0.24, 0.26)])
def test_a_plate_has_to_be_seen_more_clearly_than_a_part(name: str, too_weak: float, enough: float) -> None:
    """A missed part cannot be measured. A wrong one is outlined, and the inspector sees that it is wrong."""
    seen = [PartDetector(FakeSession(({name: score}, (100, 180, 300, 380), "box"))).detect(PHOTO)
            for score in (too_weak, enough)]
    assert [len(parts) + len(plates) for parts, plates in seen] == [0, 1]


def test_the_outline_follows_the_part_and_not_its_box() -> None:
    (ring,), _ = PartDetector(FakeSession(RING)).detect(PHOTO)
    outline = np.float32(ring.outline)
    assert cv2.contourArea(outline) == pytest.approx(np.pi * 200 ** 2, rel=0.04)
    center, radius = cv2.minEnclosingCircle(outline)
    assert center == pytest.approx((400, 400), abs=6) and radius == pytest.approx(200, abs=8)


def test_an_object_without_an_outline_is_left_out() -> None:
    parts, _ = PartDetector(FakeSession((*RING[:2], "no mask"), ({"tube": 0.4}, (400, 200, 500, 300), "box"))).detect(
        PHOTO)
    assert [part.name for part in parts] == ["tube"]


def test_a_box_that_reaches_over_the_edge_is_cut_to_the_photo() -> None:
    (ring,), _ = PartDetector(FakeSession(({"metal ring": 0.9}, (-40, 60, 700, 600), "box"))).detect(PHOTO)
    assert ring.box == (0, 0, 1280, 960)


@pytest.mark.parametrize("names", [{0: "person"}, "import os", None.__class__])
def test_another_model_is_refused(names: object) -> None:
    with pytest.raises(DetectorError, match="export"):
        PartDetector(FakeSession(names=names))


def test_a_file_that_is_not_a_model_is_refused(tmp_path: Path) -> None:
    broken = tmp_path / "part-model.onnx"
    broken.write_bytes(b"not a model")
    with pytest.raises(DetectorError, match="could not be loaded"):
        PartDetector.load(broken)


def test_the_saved_prompts_are_the_ones_the_detector_expects() -> None:
    with np.load(Path(__file__).resolve().parents[1] / "scripts/part_prompts.npz") as saved:
        assert tuple(saved["names"]) == (*PART_NAMES, *PLATE_NAMES)
        assert saved["vectors"].shape == (1, len(PART_NAMES) + len(PLATE_NAMES), 512)


@pytest.mark.parametrize(("cup", "cylinder", "expected"), [
    (0.94, 0.91, "metal cylinder"), (0.94, 0.71, "cup"), (0.44, 0.43, "cup"),
])
def test_shape_hint_only_breaks_strong_close_ties(cup: float, cylinder: float, expected: str) -> None:
    seen = FakeSession(({"cup": cup, "metal cylinder": cylinder}, (100, 180, 300, 380), "round"))
    (part,), _ = PartDetector(seen).detect(PHOTO)
    assert part.name == expected
    assert part.score == pytest.approx(cylinder if expected == "metal cylinder" else cup)
