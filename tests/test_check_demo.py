"""The check and the endurance test of a public demo, against real servers on this computer."""
from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import check_demo
import crowd_demo
import cv2
import numpy as np
import pytest
import uvicorn
from fastapi import FastAPI
from part_model import training_part_reader
from rapidocr_onnxruntime import RapidOCR

from partsdesk.api.app import create_app
from partsdesk.api.demo import PLACES, create_demo
from partsdesk.config import Settings
from partsdesk.domain import Visibility
from partsdesk.geometry.base import PhotoFacts
from partsdesk.inputs.training import read_training_photo
from partsdesk.vision import certificate
from partsdesk.vision.certificate import CertificateReading
from partsdesk.vision.images import MAX_BYTES, MAX_PIXELS, decode_image
from partsdesk.vision.ocr import MAX_TEXT_WIDTH, read_lines, text_width
from partsdesk.vision.part_photo import PartReading
from partsdesk.vision.qr import TagReading, find_tags


@pytest.fixture
def serve() -> Iterator[Callable[[FastAPI], str]]:
    running: list[tuple[uvicorn.Server, threading.Thread]] = []

    def start(app: FastAPI) -> str:
        server = uvicorn.Server(uvicorn.Config(app, port=0, log_level="error"))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        running.append((server, thread))
        while not server.started:
            assert thread.is_alive(), "the server did not start"
            time.sleep(0.01)
        return f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"

    yield start
    for server, thread in running:
        server.should_exit = True
        thread.join()


def test_a_demo_passes_from_the_first_page_to_the_last_refusal(serve, monkeypatch: pytest.MonkeyPatch,
                                                               capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr("sys.argv", ["check_demo.py", serve(create_demo(part_reader=training_part_reader()))])
    check_demo.main()
    assert "FAILED" not in capsys.readouterr().out


def test_a_demo_that_cannot_see_parts_does_not_pass(serve, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr("sys.argv", ["check_demo.py", serve(create_app(Settings(tmp_path, public_demo=True)))])
    with pytest.raises(SystemExit, match="FAILED part photos"):
        check_demo.main()


def test_the_full_app_is_not_taken_for_a_demo(serve, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    address = serve(create_app(Settings(tmp_path, ops_token="t" * 30)))
    monkeypatch.setattr("sys.argv", ["check_demo.py", address])
    with pytest.raises(SystemExit, match="FAILED"):
        check_demo.main()


def test_the_address_is_needed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.argv", ["check_demo.py"])
    with pytest.raises(SystemExit, match="address"):
        check_demo.main()


@pytest.fixture(scope="module")
def a_reading() -> PartReading:
    return training_part_reader()(read_training_photo("part.jpg").data)


def test_the_crowd_takes_every_place_with_the_largest_photos(serve, a_reading, monkeypatch: pytest.MonkeyPatch,
                                                             capsys: pytest.CaptureFixture[str]) -> None:
    sizes: list[int] = []

    def tag(photo: bytes) -> TagReading:
        sizes.append(len(photo))
        return TagReading("1856M94P01", "00482")

    def paper(photo: bytes) -> CertificateReading:
        sizes.append(len(photo))
        return CertificateReading(Visibility.UNRESOLVED, "Read.", None, None, None, (), None,
                                  footer_lines=(("MW", 0.9),))

    def part(photo: bytes, _: PhotoFacts) -> PartReading:
        sizes.append(len(photo))
        return a_reading

    monkeypatch.setattr("sys.argv", ["crowd_demo.py", serve(create_demo(tag, paper, part))])
    crowd_demo.main()
    assert sizes[:PLACES] == [MAX_BYTES] * PLACES and len(sizes) == PLACES + 1  # and an ordinary photo afterwards
    assert "FAILED" not in capsys.readouterr().out


def test_a_crowd_whose_photos_were_not_read_proves_nothing(serve, a_reading, monkeypatch: pytest.MonkeyPatch) -> None:
    demo = create_demo(lambda photo: TagReading("1856M94P01", "00482"),
                       lambda photo: CertificateReading(Visibility.RETAKE, "Too blurry.", None, None, None, (), None),
                       lambda photo, facts: a_reading)
    monkeypatch.setattr("sys.argv", ["crowd_demo.py", serve(demo)])
    with pytest.raises(SystemExit, match="FAILED"):
        crowd_demo.main()


def test_the_small_print_is_almost_as_much_as_the_reader_accepts(monkeypatch: pytest.MonkeyPatch) -> None:
    """If the reader refused it, the endurance test would prove nothing."""
    widths: list[float] = []
    find_lines = RapidOCR.get_crop_img_list

    def measure(engine: RapidOCR, *found: object) -> list[np.ndarray]:
        lines = find_lines(engine, *found)
        widths.append(text_width(lines))
        return lines[:1]  # that is enough here, and quick

    monkeypatch.setattr(RapidOCR, "get_crop_img_list", measure)
    monkeypatch.setattr(certificate, "read_lines", read_lines)  # not what an earlier test has read
    certificate.read_certificate(cv2.imencode(".png", crowd_demo.small_print())[1].tobytes())
    reference, *fields = widths
    assert reference < 1_000 and len(fields) == 4
    assert min(fields) > MAX_TEXT_WIDTH * 0.6 and max(fields) <= MAX_TEXT_WIDTH, fields


def test_the_largest_photo_has_as_many_pixels_as_are_allowed() -> None:
    height, width = crowd_demo.most_pixels(crowd_demo.page()).shape[:2]
    assert MAX_PIXELS * 0.99 < height * width <= MAX_PIXELS


def test_the_largest_photo_of_a_part_can_still_be_read() -> None:
    photos = [photo for kind, photo in crowd_demo.crowd() if kind == "part"]
    assert photos and {len(photo) for photo in photos} == {MAX_BYTES}
    photo = decode_image(photos[0])
    assert photo.shape[0] * photo.shape[1] > MAX_PIXELS * 0.99
    assert [found.tag.serial for found in find_tags(photo).tags] == ["00482"]
