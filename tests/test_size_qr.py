"""Measuring a part against the QR code on the tag beside it. The true sizes of these drawings are known."""
from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import cv2
import numpy as np
import pytest
from bench_scene import QR_WIDTH, Bushing, Scene
from make_fixtures import NOTICE_PART, SERIAL
from memory import megabytes_needed
from size_views import PHONE, SCENE, TALL_PART, block, hull, view_of

from partsdesk.config import Settings
from partsdesk.geometry.base import PartView, PhotoFacts, Shape, SizeEstimate, SizeUnavailable, overlap
from partsdesk.geometry.factory import FirstSize, size_estimator
from partsdesk.geometry.qr_scale_estimator import QrScaleEstimator, _upright_round_part
from partsdesk.geometry.ruler import sharp_corners
from partsdesk.inputs.upload import parse_camera
from partsdesk.vision.qr import LocatedTag, TagReading, find_tags

VIEWS = {"training photo": (-6, -148, 160), "low": (0, -190, 130), "high": (0, -100, 210), "right": (100, -120, 170)}


def measure(view: PartView) -> SizeEstimate:
    return QrScaleEstimator().estimate(view)


@pytest.mark.parametrize("known_camera", [True, False], ids=["with camera data", "photo only"])
@pytest.mark.parametrize("position", VIEWS.values(), ids=VIEWS)
def test_an_upright_round_part_is_measured(position: tuple[float, float, float], known_camera: bool) -> None:
    scene = SCENE.seen_from(*position)
    size = measure(view_of(scene, pose=scene.camera.pose() if known_camera else None))
    assert size.shape is Shape.ROUND
    assert size.method == ("QR code as a ruler, with camera data" if known_camera else "QR code as a ruler")
    assert size.length == size.width == pytest.approx(48, abs=1.5)
    assert size.height == pytest.approx(36, abs=2)


def test_a_flat_washer_is_measured() -> None:
    size = measure(view_of(replace(SCENE, bushing=Bushing(-50, 8, outer=30, inner=16, height=5))))
    assert size.shape is Shape.ROUND
    assert (size.length, size.height) == (pytest.approx(60, abs=1.5), pytest.approx(5, abs=1.5))


def test_a_tall_part_of_which_only_the_upper_face_was_found_is_not_called_flat() -> None:
    """A larger, flat disc has the same outline. The part model cut off a few drawn parts like this."""
    rims = SCENE.bushing.rims()
    size = measure(view_of(SCENE, rims[rims[:, 2] > 0]))
    assert (size.shape, size.height) == (Shape.COVERED, None) and size.length > 48


def test_the_drawing_shows_the_shape_on_the_part_and_the_ruler_on_the_code() -> None:
    view = view_of(SCENE)
    lower, upper, ruler = measure(view).drawing
    assert overlap(hull(np.array(lower + upper)), np.array(view.outline)) > 0.96
    assert np.abs(np.array(ruler) - view.tag.corners).max() < 3


def test_the_size_follows_the_printed_width_of_the_code() -> None:
    view = view_of(SCENE)
    small, large = measure(view), measure(replace(view, facts=PhotoFacts(qr_width_mm=2 * QR_WIDTH)))
    assert (large.length, large.height) == (pytest.approx(2 * small.length), pytest.approx(2 * small.height))


def test_of_any_other_shape_only_the_covered_area_is_reported() -> None:
    solid, eye = block(60, 30, 20), np.array(SCENE.camera.position)
    size = measure(view_of(SCENE, solid, SCENE.camera.pose()))
    hidden = eye[:2] + (solid - eye)[:, :2] * eye[2] / (eye[2] - solid[:, 2:])  # what it hides of the table
    longer, shorter = sorted(cv2.minAreaRect(np.float32(hidden))[1], reverse=True)
    assert size.shape is Shape.COVERED and size.height is None
    assert size.method == "QR code as a ruler"  # the covered area does not depend on the camera
    assert (size.length, size.width) == (pytest.approx(longer, rel=0.03), pytest.approx(shorter, rel=0.03))
    assert size.length > 60 and size.width > 30


@pytest.mark.parametrize(("position", "target"), [((-50, -67, 206), (0, 0, 0)), ((-20, 10, 260), (-20, 10.1, 0))],
                         ids=["70 degrees", "straight above"])
