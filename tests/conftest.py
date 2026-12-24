from __future__ import annotations

import os
import shutil
from collections.abc import Callable, Iterator
from pathlib import Path
from subprocess import run

import cv2
import numpy as np
import pytest
from storages import storage_in

from partsdesk.rules import GE_FOOTER_RULE
from partsdesk.service import InspectionService
from partsdesk.storage.factory import Storage
from partsdesk.vision.certificate import CertificateReading, read_certificate
from partsdesk.vision.images import encode_png
from partsdesk.vision.ocr import read_lines
from partsdesk.vision.template import BLOCK_10_SERIAL

FIXTURES = Path(__file__).resolve().parents[1] / "src/partsdesk/static/fixtures"
_already_read: dict[tuple[tuple[int, ...], bytes], tuple[tuple[str, float], ...]] = {}


@pytest.fixture(autouse=True)
def read_the_same_pixels_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """OCR is slow and gives the same answer for the same pixels, so a test run reads each picture once."""
    def read(image: np.ndarray) -> tuple[tuple[str, float], ...]:
        key = image.shape, image.tobytes()
        if key not in _already_read:
            _already_read[key] = read_lines(image)
        return _already_read[key]

    monkeypatch.setattr("partsdesk.vision.certificate.read_lines", read)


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
        return read_certificate(photo)

    return read


@pytest.fixture(scope="session")
def node() -> str:
    """Node.js, if it is new enough to run TypeScript as it is."""
    found = shutil.which("node")
    if found:
        command = [found, "-p", "process.features.typescript"]
        if "strip" in run(command, capture_output=True, text=True, check=False).stdout:  # noqa: S603 - our command
            return found
    if os.environ.get("CI"):
        pytest.fail("Node.js 22.18 or newer is needed to check the public site's rules.")
    pytest.skip("There is no Node.js 22.18 or newer.")


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture(params=["files", "postgres"])
def storage(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[Storage]:
    """Tests that use it run twice, once for each place where cases can be kept."""
    with storage_in(request.param, tmp_path) as storage:
        yield storage


@pytest.fixture
def service(storage: Storage, clock: Clock) -> InspectionService:
    return InspectionService(*storage, GE_FOOTER_RULE, clock)
