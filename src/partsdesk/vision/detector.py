"""Finds parts and data plates in a photo with YOLOE-26, exported to ONNX. CPU only.

The model finds metal parts fairly well and names them badly, so a name is only a hint.
"""
from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NamedTuple

import cv2
import numpy as np

from partsdesk.vision.images import resized
from partsdesk.vision.prompts import PART_NAMES, PLATE_NAMES
from partsdesk.vision.template import Box

NAMES = (*PART_NAMES, *PLATE_NAMES)
MODEL_NAME = "YOLOE-26"
MODEL_EDGE = 640
PADDING_GREY = 114
MIN_SCORE = 0.15  # low, because a missed part is worse than a wrong one: the inspector sees what was outlined
MAX_OBJECTS = 20  # the clearest ones are kept
SAME_OBJECT_OVERLAP = 0.6
PLATE_MARGIN = 0.1  # the photo is meant to show a part, so a plate name has to be clearly stronger
BOX_VALUES = 4  # each candidate is a box, one score per name, and the numbers that build its mask
NAME_COLUMNS = slice(BOX_VALUES, BOX_VALUES + len(NAMES))


class DetectorError(RuntimeError):
    """The part model cannot be used. The message is for whoever runs the server."""


@dataclass(frozen=True)
class Detection:
    name: str
    score: float
    box: Box
    outline: tuple[tuple[float, float], ...]


class Detections(NamedTuple):
    """Clearest first. Empty when the model saw nothing."""

    parts: tuple[Detection, ...]
    plates: tuple[Detection, ...]


class _View(NamedTuple):
    """How a photo was placed on the model's square input."""

    scale: float
    left: int
    top: int
    width: int
    height: int

    def to_photo(self, points: np.ndarray) -> np.ndarray:
        moved = (np.asarray(points, np.float64) - (self.left, self.top)) / self.scale
        return np.clip(moved, 0, (self.width, self.height))


def _model_input(photo: np.ndarray) -> tuple[np.ndarray, _View]:
    height, width = photo.shape[:2]
    scale = MODEL_EDGE / max(height, width)
    small = resized(photo, scale)
    left, top = (MODEL_EDGE - small.shape[1]) // 2, (MODEL_EDGE - small.shape[0]) // 2
    square = np.full((MODEL_EDGE, MODEL_EDGE, 3), PADDING_GREY, np.uint8)
    square[top:top + small.shape[0], left:left + small.shape[1]] = small
    rgb = square[:, :, ::-1].transpose(2, 0, 1)[None]
    return np.ascontiguousarray(rgb, np.float32) / 255, _View(scale, left, top, width, height)


def _corners(center_box: np.ndarray) -> np.ndarray:
    (x, y), (width, height) = center_box[:2], center_box[2:]
    return np.array([[x - width / 2, y - height / 2], [x + width / 2, y + height / 2]])


def _outline(mask: np.ndarray, corners: np.ndarray) -> np.ndarray | None:
    """The edge of the object's mask inside its box."""
    (x1, y1), (x2, y2) = np.clip(np.rint(corners), 0, MODEL_EDGE).astype(int)
    shape = cv2.resize(mask, (MODEL_EDGE, MODEL_EDGE), interpolation=cv2.INTER_LINEAR) > 0
    inside = np.zeros_like(shape)
    inside[y1:y2, x1:x2] = shape[y1:y2, x1:x2]
    edges, _ = cv2.findContours(inside.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    largest = max(edges, key=cv2.contourArea, default=None)
    return largest[:, 0] if largest is not None and cv2.contourArea(largest) > 0 else None


def _preference(scores: np.ndarray) -> np.ndarray:
    """How strongly each name is preferred. Names that are too weak are out."""
    is_part = np.arange(len(NAMES)) < len(PART_NAMES)
    preference = scores - np.where(is_part, 0, PLATE_MARGIN)
    return np.where(preference >= MIN_SCORE, preference, -1)


def _distinct(candidates: np.ndarray) -> np.ndarray:
    """The strongest candidate for each object, so one object has one name. Strongest first."""
    strong = candidates[candidates[:, NAME_COLUMNS].max(axis=1) >= MIN_SCORE]
    boxes = np.column_stack([strong[:, :2] - strong[:, 2:4] / 2, strong[:, 2:4]])
    chosen = cv2.dnn.NMSBoxes(boxes.tolist(), _preference(strong[:, NAME_COLUMNS]).max(axis=1).tolist(), 0,
                              SAME_OBJECT_OVERLAP)
    return strong[np.array(chosen, dtype=int).ravel()[:MAX_OBJECTS]]


def _detection(row: np.ndarray, masks: np.ndarray, view: _View) -> Detection | None:
    """None without an outline. The real model has always given one, and a box in its place would be measured."""
    corners, scores = _corners(row[:BOX_VALUES]), row[NAME_COLUMNS]
    best = int(_preference(scores).argmax())
    # Prefer the geometric description when both labels are strong and nearly tied.
    if NAMES[best] == "cup":
        cylinder = max((i for i, name in enumerate(NAMES) if PART_NAMES.get(name) == "cylinder"),
                       key=lambda i: scores[i])
        if scores[cylinder] >= 0.8 and scores[best] - scores[cylinder] <= 0.05:
            best = cylinder
    mask = np.tensordot(row[NAME_COLUMNS.stop:], masks, axes=1).astype(np.float32)
    x1, y1, x2, y2 = np.rint(view.to_photo(corners)).astype(int).ravel().tolist()
    edge = _outline(mask, corners)
    if edge is None:
        return None
    outline = tuple((x, y) for x, y in view.to_photo(edge).tolist())
    return Detection(NAMES[best], float(scores[best]), (x1, y1, x2, y2), outline)


class PartDetector:
    def __init__(self, session: Any) -> None:  # noqa: ANN401 - an onnxruntime session, or a stand-in in tests
        try:
            names = ast.literal_eval(session.get_modelmeta().custom_metadata_map["names"])
            expected = tuple(names[index] for index in range(len(NAMES))) == NAMES and len(names) == len(NAMES)
        except (KeyError, ValueError, SyntaxError, TypeError):
            expected = False
        if not expected:
            raise DetectorError("This is not the Parts Desk part model. Run scripts/export_part_model.py again.")
        self._session = session

    @classmethod
    def load(cls, path: Path) -> PartDetector:
        import onnxruntime

        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads, options.inter_op_num_threads = 2, 1
        try:
            session = onnxruntime.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])
        except Exception as error:  # onnxruntime has no common base class for its load errors
            raise DetectorError(f"The part model {path.name} could not be loaded.") from error
        return cls(session)

    def detect(self, photo: np.ndarray) -> Detections:
        blob, view = _model_input(photo)
        rows, masks = self._session.run(["output0", "output1"], {"images": blob})
        objects = (_detection(row, masks[0], view) for row in _distinct(rows[0].T))
        found = sorted(filter(None, objects), key=lambda item: item.score, reverse=True)
        return Detections(tuple(item for item in found if item.name in PART_NAMES),
                          tuple(item for item in found if item.name in PLATE_NAMES))