def test_a_photo_from_high_above_shows_no_height(position: tuple, target: tuple) -> None:
    above = replace(SCENE, camera=replace(SCENE.camera, position=position, target=target))
    size = measure(view_of(above))
    assert (size.shape, size.height) == (Shape.COVERED, None) and 48 < size.length < 75


def cut(scene: Scene, side: str, share: float) -> PartView:
    """A photo that ends inside the part, or beside it when the share is negative. Its camera is known."""
    whole, (width, height) = view_of(scene), (scene.camera.width, scene.camera.height)
    outline = np.array(whole.outline)
    (x1, y1), (x2, y2) = outline.min(axis=0), outline.max(axis=0)
    left, top, right, bottom = {
        "left": (x1 + share * (x2 - x1), 0, width, height), "top": (0, y1 + share * (y2 - y1), width, height),
        "right": (0, 0, x2 - share * (x2 - x1), height), "bottom": (0, 0, width, y2 - share * (y2 - y1))}[side]
    left, top, right, bottom = map(round, (left, top, right, bottom))
    photo = whole.photo[top:bottom, left:right]
    pose = {**scene.camera.pose(), "width": right - left, "height": bottom - top, "cx": width / 2 - left,
            "cy": height / 2 - top}
    seen = np.clip(outline - (left, top), 0, (right - left, bottom - top))
    return PartView(photo, tuple(map(tuple, seen.tolist())), find_tags(photo).tags[0],
                    PhotoFacts(parse_camera(json.dumps(pose)), QR_WIDTH))


ON_THE_RIGHT = replace(SCENE, bushing=replace(SCENE.bushing, x=115), camera=replace(SCENE.camera, focal=1100))
BEHIND, IN_FRONT = (replace(SCENE, bushing=replace(SCENE.bushing, y=y)) for y in (60, -45))
SIDES = {"left": SCENE, "top": BEHIND, "bottom": IN_FRONT, "right": ON_THE_RIGHT}


@pytest.mark.parametrize("share", [0.1, 0.4])
@pytest.mark.parametrize("side", SIDES)
def test_a_part_that_is_cut_off_by_the_edge_of_the_photo_is_not_measured(side: str, share: float) -> None:
    with pytest.raises(SizeUnavailable, match="reaches the edge of the photo"):
        measure(cut(SIDES[side], side, share))


@pytest.mark.parametrize("side", SIDES)
def test_a_whole_part_near_the_edge_of_a_cropped_photo_is_measured(side: str) -> None:
    size = measure(cut(SIDES[side], side, -0.05))
    assert (size.length, size.height) == (pytest.approx(48, abs=1.5), pytest.approx(36, abs=2))


def test_a_photo_that_shows_the_horizon_can_be_measured() -> None:
    first_pixel = PHONE.axes() @ (-PHONE.width / 2, -PHONE.height / 2, PHONE.focal)
    assert first_pixel[2] > 0  # it looks up, above the horizon
    size = measure(view_of(replace(SCENE, camera=PHONE)))
    assert (size.length, size.height) == (pytest.approx(48, abs=1.5), pytest.approx(36, abs=2))


def test_gravity_that_does_not_fit_a_flat_tag_is_refused() -> None:
    """Then the tag leans against something, or the camera data belongs to another photo."""
    with pytest.raises(SizeUnavailable, match="does not fit a tag that lies flat"):
        measure(view_of(SCENE, pose={**SCENE.camera.pose(), "gravity": [0.0, 1.0, 0.0]}))
    slightly = [0.0, float(np.sin(np.deg2rad(8))), -float(np.cos(np.deg2rad(8)))]
    assert measure(view_of(SCENE, pose={**SCENE.camera.pose(), "gravity": slightly})).height is not None


def test_camera_data_still_counts_after_the_photo_was_made_smaller() -> None:
    view, half = view_of(SCENE, pose=SCENE.camera.pose()), 0.5
    photo = cv2.resize(view.photo, None, fx=half, fy=half, interpolation=cv2.INTER_AREA)
    size = measure(replace(view, photo=photo, outline=tuple((x * half, y * half) for x, y in view.outline),
                           tag=find_tags(photo).tags[0]))
    assert (size.length, size.height) == (pytest.approx(48, abs=2), pytest.approx(36, abs=2))


def test_camera_data_of_a_photo_with_another_shape_is_refused() -> None:
    with pytest.raises(SizeUnavailable, match="another shape"):
        measure(view_of(SCENE, pose={**SCENE.camera.pose(), "height": 1600}))


