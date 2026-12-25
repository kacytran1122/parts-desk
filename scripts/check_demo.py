"""Walk through a public demo of Parts Desk as a visitor does, and check every answer.

    python3 scripts/check_demo.py https://your-demo.example

Nobody signs in, and nothing stays on the server. The photos are the demo's own training photos. Python 3.9 or newer
is enough, such as the python3 of a Mac. The server of the full app has its own check, check_deployment.py.
"""
from __future__ import annotations

import json
import re
import sys
import time
import urllib.error
import urllib.request
from typing import Callable  # noqa: UP035 - Python 3.9

from check_deployment import (
    CONFIGURATION,
    TRAINING_TAG,
    Server,
    check_the_part,
    expect,
    failure,
    numbers,
    wait_until_healthy,
)

PHOTO_LIMIT = 12 * 1024 * 1024


class Demo(Server):
    """Asked without a token, because it has none."""

    def __init__(self, address: str) -> None:
        super().__init__(address, token="")

    def page(self, path: str) -> bytes:
        return self.get(path, signed=False)

    def read(self, kind: str, photo: bytes) -> dict:
        request = urllib.request.Request(  # noqa: S310 - the scheme was checked by Server
            f"{self._base}/api/analyze/{kind}", photo, {"Content-Type": "application/octet-stream"})
        return json.loads(self._send(request, signed=False))


def status_of(ask: Callable[..., object], *values: object) -> int:
    try:
        ask(*values)
    except urllib.error.HTTPError as error:
        return error.code
    return 200


def read_training_photo(demo: Demo, kind: str, file: str) -> dict:
    photo, start = demo.page(f"/static/fixtures/{file}"), time.monotonic()
    answer = demo.read(kind, photo)
    print(f"    {file} read in {time.monotonic() - start:.1f} s")
    return answer


def walk(demo: Demo) -> None:
    for path in ("/", "/desk"):
        files = sorted(set(re.findall(r'(?:src|href)="(/static/[^"]+)"', demo.page(path).decode())))
        expect(f"the page {path} and its {len(files)} files are there", [demo.page(name) != b"" for name in files],
               [True] * len(files))
    expect("the worksheet keeps inspections in the browser", b"/api/analyze/" in demo.page("/static/assets/desk.js"),
           True)

    expect("part photos are switched on", json.loads(demo.page("/api/config")), CONFIGURATION)
    part = read_training_photo(demo, "part", "part.jpg")
    check_the_part(part["findings"])
    expect("the same photo gives the numbers of the tag", numbers(part), TRAINING_TAG)
    expect("the tag alone is read too", numbers(read_training_photo(demo, "tag", "tag.png")), TRAINING_TAG)
    expect("another serial number on the certificate is noticed",
           read_training_photo(demo, "certificate", "mismatch.png")["serial"], "00428")
    certificate = read_training_photo(demo, "certificate", "missing.png")
    expect("a missing section is noticed, with a picture of the place",
           (certificate["status"], bool(certificate["footer"])), ("missing", True))

    expect("what is no photo is refused", status_of(demo.read, "tag", b"no photo"), 422)
    expect("a photo over 12 MB is refused", status_of(demo.read, "tag", bytes(PHOTO_LIMIT + 1)), 413)
    expect("the full app is not behind it", status_of(demo.page, "/api/inspections"), 404)


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("Give the address of the demo.")
    demo = Demo(sys.argv[1])
    wait_until_healthy(demo)
    try:
        walk(demo)
    except urllib.error.HTTPError as error:
        raise failure(error) from error


if __name__ == "__main__":
    main()
