"""Take every place in a public demo at once, with the most expensive photos, and see whether it stays well.

    python scripts/crowd_demo.py http://127.0.0.1:8000

GitHub does this with the CPU and the memory that the demo gets on Azure. Use it only for a test server of your own:
nobody else gets a turn in the meantime. It needs the packages of the app, unlike check_demo.py.
"""
from __future__ import annotations

import json
import sys
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np
from check_demo import Demo
from check_deployment import TRAINING_TAG, expect, numbers, wait_until_healthy
from make_fixtures import certificate

from partsdesk.api.demo import PLACES
from partsdesk.inputs.training import FOLDER
from partsdesk.vision.images import MAX_BYTES, MAX_PIXELS
from partsdesk.vision.template import BLOCK_7_DESCRIPTION, BLOCK_8_PART, BLOCK_10_SERIAL, FOOTER_SECTION

ANSWER_SECONDS = 600
HEALTH_SECONDS = 5  # Azure restarts a container whose health check takes longer than 10
LINE, STEP, LINES = 9, 14, 4  # pixels, and how many of them fit into the reader's limit
PARTS = 2  # photos of a part, one right after the other


def page() -> np.ndarray:
    return cv2.cvtColor(np.asarray(certificate("clean")), cv2.COLOR_RGB2BGR)


def small_print() -> np.ndarray:
    """Every field has almost as much text as the reader accepts. No other print took longer to read."""
    image = page()
    for x1, y1, x2, y2 in (BLOCK_7_DESCRIPTION, BLOCK_8_PART, BLOCK_10_SERIAL, FOOTER_SECTION):
        line = np.full((24, int((x2 - x1) * 24 / LINE * 0.62), 3), 255, np.uint8)
        cv2.putText(line, "MWMW0123 " * 40, (0, 18), cv2.FONT_HERSHEY_PLAIN, 1.4, (0, 0, 0), 2)
        image[y1:y2, x1:x2] = 255
        for y in range(y1 + 2, y2 - LINE, STEP)[:LINES]:
            image[y:y + LINE, x1:x2] = cv2.resize(line, (x2 - x1, LINE), interpolation=cv2.INTER_AREA)
    return image


def most_pixels(image: np.ndarray) -> np.ndarray:
    """As many as are allowed, with a fourth value for each of them."""
    scale = (MAX_PIXELS / (image.shape[0] * image.shape[1])) ** 0.5
    large = cv2.resize(image, (int(image.shape[1] * scale), int(image.shape[0] * scale)), interpolation=cv2.INTER_CUBIC)
    return cv2.cvtColor(large, cv2.COLOR_BGR2BGRA)


def crowd() -> list[tuple[str, bytes]]:
    """Every photo is as large as allowed. What follows the end of a PNG is ignored."""
    papers = [cv2.imencode(".png", image)[1].tobytes() for image in (small_print(), most_pixels(page()))]
    part = cv2.imencode(".png", most_pixels(cv2.imread(str(FOLDER / "part.jpg"))))[1].tobytes()
    tag = (FOLDER / "tag.png").read_bytes()
    photos = [*(("certificate", paper) for paper in papers), *[("part", part)] * PARTS]
    return [(kind, photo.ljust(MAX_BYTES, b"\0"))
            for kind, photo in photos + [("tag", tag)] * (PLACES - len(photos))]


def visit(address: str, number: int, kind: str, photo: bytes) -> tuple[bool, float]:
    """Whether the photo was really read, and after how many seconds the answer came.

    A photo that the server gives up early costs little, so it would prove nothing.
    """
    request = urllib.request.Request(  # noqa: S310 - the scheme was checked by Demo
        f"{address}/api/analyze/{kind}", photo,
        {"Content-Type": "application/octet-stream", "X-Forwarded-For": f"192.0.2.{number}"})
    start = time.monotonic()
    with urllib.request.urlopen(request, timeout=ANSWER_SECONDS) as reply:  # noqa: S310
        answer = json.load(reply)
    was_read = bool(answer["observations"]) if kind == "certificate" else numbers(answer) == TRAINING_TAG
    return was_read, time.monotonic() - start


def slowest_health_check(demo: Demo, over: threading.Event) -> float:
    slowest = 0.0
    while not over.wait(0.1):
        start = time.monotonic()
        demo.page("/healthz")
        slowest = max(slowest, time.monotonic() - start)
    return slowest


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("Give the address of your test server.")
    address = sys.argv[1].rstrip("/")
    demo, photos, over = Demo(address), crowd(), threading.Event()
    wait_until_healthy(demo)
    with ThreadPoolExecutor(PLACES + 1) as threads:
        health = threads.submit(slowest_health_check, demo, over)
        try:
            visits = [threads.submit(visit, address, number, *photo) for number, photo in enumerate(photos, 1)]
            answers = [each.result() for each in visits]
        finally:
            over.set()
    expect(f"{PLACES} visitors at once have their photos read", [was_read for was_read, _ in answers], [True] * PLACES)
    print(f"    the last one after {max(seconds for _, seconds in answers):.0f} s")
    print(f"    slowest health check: {health.result():.1f} s")
    expect("the health check stays quick", health.result() < HEALTH_SECONDS, True)
    expect("the next visitor is served as usual", numbers(demo.read("tag", demo.page("/static/fixtures/tag.png"))),
           TRAINING_TAG)


if __name__ == "__main__":
    main()
