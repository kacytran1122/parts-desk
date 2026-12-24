"""The public Vercel analyzer has its own copy of the photo checks."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from PIL import Image

WEB = Path(__file__).resolve().parents[1] / "web"
DECODE = """
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import vision
try:
    vision.decode_image(Path(sys.argv[2]).read_bytes())
except vision.CaptureError as error:
    print(error)
"""


def answer_to(photo: Path) -> str:
    command = [sys.executable, "-B", "-c", DECODE, str(WEB), str(photo)]
    done = subprocess.run(command, capture_output=True, text=True, timeout=60, check=False)  # noqa: S603
    assert done.returncode == 0, done.stderr
    return done.stdout


def test_broken_photo_asks_for_a_retake(tmp_path: Path) -> None:
    broken = tmp_path / "broken.png"
    broken.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\0\0\0\x03IHDR\0\0\0" + b"\0\0\0\0")
    assert "Retake it" in answer_to(broken)


def test_a_long_strip_is_not_a_photo(tmp_path: Path) -> None:
    strip = tmp_path / "strip.png"
    Image.new("L", (1, 3000)).save(strip)
    assert "long strip" in answer_to(strip)
