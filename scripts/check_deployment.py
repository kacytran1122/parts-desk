"""Walk one training inspection through a running Parts Desk server and check every answer.

    PARTS_DESK_OPS_TOKEN=... python3 scripts/check_deployment.py https://your-server.example

It uses the built-in training photos and closes its inspection at the end. Then it prints the number of that
inspection. Add the number to the same command later, for example after an update, and it looks whether the
inspection and its photos were kept. Python 3.9 or newer is enough, such as the python3 of a Mac. The token is read
from the environment, so it stays out of the shell history.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

START_SECONDS = 120  # a server that was scaled to zero needs a while
REQUEST_SECONDS = 60
LOCAL = {"127.0.0.1", "localhost", "::1"}
PNG = b"\x89PNG\r\n\x1a\n"
CONFIGURATION = {"mode": "drill", "part_photos": True}
TRAINING_TAG = {"part": "1856M94P01", "serial": "00482"}
TRAINING_PART, SIZE_TOLERANCE = (48, 48, 36), 3  # millimetres


class NoRedirects(urllib.request.HTTPRedirectHandler):
    """The token goes to the given server and nowhere else."""

    def redirect_request(self, *_: object) -> None:
        return None


class Server:
    def __init__(self, address: str, token: str) -> None:
        parts = urlsplit(address)
        if parts.scheme != "https" and not (parts.scheme == "http" and parts.hostname in LOCAL):
            raise SystemExit("Use an https address. Plain http is only accepted for this computer.")
        self._base, self._token = f"{parts.scheme}://{parts.netloc}", token
        # A proxy could read a plain http request, and with it the token.
        direct = [urllib.request.ProxyHandler({})] if parts.scheme == "http" else []
        self._open = urllib.request.build_opener(NoRedirects, *direct).open

    def get(self, path: str, signed: bool = True) -> bytes:
        return self._send(urllib.request.Request(self._base + path), signed)  # noqa: S310 - checked above

    def post(self, path: str, body: dict | None = None) -> dict:
        request = urllib.request.Request(  # noqa: S310 - the scheme was checked above
            self._base + path, json.dumps(body or {}).encode(), {"Content-Type": "application/json"})
        return json.loads(self._send(request, signed=True))

    def _send(self, request: urllib.request.Request, signed: bool) -> bytes:
        if signed:
            request.add_unredirected_header("Authorization", f"Bearer {self._token}")
        with self._open(request, timeout=REQUEST_SECONDS) as response:
            return response.read()


def expect(what: str, seen: object, wanted: object) -> None:
    if seen != wanted:
        raise SystemExit(f"FAILED {what}: expected {wanted!r}, got {seen!r}")
    print(f"ok  {what}")


def failure(error: urllib.error.HTTPError) -> SystemExit:
    path, answer = urlsplit(error.url).path, error.read(300).decode(errors="replace")
    return SystemExit(f"FAILED {path}: HTTP {error.code} {answer}")


def wait_until_healthy(server: Server) -> None:
    start = time.monotonic()
    while True:
        try:
            answer = json.loads(server.get("/healthz", signed=False))
            break
        except (OSError, ValueError) as error:
            if time.monotonic() - start > START_SECONDS:
                raise SystemExit(f"FAILED health check: no answer in {START_SECONDS} seconds ({error})") from error
            time.sleep(1)
    expect(f"health check after {time.monotonic() - start:.0f} s", answer, {"status": "ok"})


def numbers(answer: dict) -> dict:
    """The part number and the serial number, as in TRAINING_TAG."""
    return {name: answer[name] for name in TRAINING_TAG}


def is_the_training_part(size: str | None) -> bool:
    """Whether a size like "48 × 48 × 36 mm" is right, within a few millimetres."""
    edges = [int(number) for number in re.findall(r"\d+", size or "")]
    return len(edges) == len(TRAINING_PART) and all(
        abs(edge - true) <= SIZE_TOLERANCE for edge, true in zip(edges, TRAINING_PART))  # noqa: B905 - Python 3.9


def check_the_part(findings: list[dict]) -> dict[str, dict]:
    """The training photo shows a steel part, its tag and a data plate. Returns what was found, by subject."""
    found = {finding["subject"]: finding for finding in findings}
    expect("the part, its plate and its tag are found",
           [found[subject]["value"] is not None for subject in ("part", "data_plate", "part_tag")], [True] * 3)
    print(f"    part: {found['part']['value']} {found['part']['confidence']:.2f}, "
          f"plate: {found['data_plate']['value']} {found['data_plate']['confidence']:.2f}, "
          f"size: {found['size']['value']}")
    expect("the size of the part is about right", is_the_training_part(found["size"]["value"]), True)
    return found


def capture(server: Server, inspection: str, variant: str) -> tuple[dict, str]:
    """Submit one training photo. Returns the waiting photo and its address."""
    start = time.monotonic()
    pending = server.post(f"{inspection}/fixtures", {"variant": variant})["pending"]
    print(f"    {variant} photo analyzed in {time.monotonic() - start:.1f} s")
    return pending, f"{inspection}/captures/{pending['id']}"


def look_again(server: Server, inspection_id: str) -> None:
    """Whether an earlier inspection and its photos were kept."""
    inspection = f"/api/inspections/{inspection_id}"
    body = json.loads(server.get(inspection))
    expect("the inspection is still there", body.get("id"), inspection_id)
    photos = [body[kind] for kind in ("tag", "certificate", "part") if body[kind]]
    stored = [server.get(f"{inspection}/captures/{photo['id']}/original") for photo in photos]
    expect(f"its photos are the same: {len(photos)}", [hashlib.sha256(photo).hexdigest() for photo in stored],
           [photo["original_sha256"] for photo in photos])


def walk(server: Server) -> str:
    """Returns the number of the inspection."""
    expect("part photos are switched on", json.loads(server.get("/api/config")), CONFIGURATION)
    inspection_id = server.post("/api/inspections", {"training_case": "rehearsal"})["id"]
    inspection = f"/api/inspections/{inspection_id}"
    photo, address = capture(server, inspection, "part")
    found = check_the_part(photo["agent_findings"])
    expect("the evidence can be downloaded",
           [server.get(f"{address}/findings/{subject}")[:len(PNG)] for subject in found], [PNG] * len(found))
    body = server.post(f"{address}/confirm")
    expect("the same photo gives the numbers of the tag", numbers(body["tag"]["confirmed"]), TRAINING_TAG)

    _, address = capture(server, inspection, "mismatch")
    body = server.post(f"{address}/confirm")
    expect("the wrong serial number is reported", [point["subject"] for point in body["judge"]["disagreements"]],
           ["serial_number"])

    report = json.loads(server.get(f"{inspection}/report"))
    expect("a person decides", (report["judge"]["decision"], report["part"]["status"]), ("human_review", "confirmed"))
    expect("the inspection is closed", server.post(f"{inspection}/close")["stage"], "closed")
    return inspection_id


def main() -> None:
    token = os.environ.get("PARTS_DESK_OPS_TOKEN", "").strip()
    if len(sys.argv) not in (2, 3) or not token:
        raise SystemExit("Set PARTS_DESK_OPS_TOKEN, and give the server's address.")
    if not re.fullmatch(r"[!-~]+", token):
        raise SystemExit("PARTS_DESK_OPS_TOKEN has characters that cannot be part of a token.")
    earlier = sys.argv[2] if len(sys.argv) == 3 else ""
    if earlier and not re.fullmatch(r"[0-9a-f]{12}", earlier):
        raise SystemExit("The second value has to be the number of an inspection, such as 0123456789ab.")
    server = Server(sys.argv[1], token)
    wait_until_healthy(server)
    try:
        if not earlier:
            earlier = walk(server)
            print(f"Its number is {earlier}. Add it to this command later to see whether it was kept.")
        look_again(server, earlier)
    except urllib.error.HTTPError as error:
        raise failure(error) from error


if __name__ == "__main__":
    main()
