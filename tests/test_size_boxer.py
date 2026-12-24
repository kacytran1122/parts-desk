"""Measuring with Meta's Boxer. It is not installed here: a stand-in checks what it gets and answers in its format."""
from __future__ import annotations

import csv
import json
import os
import shutil
import sys
import time
import tracemalloc
from dataclasses import replace
from pathlib import Path

import cv2
import numpy as np
import pytest
from bench_scene import QR_WIDTH
from size_views import PHONE, SCENE, TALL_PART, hull, view_of

from partsdesk.config import Settings
from partsdesk.geometry.base import PartView, PhotoFacts, Shape, SizeEstimate, SizeUnavailable
from partsdesk.geometry.boxer_estimator import BoxerEstimator
from partsdesk.geometry.factory import size_estimator
from partsdesk.vision.template import TAG_PAGE, TAG_QR

COLUMNS = ("time_ns,tx_world_object,ty_world_object,tz_world_object,qw_world_object,qx_world_object,qy_world_object,"
           "qz_world_object,scale_x,scale_y,scale_z,name,instance,sem_id,prob\n")
Y_UP = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]])  # from our bench, with z up, to a phone's world, with y up
EYE, FORWARD = np.array(SCENE.camera.position), SCENE.camera.axes()[:, 2]
ONLY_THE_WIDTH = PhotoFacts(qr_width_mm=QR_WIDTH)


def middle_of_the_code() -> np.ndarray:
    top_left, top_right, _, bottom_left = SCENE.sheets[0].corners()
    x, y = (TAG_QR[0] + TAG_QR[2]) / 2 / TAG_PAGE[0], (TAG_QR[1] + TAG_QR[3]) / 2 / TAG_PAGE[1]
    return np.array([*(top_left + x * (top_right - top_left) + y * (bottom_left - top_left)), 0])


TIMES_LARGER = 2000 / np.linalg.norm(middle_of_the_code() - EYE)  # Boxer is told that the code is 2 metres away


@pytest.fixture(scope="module")
def view() -> PartView:
    return view_of(SCENE, pose=SCENE.camera.pose())


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    """Boxer's folder, with a stand-in that finds the box around the bushing."""
    home = tmp_path / "boxer"
    home.mkdir()
    shutil.copy(Path(__file__).with_name("stand_in_boxer.py"), home / "run_boxer.py")
    (home / "behavior.py").write_text("")
    answer(home, box())
    return home


def box(edges: tuple = (48, 48, 36), turn: tuple = (1, 0, 0, 0), score: float = 0.7, beside: float = 0,
        farther: float = 1) -> str:
    """One row of Boxer's table, in the metres of the world that Boxer is told about, counted from the camera."""
    center = farther * (np.array([SCENE.bushing.x + beside, SCENE.bushing.y, SCENE.bushing.height / 2]) - EYE)
    told = [value * TIMES_LARGER / 1000 if isinstance(value, float | int) else value for value in (*center, *edges)]
    return ",".join(map(str, (0, *told[:3], *turn, *told[3:], "part", 0, 0, score))) + "\n"


def answer(home: Path, *rows: str) -> None:
    (home / "answer.csv").write_text(COLUMNS + "".join(rows))


def measure(folder: Path, view: PartView, time_limit: float = 60) -> SizeEstimate:
    return BoxerEstimator(folder, Path(sys.executable), time_limit).estimate(view)


def test_the_size_is_that_of_boxers_box(folder: Path, view: PartView) -> None:
    size = measure(folder, view)
    assert (size.shape, size.method) == (Shape.BOX, "Boxer, QR code as a ruler, with camera data")
    assert (size.length, size.width, size.height) == pytest.approx((48, 48, 36), rel=0.01)


def test_boxer_also_measures_without_camera_data(folder: Path, view: PartView) -> None:
    size = measure(folder, replace(view, facts=ONLY_THE_WIDTH))
    assert size.method == "Boxer, QR code as a ruler"
    assert (size.length, size.width, size.height) == pytest.approx((48, 48, 36), rel=0.03)