def test_without_a_ruler_there_is_no_size() -> None:
    view = view_of(SCENE)
    with pytest.raises(SizeUnavailable, match="no readable tag"):
        measure(replace(view, tag=None))
    with pytest.raises(SizeUnavailable, match="width of the QR codes is not set"):
        measure(replace(view, facts=PhotoFacts()))
    with pytest.raises(SizeUnavailable, match="not sharp enough"):
        measure(replace(view, photo=cv2.GaussianBlur(view.photo, (0, 0), 12)))


def test_a_part_that_is_as_tall_as_the_camera_is_high_cannot_be_measured() -> None:
    with pytest.raises(SizeUnavailable, match="too low"):
        measure(view_of(replace(SCENE, camera=PHONE), TALL_PART))


def test_a_camera_exactly_above_the_middle_of_the_part_is_no_special_case() -> None:
    around_the_camera = np.array([[-10.0, -10], [10, -10], [10, 10], [-10, 10]]) + (5, 5)
    with np.errstate(all="raise"):
        assert _upright_round_part(around_the_camera, np.array([5.0, 5, 200])) is None


def page_with_a_code(edge: int, border: int) -> tuple[np.ndarray, np.ndarray]:
    """A straight picture of the code and its exact corners. OpenCV counts from the middle of a pixel."""
    code = cv2.QRCodeEncoder_create().encode(f"PD1|{NOTICE_PART}|{SERIAL}")[2:-2, 2:-2]
    printed = cv2.resize(code, (edge, edge), interpolation=cv2.INTER_NEAREST)
    low, high = border - 0.5, border + edge - 0.5
    return (cv2.copyMakeBorder(printed, *[border] * 4, cv2.BORDER_CONSTANT, value=255),
            np.array([[low, low], [high, low], [high, high], [low, high]]))


def roughly(square: np.ndarray, miss: float) -> LocatedTag:
    """The tag as the QR reader finds it: right to a few pixels."""
    corners = square + miss * np.array([[1, -0.8], [-0.9, 0.7], [0.5, 1], [0.8, 0.9]])
    return LocatedTag(TagReading(NOTICE_PART, SERIAL), tuple(map(tuple, corners.tolist())))


@pytest.mark.parametrize(("cells", "miss"), [(8, 2), (15, 3), (40, 9)], ids=["small", "middle", "made smaller first"])
def test_the_corners_of_the_code_are_found_to_a_fraction_of_a_pixel(cells: int, miss: float) -> None:
    page, square = page_with_a_code(cells * 25, border=100)
    found = sharp_corners(cv2.cvtColor(cv2.GaussianBlur(page, (0, 0), 0.8), cv2.COLOR_GRAY2BGR), roughly(square, miss))
    assert np.abs(found - square).max() < 0.2


def test_the_corners_of_a_very_large_code_are_found_with_little_memory(tmp_path: Path) -> None:
    page, square = page_with_a_code(4100, border=400)
    assert np.abs(sharp_corners(cv2.cvtColor(page, cv2.COLOR_GRAY2BGR), roughly(square, 9)) - square).max() < 4  # 0.1 %

    photo = tmp_path / "code.png"
    photo.write_bytes(cv2.imencode(".png", page)[1].tobytes())
    imports = ("import cv2, numpy as np\nfrom partsdesk.geometry.ruler import sharp_corners\n"
               "from partsdesk.vision.qr import LocatedTag, TagReading")
    tag_text = f"LocatedTag(TagReading({NOTICE_PART!r}, {SERIAL!r}), {tuple(map(tuple, square.tolist()))})"
    action = f"sharp_corners(cv2.imdecode(np.frombuffer(data, np.uint8), 1), {tag_text})"
    assert megabytes_needed(photo, imports, action) < 200


class Broken:
    def estimate(self, view: PartView) -> SizeEstimate:
        raise cv2.error("singular matrix")


def test_a_mistake_in_one_method_costs_neither_the_photo_nor_the_other_method(
        caplog: pytest.LogCaptureFixture) -> None:
    view = view_of(SCENE)
    assert FirstSize((Broken(), QrScaleEstimator())).estimate(view).length == pytest.approx(48, abs=1.5)
    with pytest.raises(SizeUnavailable, match="^The size could not be worked out from this photo.$"):
        FirstSize((Broken(),)).estimate(view)
    assert caplog.text.count("singular matrix") >= 2
    assert isinstance(size_estimator(Settings.from_env({})), FirstSize)
