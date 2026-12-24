"""The front end is tested with recorded answers of the server. Here they are compared with the real service."""
from __future__ import annotations

import json
from itertools import count
from pathlib import Path
from uuid import UUID

import numpy as np
import pytest
from bench_scene import training_scene
from make_fixtures import NOTICE_PART, SERIAL
from part_model import FakeSession, seen

from partsdesk.config import Settings
from partsdesk.domain import CaptureKind, CaptureSource
from partsdesk.geometry.qr_scale_estimator import QrScaleEstimator
from partsdesk.inputs.training import read_training_photo
from partsdesk.report import to_json
from partsdesk.rules import GE_FOOTER_RULE
from partsdesk.service import InspectionService
from partsdesk.storage.factory import open_storage
from partsdesk.vision.detector import PartDetector
from partsdesk.vision.images import decode_image
from partsdesk.vision.part_photo import PartPhotoReader

ANSWERS = Path(__file__).resolve().parents[1] / "frontend/tests/answers.json"
PHOTOS = {CaptureKind.TAG: "tag.png", CaptureKind.CERTIFICATE: "mismatch.png", CaptureKind.PART: "part.jpg"}


def part_reader() -> PartPhotoReader:
    """Sees the bushing and the plate of the training photo, without the real part model."""
    photo, tag = (decode_image(read_training_photo(name).data) for name in ("part.jpg", "tag.png"))
    scene = training_scene(tag, NOTICE_PART, SERIAL)
    _, plate = (np.pad(sheet.corners(), ((0, 0), (0, 1))) for sheet in scene.sheets)  # both lie on the table
    session = FakeSession(seen("metal cylinder", scene.camera.project(scene.bushing.rims()), photo),
                          seen("metal plate with text", scene.camera.project(plate), photo))
    return PartPhotoReader(PartDetector(session), QrScaleEstimator())


def whole_inspection(folder: Path) -> dict[str, dict]:
    """What the server answers from the first step to the last, when the certificate has another serial number."""
    service = InspectionService(*open_storage(Settings(folder)), GE_FOOTER_RULE, part_reader=part_reader(),
                                clock=lambda: 1_750_000_000.0)
    answers = {"opened": service.open_inspection("inspector")}
    key = answers["opened"].inspection.id
    for kind, name in PHOTOS.items():
        photo = read_training_photo(name)
        waiting = service.capture(key, kind, photo.data, CaptureSource.FIXTURE, photo.facts)
        answers |= {f"{kind}_waiting": waiting,
                    f"{kind}_confirmed": service.confirm(key, waiting.inspection.active_capture_id)}
    return {step: to_json(snapshot) for step, snapshot in answers.items()}


class Score(float):
    """How sure a reader is. It differs a little from one kind of processor to the next."""

    def __eq__(self, other: object) -> bool:
        return isinstance(other, float) and abs(self - other) < 0.02


def comparable(item: dict) -> dict:
    """What every computer answers alike. A text reader's letters and the bytes of a PNG file can differ a little."""
    return item | {name: bool(item[name]) for name in ("crop_sha256", "observations", "text") if name in item}


def test_the_front_end_is_tested_with_real_server_answers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    numbers = count(1)
    monkeypatch.setattr("uuid.uuid4", lambda: UUID(int=next(numbers) << 96))
    now = json.dumps(whole_inspection(tmp_path))
    if not ANSWERS.exists():
        ANSWERS.write_text(json.dumps(json.loads(now), indent=1) + "\n", encoding="utf-8")
        pytest.fail(f"There were no answers to compare with. They are recorded now, in {ANSWERS}.")
    recorded, current = (json.loads(text, object_hook=comparable, parse_float=Score)
                         for text in (ANSWERS.read_text(encoding="utf-8"), now))
    assert recorded == current, f"The server answers differently now. Delete {ANSWERS} and test again to record it."
