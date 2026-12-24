"""Measures a part with Meta's Boxer, a separate program that Parts Desk neither contains nor installs.

Boxer gets one photo and where in it the detector found the part, and answers with a box in space.
It learned from photos of rooms. Two things make it work for small parts:

* From a photo alone it guesses the distance, and calls a small part several times too large. So it
  also gets the distance of the surface around the part, which the QR code on the tag tells.
* It gives no edge below 5 cm. So it is told about a larger part that is further away. That one gives
  exactly the same photo, and the answer is made smaller again.

It runs in its own Python and its own process, on the CPU.
"""
from __future__ import annotations

import contextlib
import csv
import logging
import os
import signal
import subprocess
import tempfile
from pathlib import Path
from typing import NamedTuple

import cv2
import numpy as np

from partsdesk.config import BOXER_PROGRAM
from partsdesk.geometry.base import PartView, Shape, SizeEstimate, SizeUnavailable, as_line, overlap
from partsdesk.geometry.camera import CameraPose
from partsdesk.geometry.ruler import SurfaceCamera, read_ruler
from partsdesk.vision.images import encode_png, resized

TIME_LIMIT = 120.0  # seconds
MAX_LOGGED = 2000  # bytes
MAX_ANSWER = 100_000  # bytes; the row of one box has about 300
MIN_OVERLAP = 0.2  # of its box with the part in the photo; it was 0.33 or more for all drawn parts
MM_PER_M = 1000
TOLD_DISTANCE = 2000  # millimetres from the camera to the tag, in the larger world that Boxer is told about
FAR = 10_000  # millimetres in that world; the surface is not described beyond
PART_EDGE = 9  # pixels around the part where the distance of the surface is left out
PHOTO_EDGE = 1280
# These names and this layout are Boxer's own, for a folder of photos with known cameras.
SCENE, FRAME, MODEL_EDGE = "scene0000_00", "0", 960
FOUND_HEADER = "time_ns,frame_id,sensor,device,img_width,img_height,x1,y1,x2,y2,name,instance,sem_id,prob"
CENTER = ("tx_world_object", "ty_world_object", "tz_world_object")
TURN = ("qw_world_object", "qx_world_object", "qy_world_object", "qz_world_object")
EDGES = ("scale_x", "scale_y", "scale_z")
UNUSABLE = "Boxer's answer cannot be used."
log = logging.getLogger("partsdesk")


class _Box(NamedTuple):
    """Metres from the camera, in a world where z points up. The columns of `axes` are the directions of its edges."""

    center: np.ndarray
    axes: np.ndarray
    edges: np.ndarray

    @property
    def upright(self) -> int:
        """Which of its three edges is the height."""
        return int(np.abs(self.axes[2]).argmax())

    def lines(self) -> tuple[np.ndarray, ...]:
        """Its lower and upper face, and the four edges between them."""
        signs = np.stack(np.meshgrid(*[(-0.5, 0.5)] * 3, indexing="ij"), axis=-1)
        faces = np.moveaxis(self.center + (signs * self.edges) @ self.axes.T, self.upright, 0)
        lower, upper = (np.array([face[0, 0], face[0, 1], face[1, 1], face[1, 0]]) for face in faces)
        return lower, upper, *(np.array(ends) for ends in zip(lower, upper, strict=True))


def _level(gravity: tuple[float, float, float]) -> np.ndarray:
    """The rotation into a world where gravity points down the z axis."""
    up = -np.array(gravity)
    start = np.array([1.0, 0, 0]) if abs(up[0]) < 0.9 else np.array([0, 1.0, 0])
    x = start - (start @ up) * up
    x /= np.linalg.norm(x)
    return np.array([x, np.cross(up, x), up])


def _level_axes(known: CameraPose | None, camera: SurfaceCamera) -> np.ndarray:
    """Which way the camera looks when z points up. Without gravity, the surface is taken as level."""
    if known is None or known.gravity is None:
        return camera.axes
    return _level(known.gravity) @ np.array(known.camera_to_world)[:3, :3]


