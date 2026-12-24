"""A stand-in for the exported part model. It answers in the real model's format, for objects a test describes."""
from __future__ import annotations

from types import SimpleNamespace

import cv2
import numpy as np

from partsdesk.vision.prompts import PART_NAMES, PLATE_NAMES

NAMES = (*PART_NAMES, *PLATE_NAMES)
CANDIDATES, MASKS, MASK_EDGE, SHRINK = 8400, 32, 160, 4


class FakeSession:
    """Each object is ({name: score}, box, shape). Boxes are pixels of the 640 x 640 model input."""

    def __init__(self, *objects: tuple[dict[str, float], tuple[int, int, int, int], str], names: object = None) -> None:
        self._objects, self.seen = objects, None
        self._names = dict(enumerate(NAMES)) if names is None else names

    def get_modelmeta(self) -> SimpleNamespace:
        return SimpleNamespace(custom_metadata_map={"names": str(self._names), "task": "segment"})

    def run(self, _: object, feeds: dict[str, np.ndarray]) -> list[np.ndarray]:
        self.seen = feeds["images"]
        rows = np.zeros((4 + len(NAMES) + MASKS, CANDIDATES), np.float32)
        masks = np.full((MASKS, MASK_EDGE, MASK_EDGE), -8, np.float32)
        for index, (scores, (x1, y1, x2, y2), shape) in enumerate(self._objects):
            rows[:4, index] = (x1 + x2) / 2, (y1 + y2) / 2, x2 - x1, y2 - y1
            for name, score in scores.items():
                rows[4 + NAMES.index(name), index] = score
            rows[4 + len(NAMES) + index, index] = 1
            box = tuple(value // SHRINK for value in (x1, y1, x2, y2))
            if shape == "round":
                center, axes = ((box[0] + box[2]) // 2, (box[1] + box[3]) // 2), ((box[2] - box[0]) // 2,) * 2
                cv2.ellipse(masks[index], center, axes, 0, 0, 360, 8, -1)
            elif shape == "box":
                masks[index, box[1]:box[3], box[0]:box[2]] = 8
        return [rows[None], masks[None]]
