"""A stand-in for the exported part model. It answers in the real model's format, for objects a test describes."""
from __future__ import annotations

from types import SimpleNamespace

import cv2
import numpy as np
from bench_scene import training_scene
from make_fixtures import NOTICE_PART, SERIAL

from partsdesk.geometry.qr_scale_estimator import QrScaleEstimator
from partsdesk.inputs.training import read_training_photo
from partsdesk.vision.detector import PartDetector
from partsdesk.vision.images import decode_image
from partsdesk.vision.part_photo import PartPhotoReader
from partsdesk.vision.prompts import PART_NAMES, PLATE_NAMES

NAMES = (*PART_NAMES, *PLATE_NAMES)
CANDIDATES, MASKS, MASK_EDGE, SHRINK = 8400, 32, 160, 4
INPUT_EDGE = 640
SURE = 8  # the mask value of a point that surely belongs to the object
SeenByModel = tuple[dict[str, float], tuple[int, int, int, int], str | np.ndarray]


def seen(name: str, outline: np.ndarray, photo: np.ndarray, score: float = 0.6) -> SeenByModel:
    """An object the model recognizes, given by its outline in a photo."""
    height, width = photo.shape[:2]
    scale = INPUT_EDGE / max(height, width)
    points = np.asarray(outline) * scale + ((INPUT_EDGE - width * scale) / 2, (INPUT_EDGE - height * scale) / 2)
    (x1, y1), (x2, y2) = np.rint(points.min(axis=0)).astype(int), np.rint(points.max(axis=0)).astype(int)
    return {name: score}, (x1, y1, x2, y2), points


class FakeSession:
    """Each object is ({name: score}, box, shape). Boxes are pixels of the 640 x 640 model input.

    The shape is "round", "box", "no mask", or an outline in the same pixels.
    """

    def __init__(self, *objects: SeenByModel, names: object = None) -> None:
        self._objects, self.seen = objects, None
        self._names = dict(enumerate(NAMES)) if names is None else names

    def get_modelmeta(self) -> SimpleNamespace:
        return SimpleNamespace(custom_metadata_map={"names": str(self._names), "task": "segment"})

    def run(self, _: object, feeds: dict[str, np.ndarray]) -> list[np.ndarray]:
        self.seen = feeds["images"]
        rows = np.zeros((4 + len(NAMES) + MASKS, CANDIDATES), np.float32)
        masks = np.full((MASKS, MASK_EDGE, MASK_EDGE), -SURE, np.float32)
        for index, (scores, (x1, y1, x2, y2), shape) in enumerate(self._objects):
            rows[:4, index] = (x1 + x2) / 2, (y1 + y2) / 2, x2 - x1, y2 - y1
            for name, score in scores.items():
                rows[4 + NAMES.index(name), index] = score
            rows[4 + len(NAMES) + index, index] = 1
            box = tuple(value // SHRINK for value in (x1, y1, x2, y2))
            if isinstance(shape, np.ndarray):
                masks[index] = self._soft_mask(shape)
            elif shape == "round":
                center, axes = ((box[0] + box[2]) // 2, (box[1] + box[3]) // 2), ((box[2] - box[0]) // 2,) * 2
                cv2.ellipse(masks[index], center, axes, 0, 0, 360, SURE, -1)
            elif shape == "box":
                masks[index, box[1]:box[3], box[0]:box[2]] = SURE
        return [rows[None], masks[None]]

    @staticmethod
    def _soft_mask(outline: np.ndarray) -> np.ndarray:
        """Like the real model's masks, the value falls slowly across the edge, which places it between two points."""
        inside = np.zeros((INPUT_EDGE, INPUT_EDGE), np.float32)
        cv2.fillPoly(inside, [np.int32(np.rint(cv2.convexHull(np.float32(outline))))], 1)
        return (cv2.resize(inside, (MASK_EDGE, MASK_EDGE), interpolation=cv2.INTER_AREA) - 0.5) * 2 * SURE


def training_part_reader() -> PartPhotoReader:
    """Sees the bushing and the plate of the training photo, without the real part model."""
    photo, tag = (decode_image(read_training_photo(name).data) for name in ("part.jpg", "tag.png"))
    scene = training_scene(tag, NOTICE_PART, SERIAL)
    _, plate = (np.pad(sheet.corners(), ((0, 0), (0, 1))) for sheet in scene.sheets)  # both lie on the table
    session = FakeSession(seen("metal cylinder", scene.camera.project(scene.bushing.rims()), photo),
                          seen("metal plate with text", scene.camera.project(plate), photo))
    return PartPhotoReader(PartDetector(session), QrScaleEstimator())