def _rotation(turn: np.ndarray) -> np.ndarray:
    """The matrix of a rotation that is given as a quaternion."""
    w, x, y, z = turn / np.linalg.norm(turn)
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def _surface_depth(camera: SurfaceCamera, lens: np.ndarray, size: tuple[int, int], outline: np.ndarray,
                   times_larger: float) -> np.ndarray:
    """For each pixel, how far the surface is along the line of sight. Zero, for unknown, on the part itself."""
    height, width = size
    x, y = np.meshgrid(np.arange(width), np.arange(height))
    rays = np.stack([(x - lens[0, 2]) / lens[0, 0], (y - lens[1, 2]) / lens[1, 1], np.ones_like(x, float)], axis=-1)
    falling = -(rays @ camera.axes[2])  # how much each line of sight goes down
    depth = np.divide(camera.position[2] * times_larger, falling, out=np.zeros_like(falling), where=falling > 0)
    part = np.zeros(size, np.uint8)
    cv2.fillPoly(part, [np.int32(np.rint(outline))], 1)
    part = cv2.dilate(part, np.ones((PART_EDGE, PART_EDGE), np.uint8))
    return np.where((depth < FAR) & (part == 0), depth, 0).astype(np.uint16)


def _write_question(work: Path, view: PartView, camera: SurfaceCamera, axes: np.ndarray) -> None:
    frames, found = work / SCENE / "frames", work / "out" / SCENE
    for folder in (*(frames / name for name in ("color", "depth", "intrinsic", "pose")), found):
        folder.mkdir(parents=True)
    height, width = view.photo.shape[:2]
    share, outline = min(PHOTO_EDGE / max(height, width), 1), np.array(view.outline)
    photo, lens = resized(view.photo, share), np.diag([share, share, 1]) @ camera.lens
    depth = _surface_depth(camera, lens, photo.shape[:2], outline * share,
                           TOLD_DISTANCE / np.linalg.norm(camera.position))
    pose = np.eye(4)
    pose[:3, :3] = axes  # Boxer counts from the first camera, so its place does not matter
    (frames / "color" / f"{FRAME}.png").write_bytes(encode_png(photo))
    (frames / "depth" / f"{FRAME}.png").write_bytes(encode_png(depth))
    np.savetxt(frames / "intrinsic" / "intrinsic_color.txt", lens)
    np.savetxt(frames / "pose" / f"{FRAME}.txt", pose)
    stretched = outline * (MODEL_EDGE / width, MODEL_EDGE / height)  # Boxer stretches every photo to a square
    corners = ",".join(f"{value:.2f}" for value in (*stretched.min(axis=0), *stretched.max(axis=0)))
    (found / "owl_2dbbs.csv").write_text(
        f"{FOUND_HEADER}\n{FRAME},{FRAME},rgb,photo,{MODEL_EDGE},{MODEL_EDGE},{corners},part,0,0,1\n", encoding="utf-8")


def _read_table(table: Path) -> list[dict[str, float]]:
    if not table.is_file() or table.stat().st_size > MAX_ANSWER:
        raise SizeUnavailable(UNUSABLE)
    try:
        with table.open(encoding="utf-8", newline="") as file:
            return [{name: float(row[name]) for name in (*CENTER, *TURN, *EDGES, "prob")}
                    for row in csv.DictReader(file)]
    except (OSError, ValueError, TypeError, KeyError, csv.Error):  # not a number, too short, or another table
        raise SizeUnavailable(UNUSABLE) from None