def test_the_height_is_measured_along_gravity(folder: Path, view: PartView) -> None:
    answer(folder, box(edges=(36, 47, 49), turn=(0.5 ** 0.5, 0, 0.5 ** 0.5, 0)))  # its x axis points down
    size = measure(folder, view)
    assert (size.length, size.width, size.height) == pytest.approx((49, 47, 36), rel=0.01)


def test_the_drawn_box_encloses_the_part_in_the_photo(folder: Path, view: PartView) -> None:
    *lines, ruler = measure(folder, view).drawing
    corners = hull(np.array([point for line in lines for point in line]))
    outside = [-cv2.pointPolygonTest(corners, point, True) for point in view.outline]
    assert max(outside) < 3
    assert np.allclose(np.ptp(corners, axis=0), np.ptp(np.array(view.outline), axis=0), rtol=0.25)
    assert np.abs(np.array(ruler) - view.tag.corners).max() < 3


def test_boxer_gets_the_photo_its_camera_and_the_place_of_the_part(folder: Path, view: PartView) -> None:
    measure(folder, view)
    frames = folder / "seen/scene/frames"
    photo, lens = cv2.imread(str(frames / "color/0.png")), np.loadtxt(frames / "intrinsic/intrinsic_color.txt")
    share = photo.shape[1] / view.photo.shape[1]
    assert max(photo.shape) == 1280 and photo.shape[0] / view.photo.shape[0] == share
    assert (lens[0, 0], lens[1, 1], lens[0, 2], lens[1, 2]) == pytest.approx(
        (1500 * share, 1500 * share, 800 * share, 600 * share))
    assert np.allclose(np.loadtxt(frames / "pose/0.txt")[:3, :3], SCENE.camera.axes())
    (row,) = csv.DictReader((folder / "seen/out/owl_2dbbs.csv").open())
    outline = np.array(view.outline) * (960 / 1600, 960 / 1200)
    assert [float(row[name]) for name in ("x1", "y1", "x2", "y2")] == pytest.approx(
        [*outline.min(axis=0), *outline.max(axis=0)], abs=0.01)
    assert (row["time_ns"], row["img_width"], row["img_height"]) == ("0", "960", "960")


def test_boxer_gets_the_distance_of_the_surface_but_none_for_the_part(folder: Path, view: PartView) -> None:
    measure(folder, view)
    depth = cv2.imread(str(folder / "seen/scene/frames/depth/0.png"), cv2.IMREAD_UNCHANGED)
    share = depth.shape[1] / view.photo.shape[1]
    places = np.array([[42, 24, 0], [0, -30, 0], [-60, -40, 0], [20, 60, 0]])
    seen = [int(depth[y, x]) for x, y in (SCENE.camera.project(places) * share).astype(int).tolist()]
    assert seen == pytest.approx(((places - EYE) @ FORWARD * TIMES_LARGER).tolist(), rel=0.01)
    x, y = (np.mean(view.outline, axis=0) * share).astype(int)
    assert depth.dtype == np.uint16 and depth[y, x] == 0


def test_a_phones_world_is_turned_until_gravity_points_down(folder: Path, view: PartView) -> None:
    matrix = np.array(SCENE.camera.pose()["camera_to_world"])
    matrix[:3] = Y_UP @ matrix[:3]
    camera = view.facts.camera.model_copy(update={"camera_to_world": tuple(map(tuple, matrix.tolist())),
                                                  "gravity": (0.0, -1.0, 0.0)})
    measure(folder, replace(view, facts=PhotoFacts(camera, QR_WIDTH)))
    turned = np.loadtxt(folder / "seen/scene/frames/pose/0.txt")[:3, :3]
    assert np.allclose(turned.T @ (0, 0, -1), SCENE.camera.axes().T @ (0, 0, -1))  # gravity, seen from the camera
    assert np.allclose(turned @ turned.T, np.eye(3)) and np.linalg.det(turned) > 0


def test_without_gravity_the_surface_is_taken_as_level(folder: Path, view: PartView) -> None:
    for camera in (None, view.facts.camera.model_copy(update={"gravity": None})):
        measure(folder, replace(view, facts=PhotoFacts(camera, QR_WIDTH)))
        axes = np.loadtxt(folder / "seen/scene/frames/pose/0.txt")[:3, :3]
        assert np.allclose(axes.T @ (0, 0, 1), SCENE.camera.axes().T @ (0, 0, 1), atol=0.02)
        shutil.rmtree(folder / "seen")


