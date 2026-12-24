from __future__ import annotations

from collections.abc import Callable
from functools import cache
from pathlib import Path

import cv2
import numpy as np
import pytest

from partsdesk.rules import GE_FOOTER_RULE
from partsdesk.service import InspectionService
from partsdesk.storage.evidence import EvidenceStore
from partsdesk.vision.certificate import CertificateReading, read_certificate
from partsdesk.vision.images import encode_png
from partsdesk.vision.template import BLOCK_10_SERIAL

FIXTURES = Path(__file__).resolve().parents[1] / "src/partsdesk/static/fixtures"


# Reading a photo is slow and always gives the same answer, so each training photo is read once per run.
read_certificate_once = cache(read_certificate)


class Clock:
    def __init__(self, start: float = 1_000_000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture
def fixture_bytes() -> Callable[[str], bytes]:
    return lambda name: (FIXTURES / f"{name}.png").read_bytes()


@pytest.fixture
def certificate(fixture_bytes) -> Callable[..., CertificateReading]:
    """What the reader sees on a training certificate, optionally with block 10 covered."""
    def read(name: str, hide_block_10: bool = False) -> CertificateReading:
        photo = fixture_bytes(name)
        if hide_block_10:
            image = cv2.imdecode(np.frombuffer(photo, np.uint8), cv2.IMREAD_COLOR)
            x1, y1, x2, y2 = BLOCK_10_SERIAL
            image[y1:y2, x1:x2] = 255
            photo = encode_png(image)
        return read_certificate_once(photo)

    return read


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def service(tmp_path: Path, clock: Clock) -> InspectionService:
    return InspectionService(
        db_path=tmp_path / "parts-desk.sqlite3",
        evidence=EvidenceStore(tmp_path / "evidence"),
        rule=GE_FOOTER_RULE,
        clock=clock,
        certificate_reader=read_certificate_once,
    )
