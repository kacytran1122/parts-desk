"""Bounded CPU OCR. One shared RapidOCR engine, serialized by a lock."""
from __future__ import annotations

import sys
import threading
from collections.abc import Iterable
from itertools import batched
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from rapidocr_onnxruntime import RapidOCR

_lock = threading.Lock()
_engine = None
READER = "RapidOCR"
MIN_CONFIDENCE = 0.75
LINE_HEIGHT, MIN_LINE_WIDTH = 48, 320  # pixels; every line is enlarged or shrunk to this before it is read
LINES_AT_ONCE = 6  # the reader pads them all to the longest one
MAX_TEXT_WIDTH = 30_000  # pixels, all lines of a picture together; a training certificate has less than 2,500


class TooMuchText(Exception):
    """Reading it all could take a minute, because small print is enlarged a lot."""


def text_width(lines: Iterable[np.ndarray]) -> float:
    """How much there is to read, in pixels. The time and the memory for it grow with this number."""
    widths = sorted(max(MIN_LINE_WIDTH, LINE_HEIGHT * line.shape[1] / line.shape[0]) for line in lines)
    return sum(len(together) * together[-1] for together in batched(widths, LINES_AT_ONCE))


def _start_engine() -> RapidOCR:
    from rapidocr_onnxruntime import RapidOCR

    class BoundedOCR(RapidOCR):
        def get_crop_img_list(self, *found: object) -> list[np.ndarray]:
            lines = super().get_crop_img_list(*found)
            if text_width(lines) > MAX_TEXT_WIDTH:
                raise TooMuchText
            return lines

    return BoundedOCR(intra_op_num_threads=2, inter_op_num_threads=1)


def read_lines(image: np.ndarray) -> tuple[tuple[str, float], ...]:
    """The lines that were read, with how sure the reader was. Far too much small print counts as unreadable."""
    global _engine
    with _lock:
        if _engine is None:
            _engine = _start_engine()
        try:
            result, _ = _engine(image)
        except TooMuchText:
            return ()
    return tuple((str(text), round(float(score), 3)) for _, text, score in (result or []))


def confident(lines: tuple[tuple[str, float], ...]) -> tuple[str, ...]:
    return tuple(text for text, score in lines if score >= MIN_CONFIDENCE)


def warm() -> None:
    read_lines(np.full((64, 256, 3), 255, dtype=np.uint8))


if __name__ == "__main__":  # pragma: no cover - devcontainer prewarm hook
    if "--warm" in sys.argv:
        warm()