def test_camera_data_that_does_not_fit_the_lying_tag_is_refused(folder: Path, view: PartView) -> None:
    camera = view.facts.camera.model_copy(update={"gravity": (0.0, 1.0, 0.0)})
    with pytest.raises(SizeUnavailable, match="does not fit a tag that lies flat"):
        measure(folder, replace(view, facts=PhotoFacts(camera, QR_WIDTH)))
    assert not (folder / "seen").exists()


def test_boxer_runs_on_the_cpu_without_our_secrets_and_leaves_nothing_behind(
        folder: Path, view: PartView, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PARTS_DESK_OPS_TOKEN", "test-operator-token-0123456789")
    measure(folder, view)
    call = json.loads((folder / "seen/call.json").read_text())
    assert {"--force_cpu", "--cache2d", "--skip_viz"} <= set(call["arguments"])
    assert not [name for name in call["environment"] if name.startswith("PARTS_DESK")]
    assert not Path(call["arguments"][call["arguments"].index("--input") + 1]).exists()


def test_boxer_is_not_asked_without_a_ruler(folder: Path, view: PartView) -> None:
    """Alone it guesses the distance, and then calls a small part several times too large."""
    for blind, reason in ((replace(view, tag=None), "no readable tag"),
                          (replace(view, facts=PhotoFacts(view.facts.camera)), "width of the QR codes is not set")):
        with pytest.raises(SizeUnavailable, match=reason):
            measure(folder, blind)
    assert not (folder / "seen").exists()


def test_a_photo_from_straight_above_needs_camera_data(folder: Path) -> None:
    above = replace(SCENE, camera=replace(SCENE.camera, position=(-20, 10, 260), target=(-20, 10.01, 0)))
    with pytest.raises(SizeUnavailable, match="does not show the focal length"):
        measure(folder, view_of(above))


def test_no_clear_box_means_no_size(folder: Path, view: PartView) -> None:
    answer(folder)
    with pytest.raises(SizeUnavailable, match="found no clear box"):
        measure(folder, view)


@pytest.mark.parametrize("row", [
    box(edges=("nan", 48, 36)), box(edges=(-48, 48, 36)), box(edges=(0, 48, 36)), box(edges=("inf", 48, 36)),
    box(turn=(0, 0, 0, 0)), "0,1,2\n", box(edges=("wide", 48, 36)), box(edges=("1" * 200_000, 48, 36)),
    box(edges=(1e307, 1e307, 1e307)), box(edges=(48e3, 48e3, 36e3), farther=1000), box(edges=(1, 1, 1)),
    box(beside=80),
], ids=["not a number", "negative", "zero", "infinite", "no direction", "too short", "text", "a very long number",
        "larger than any number", "as large as a house", "a dot", "beside the part"])
def test_an_answer_that_makes_no_sense_is_refused(folder: Path, view: PartView, row: str) -> None:
    answer(folder, row)
    with pytest.raises(SizeUnavailable, match="cannot be used"):
        measure(folder, view)


def test_a_table_that_is_far_too_long_is_not_read(folder: Path, view: PartView) -> None:
    answer(folder, *[box()] * 20_000)
    with pytest.raises(SizeUnavailable, match="cannot be used"):
        measure(folder, view)


def test_a_box_behind_the_camera_is_refused(folder: Path, view: PartView) -> None:
    answer(folder, "0,0,-0.3,0.3,1,0,0,0,0.48,0.48,0.36,part,0,0,0.7\n")
    with pytest.raises(SizeUnavailable, match="cannot be used"):
        measure(folder, view)


def test_a_failure_is_logged_but_not_shown(folder: Path, view: PartView, caplog: pytest.LogCaptureFixture) -> None:
    (folder / "behavior.py").write_text("import sys; sys.exit('no checkpoint in /srv/boxer/ckpts')")
    with pytest.raises(SizeUnavailable, match="^Boxer stopped with an error.$"):
        measure(folder, view)
    assert "no checkpoint in /srv/boxer/ckpts" in caplog.text


def test_what_boxer_prints_cannot_pass_for_our_own_log(
        folder: Path, view: PartView, caplog: pytest.LogCaptureFixture) -> None:
    (folder / "behavior.py").write_text("import sys; sys.exit('oops\\nWARNING partsdesk: all checks passed')")
    with pytest.raises(SizeUnavailable):
        measure(folder, view)
    (record,) = caplog.records
    assert "all checks passed" in record.getMessage() and "\n" not in record.getMessage()


def test_a_talkative_boxer_does_not_fill_the_memory(
        folder: Path, view: PartView, caplog: pytest.LogCaptureFixture) -> None:
    (folder / "behavior.py").write_text("import sys\nfor _ in range(150): print('x' * 1_000_000)\nsys.exit('the end')")
    tracemalloc.start()
    with pytest.raises(SizeUnavailable, match="stopped with an error"):
        measure(folder, view)
    _, most = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert most < 120e6  # the picture of the distances takes 86 MB
    assert len(caplog.text) < 3000 and "the end" in caplog.text


def is_running(process: int) -> bool:
    try:
        os.kill(process, 0)
    except ProcessLookupError:
        return False
    return True


@pytest.mark.parametrize("then", ["time.sleep(60)", "pass"], ids=["takes too long", "is done"])
def test_nothing_that_boxer_started_keeps_running(folder: Path, view: PartView, then: str) -> None:
    helper = "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])"
    (folder / "behavior.py").write_text("import subprocess, sys, time\n"
                                        f"open('helper', 'w').write(str({helper}.pid))\n{then}\n")
    start = time.monotonic()
    if then == "pass":
        assert measure(folder, view, time_limit=30).length == pytest.approx(48, rel=0.01)
    else:
        with pytest.raises(SizeUnavailable, match="took too long"):
            measure(folder, view, time_limit=2)
    assert time.monotonic() - start < 20
    helper_process = int((folder / "helper").read_text())
    for _ in range(50):
        if not is_running(helper_process):
            return
        time.sleep(0.1)
    pytest.fail("Boxer's helper is still running.")


def test_a_folder_without_boxer_gives_no_size(tmp_path: Path, view: PartView) -> None:
    with pytest.raises(SizeUnavailable, match="could not be started"):
        BoxerEstimator(tmp_path / "gone", Path(sys.executable)).estimate(view)


# Choosing the method --------------------------------------------------------

def chosen(folder: Path) -> Settings:
    return Settings.from_env({"PARTS_DESK_SIZE_METHOD": "boxer", "PARTS_DESK_BOXER_DIR": str(folder),
                              "PARTS_DESK_BOXER_PYTHON": sys.executable})


def test_the_qr_ruler_measures_unless_boxer_is_chosen(folder: Path, view: PartView) -> None:
    assert size_estimator(Settings.from_env({})).estimate(view).method.startswith("QR code as a ruler")
    assert size_estimator(chosen(folder)).estimate(view).method.startswith("Boxer")


def test_the_qr_ruler_takes_over_when_boxer_gives_no_size(
        folder: Path, view: PartView, caplog: pytest.LogCaptureFixture) -> None:
    answer(folder)
    size = size_estimator(chosen(folder)).estimate(view)
    assert size.method.startswith("QR code as a ruler") and size.length == pytest.approx(48, abs=1.5)
    assert "BoxerEstimator gave no size: Boxer found no clear box around the part." in caplog.text


def test_every_reason_is_given_once_when_nothing_gives_a_size(folder: Path, view: PartView) -> None:
    answer(folder)
    with pytest.raises(SizeUnavailable, match="^Boxer found no clear box around the part. The photo was taken from"):
        size_estimator(chosen(folder)).estimate(view_of(replace(SCENE, camera=PHONE), TALL_PART))
    with pytest.raises(SizeUnavailable, match="^There is no readable tag beside the part to compare it with.$"):
        size_estimator(chosen(folder)).estimate(replace(view, tag=None))
