"""The built-in training photos. A photo of the part comes with what a phone could send along."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from partsdesk.geometry.base import PhotoFacts
from partsdesk.inputs.upload import parse_camera

FOLDER = Path(__file__).resolve().parents[1] / "static" / "fixtures"


@dataclass(frozen=True)
class TrainingPhoto:
    data: bytes
    facts: PhotoFacts


def _facts(path: Path) -> PhotoFacts:
    if not path.is_file():
        return PhotoFacts()
    known = json.loads(path.read_text(encoding="utf-8"))
    return PhotoFacts(parse_camera(json.dumps(known["camera"])), known["qr_width_mm"])


def read_training_photo(file_name: str) -> TrainingPhoto:
    """`file_name` is one of our own names, never a user's text."""
    path = FOLDER / file_name
    return TrainingPhoto(path.read_bytes(), _facts(path.with_suffix(".json")))
