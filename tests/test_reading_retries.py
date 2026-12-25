"""Retries must use evidence from the image and preserve the original pixels."""
import cv2
import numpy as np
import pytest
from bench_scene import training_scene
from make_fixtures import tag

from partsdesk.vision import certificate
from partsdesk.vision.qr import TagReading, find_tags


@pytest.mark.parametrize(("second", "expected"), [("00001", "00001"), ("00007", None), ("O0001", None)])
def test_serial_retries_need_two_matching_numeric_reads(monkeypatch, second, expected) -> None:
    page = np.full((780, 1200, 3), 255, np.uint8)
    answers = iter(["O0001", "00001", second])
    monkeypatch.setattr(certificate, "read_lines", lambda _: [(f"10 SERIAL NUMBER: {next(answers)}", 0.95)])
    result = certificate.read_block(page, certificate.BLOCK_10_SERIAL, certificate.SERIAL_LINE)
    assert result.text == expected
    assert result.crop_png == certificate.encode_png(certificate.crop(page, certificate.BLOCK_10_SERIAL, pad=12))


def test_oblique_jpeg_tag_at_native_resolution() -> None:
    label = cv2.cvtColor(np.asarray(tag("42064")), cv2.COLOR_RGB2BGR)
    scene = training_scene(label, "1856M94P01", "42064").seen_from(0, -192, 110)
    image = cv2.imencode(".jpg", scene.draw(), [cv2.IMWRITE_JPEG_QUALITY, 88])[1]
    (found,), _ = find_tags(cv2.imdecode(image, cv2.IMREAD_COLOR))
    assert found.tag == TagReading("1856M94P01", "42064")