def _read_answer(table: Path) -> _Box:
    rows = _read_table(table)
    if not rows:
        raise SizeUnavailable("Boxer found no clear box around the part.")
    best = max(rows, key=lambda row: row["prob"])
    center, turn, edges = (np.array([best[name] for name in names]) for names in (CENTER, TURN, EDGES))
    if not np.isfinite([*center, *turn, *edges]).all() or not turn.any() or edges.min() <= 0 \
            or np.abs([*center, *edges]).max() * MM_PER_M > FAR:
        raise SizeUnavailable(UNUSABLE)
    return _Box(center, _rotation(turn), edges)


def _in_photo(line: np.ndarray, lens: np.ndarray, axes: np.ndarray) -> np.ndarray:
    seen = line @ axes @ lens.T
    if seen[:, 2].min() <= 0:  # behind the camera
        raise SizeUnavailable(UNUSABLE)
    return seen[:, :2] / seen[:, 2:]


def _stop(process: subprocess.Popen) -> None:
    """Ends Boxer and whatever it started itself."""
    with contextlib.suppress(ProcessLookupError, PermissionError):  # nothing of it is left
        os.killpg(process.pid, signal.SIGKILL)
    process.wait()


def _last_words(printed: Path) -> str:
    with printed.open("rb") as file:
        file.seek(max(printed.stat().st_size - MAX_LOGGED, 0))
        return file.read().decode("utf-8", "replace")


class BoxerEstimator:
    def __init__(self, folder: Path, python: Path, time_limit: float = TIME_LIMIT) -> None:
        # Not resolved: the Python of a virtual environment is a link, and only works under its own name.
        self._folder, self._python, self._time_limit = folder.absolute(), python.absolute(), time_limit

    def estimate(self, view: PartView) -> SizeEstimate:
        ruler = read_ruler(view)
        if ruler.camera is None:
            raise SizeUnavailable("The photo does not show the focal length. Hold the camera at an angle.")
        axes = _level_axes(view.facts.camera, ruler.camera)
        with tempfile.TemporaryDirectory(prefix="partsdesk-", ignore_cleanup_errors=True) as name:
            work = Path(name)
            _write_question(work, view, ruler.camera, axes)
            self._run(work)
            box = _read_answer(work / "out" / SCENE / "boxer_3dbbs.csv")
        edges = box.edges * MM_PER_M * np.linalg.norm(ruler.camera.position) / TOLD_DISTANCE
        length, width = sorted(np.delete(edges, box.upright).tolist(), reverse=True)
        lines = [_in_photo(line, ruler.camera.lens, axes) for line in box.lines()]
        if overlap(cv2.convexHull(np.float32(np.vstack(lines)))[:, 0], np.array(view.outline)) < MIN_OVERLAP:
            raise SizeUnavailable(UNUSABLE)
        return SizeEstimate(Shape.BOX, length, width, float(edges[box.upright]), f"Boxer, {ruler.method}",
                            (*map(as_line, lines), as_line(ruler.corners)))

    def _run(self, work: Path) -> None:
        """Our settings hold secrets, so Boxer does not get them. What it prints goes to a file, which can be long."""
        command = [str(self._python), BOXER_PROGRAM, "--input", str(work / SCENE), "--output_dir", str(work / "out"),
                   "--labels=part", "--cache2d", "--skip_viz", "--force_cpu"]
        environment, printed = {"PATH": os.defpath, "HOME": str(work), "TMPDIR": str(work)}, work / "printed.txt"
        try:
            with printed.open("wb") as output:
                process = subprocess.Popen(command, cwd=self._folder, env=environment,  # noqa: S603
                                           stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT,
                                           start_new_session=True)
        except OSError as error:
            log.warning("Boxer could not be started: %s", error)
            raise SizeUnavailable("Boxer could not be started.") from None
        try:
            code = process.wait(self._time_limit)
        except subprocess.TimeoutExpired:
            raise SizeUnavailable("Boxer took too long.") from None
        finally:
            _stop(process)
        if code:
            log.warning("Boxer stopped with exit code %s: %r", code, _last_words(printed))
            raise SizeUnavailable("Boxer stopped with an error.")
