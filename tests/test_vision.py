import io
import struct
import subprocess
import sys
import zlib
from pathlib import Path

import cv2
import numpy as np
import pytest
from memory import megabytes_needed
from PIL import Image

from partsdesk.domain import Visibility
from partsdesk.vision import ocr
from partsdesk.vision.certificate import read_certificate
from partsdesk.vision.images import MAX_PARTS, MAX_PASSES, CaptureError, decode_image, encode_png, image_type
from partsdesk.vision.ocr import read_lines, text_width
from partsdesk.vision.qr import read_tag
from partsdesk.vision.template import FOOTER_SECTION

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


def jpeg(color: tuple[int, int, int] = (200, 30, 30), **options: object) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (64, 48), color).save(buffer, "JPEG", **options)
    return buffer.getvalue()


def in_passes(number: int, filler: bytes = b"") -> bytes:
    """A progressive photo is stored in passes over the whole picture. This one repeats its last pass."""
    photo = jpeg(progressive=True)
    last = photo[photo.rindex(b"\xff\xda"):-2]
    return photo[:-2] + (filler + last) * (number - photo.count(b"\xff\xda")) + photo[-2:]


def jpeg_part(mark: int, body: bytes) -> bytes:
    return bytes([0xFF, mark]) + struct.pack(">H", len(body) + 2) + body


def with_parts(photo: bytes, *parts: bytes) -> bytes:
    return photo[:2] + b"".join(parts) + photo[2:]


def test_a_progressive_photo_is_read() -> None:
    assert decode_image(jpeg(progressive=True)).shape == decode_image(in_passes(MAX_PASSES)).shape == (48, 64, 3)


@pytest.mark.parametrize("filler", [b"", b"\xff\x01", b"\xff\xff\xff"], ids=["plain", "after a mark", "after filling"])
def test_a_jpeg_that_repeats_its_passes_is_refused(filler: bytes) -> None:
    """Each pass costs the sender 42 bytes. With 25 megapixels, 4 MB of them kept the server busy for 17 minutes."""
    with pytest.raises(CaptureError, match="unusual way"):
        decode_image(in_passes(MAX_PASSES + 1, filler))


NOTES = jpeg_part(0xE1, b"Exif\0\0ab") * MAX_PARTS


@pytest.mark.parametrize("notes", [NOTES, jpeg_part(0xF0, NOTES), b"\xff\xd9" + NOTES],
                         ids=["plain", "inside another part", "after an early end"])
def test_a_jpeg_with_too_many_notes_is_refused(notes: bytes) -> None:
    """Pillow joins them one by one. It also looks for them where libjpeg would stop."""
    with pytest.raises(CaptureError, match="unusual way"):
        decode_image(with_parts(jpeg(), notes))


def test_what_looks_like_a_pass_elsewhere_in_the_file_does_not_count() -> None:
    """Notes can hold a small preview, and some phones add a whole video after the picture."""
    many = b"\xff\xda" * (MAX_PASSES + 1)
    assert decode_image(with_parts(jpeg(), jpeg_part(0xFE, many)) + many).shape == (48, 64, 3)


def test_a_phone_photo_with_a_second_picture_inside_is_read() -> None:
    """iPhones and others store a map of the brightness as a second picture. Pillow calls such a file MPO."""
    buffer = io.BytesIO()
    first, second = Image.new("RGB", (64, 48), (200, 30, 30)), Image.new("RGB", (32, 24), (0, 0, 0))
    first.save(buffer, "MPO", save_all=True, append_images=[second])
    assert Image.open(buffer).format == "MPO"
    photo = decode_image(buffer.getvalue())
    assert photo.shape == (48, 64, 3) and photo[..., 2].mean() > 150  # the red one


def test_a_photo_cannot_write_into_the_log_of_the_server() -> None:
    broken_note = jpeg_part(0xE1, b"Exif\0\0II*\0\x08\0\0\0\x05\0" + b"\x12\x01\x03\0\xff\xff\0\0" * 3)
    script = ("import sys; from partsdesk.vision.images import decode_image; "
              "print(decode_image(sys.stdin.buffer.read()).shape)")
    done = subprocess.run([sys.executable, "-W", "default", "-c", script], input=with_parts(jpeg(), broken_note),  # noqa: S603
                          capture_output=True, timeout=60, check=False)
    assert (done.stdout.decode().strip(), done.stderr.decode()) == ("(48, 64, 3)", "")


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


def small_print(lines: int) -> np.ndarray:
    """The footer of a certificate with lines that are only five pixels high."""
    x1, y1, x2, y2 = FOOTER_SECTION
    line = np.full((24, 2800, 3), 255, np.uint8)
    cv2.putText(line, "MWMW0123 " * 40, (0, 18), cv2.FONT_HERSHEY_PLAIN, 1.4, (0, 0, 0), 2)
    footer = np.full((y2 - y1, x2 - x1, 3), 255, np.uint8)
    for number in range(lines):
        footer[10 * number + 2:10 * number + 7] = cv2.resize(line, (x2 - x1, 5), interpolation=cv2.INTER_AREA)
    return footer


def test_a_little_small_print_is_still_read() -> None:
    assert len(read_lines(small_print(1))) == 1


@pytest.mark.parametrize("widths", [(5000, 100, 640, 100, 100, 100, 900), (300,) * 5, (2000,) * 7])
def test_the_limit_counts_what_the_reader_really_takes_on(widths: tuple[int, ...],
                                                          monkeypatch: pytest.MonkeyPatch) -> None:
    """It takes six lines at once and pads them all to the longest one."""
    ocr.warm()
    reader, taken_on = ocr._engine.text_rec, []
    read = reader.session

    def session(lines: np.ndarray) -> list[np.ndarray]:
        taken_on.append(lines.shape[0] * lines.shape[3])
        return read(lines)

    monkeypatch.setattr(reader, "session", session)
    lines = [np.full((48, width, 3), 255, np.uint8) for width in widths]
    reader(lines)
    assert text_width(lines) == pytest.approx(sum(taken_on), abs=len(lines))


def test_one_long_line_beside_short_words_does_not_keep_the_reader_busy() -> None:
    """Alone, the long line would be fine."""
    footer = small_print(1)
    for place in range(5):
        cv2.putText(footer, "AB", (20 + 60 * place, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 2)
    assert read_lines(footer) == ()


def test_a_certificate_full_of_small_print_does_not_keep_the_reader_busy() -> None:
    """Each line would be enlarged a lot, and reading them all can take a minute."""
    assert read_lines(small_print(12)) == ()
    x1, y1, x2, y2 = FOOTER_SECTION
    page = decode_image(fixture("clean"))
    page[y1:y2, x1:x2] = small_print(12)
    reading = read_certificate(encode_png(page))
    assert (reading.part, reading.serial) == ("1856M94P01", "00482")  # the rest is read as usual
    assert reading.visibility is Visibility.UNRESOLVED and reading.footer_lines == ()
