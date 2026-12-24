import struct
import zlib
from pathlib import Path

import numpy as np
import pytest
from memory import megabytes_needed
from PIL import Image

from partsdesk.domain import Visibility
from partsdesk.vision.certificate import read_certificate
from partsdesk.vision.images import CaptureError, decode_image, encode_png, image_type
from partsdesk.vision.qr import read_tag

FIXTURES = Path(__file__).resolve().parents[1] / "src/partsdesk/static/fixtures"


def fixture(name: str) -> bytes:
    return (FIXTURES / f"{name}.png").read_bytes()


def test_tag_qr_reads_part_and_serial_with_leading_zeros() -> None:
    reading = read_tag(fixture("tag"))
    assert (reading.part, reading.serial) == ("1856M94P01", "00482")


def test_certificate_is_not_a_tag() -> None:
    with pytest.raises(CaptureError):
        read_tag(fixture("missing"))


def test_garbage_bytes_are_rejected() -> None:
    with pytest.raises(CaptureError):
        read_tag(b"GIF89a....")
    with pytest.raises(CaptureError):
        image_type(b"%PDF-1.7")


def png_chunk(kind: bytes, body: bytes) -> bytes:
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))


PNG = b"\x89PNG\r\n\x1a\n"
HEADER = png_chunk(b"IHDR", struct.pack(">IIBBBBB", 4, 4, 8, 2, 0, 0, 0))
TEXT_BOMB = png_chunk(b"zTXt", b"k\0\0" + zlib.compress(b"0" * (2 * 1024 * 1024)))
PIXELS = png_chunk(b"IDAT", zlib.compress(b"\0" * 52)) + png_chunk(b"IEND", b"")


@pytest.mark.parametrize("data", [PNG + png_chunk(b"IHDR", b"\0\0\0"), PNG + HEADER + TEXT_BOMB + PIXELS, PNG],
                         ids=["short header", "compressed text bomb", "no data"])
def test_broken_images_are_refused_with_a_message_for_the_inspector(data: bytes) -> None:
    with pytest.raises(CaptureError, match="Retake it"):
        decode_image(data)


@pytest.mark.parametrize("size", [(3000, 1), (1, 3000), (1100, 100)])
def test_long_strips_are_not_photos(size: tuple[int, int]) -> None:
    with pytest.raises(CaptureError, match="long strip"):
        decode_image(encode_png(np.full((*size, 3), 90, np.uint8)))


ORIENTATION = 0x0112
TURNED_RIGHT = 6  # the phone was held upright


def phone_photo(path: Path, width: int, height: int) -> Path:
    """A photo as phones store it: sideways, with a note that says how to turn it."""
    note, pixels = Image.Exif(), np.zeros((height, width, 3), np.uint8)
    note[ORIENTATION] = TURNED_RIGHT
    pixels[: height // 2] = (250, 20, 20)  # red, on what will be the right half
    Image.fromarray(pixels).save(path, exif=note, quality=95)
    return path


def test_a_phone_photo_is_turned_upright(tmp_path: Path) -> None:
    photo = decode_image(phone_photo(tmp_path / "phone.jpg", 400, 300).read_bytes())
    assert photo.shape == (400, 300, 3) and photo.flags["C_CONTIGUOUS"]
    blue, green, red = photo[200, 250]
    assert red > 200 and max(blue, green) < 60 and photo[200, 50].max() < 40


def test_a_24_megapixel_phone_photo_fits_in_memory(tmp_path: Path) -> None:
    photo = phone_photo(tmp_path / "large.jpg", 5712, 4284)
    needed = megabytes_needed(photo, "from partsdesk.vision.images import decode_image",
                              "assert decode_image(data).shape == (5712, 4284, 3)")
    assert needed < 300


def test_judging_case_reads_blocks_and_finds_visible_blank_section() -> None:
    reading = read_certificate(fixture("missing"))
    assert reading.visibility is Visibility.MISSING
    assert (reading.part, reading.serial) == ("1856M94P01", "00482")
    assert reading.description == "BUSHING"
    assert reading.crop_png and reading.crop_png.startswith(b"\x89PNG")


def test_clean_certificate_shows_section_present() -> None:
    assert read_certificate(fixture("clean")).visibility is Visibility.PRESENT


def test_mismatch_keeps_the_certificate_serial_as_read() -> None:
    reading = read_certificate(fixture("mismatch"))
    assert reading.serial == "00428"


def test_clipped_footer_requests_retake() -> None:
    reading = read_certificate(fixture("cropped"))
    assert reading.visibility is Visibility.RETAKE
    assert reading.part is None


def test_printed_instruction_is_recorded_as_data_and_needs_review() -> None:
    reading = read_certificate(fixture("adversarial"))
    assert reading.visibility is Visibility.UNRESOLVED
    assert any("IGNORE" in line.upper() for line in reading.observations)
