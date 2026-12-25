"""The public demo keeps cases in the browser, so it has its own copy of the inspection rules.

These tests replay the same inspections through both copies and compare everything the worksheet
shows after every step: findings, review status, history, messages and the draft request.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import subprocess
from itertools import count
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from partsdesk.api.demo import create_demo
from partsdesk.config import Settings
from partsdesk.domain import CaptureKind, CaptureSource, Identifiers, Visibility
from partsdesk.report import to_json
from partsdesk.rules import GE_FOOTER_RULE
from partsdesk.service import CaptureError, InspectionService
from partsdesk.storage.factory import open_storage
from partsdesk.vision.certificate import CertificateReading
from partsdesk.vision.part_photo import PartReading, SeenObject
from partsdesk.vision.qr import LocatedTag, TagReading

ROOT = Path(__file__).resolve().parents[1]
PUBLIC_RULES = ROOT / "frontend/src/backends/cases.ts"  # Node.js runs TypeScript as it is
PART, SERIAL = "1856M94P01", "00482"
# The public demo has no accounts, no judge that compares the agents and no planner. Of the agents, only the one for
# the part speaks there. It keeps nothing, so it also has no memory to plan with or to learn from.
SERVER_ONLY = {"operator", "training_case", "judge", "plan", "hints", "seen_before"}
CORNERS = ((0.0, 0.0), (9.0, 0.0), (9.0, 9.0), (0.0, 9.0))
_colors = count()


def png() -> bytes:
    """A tiny image that is different every time, so every photo has its own hash."""
    buffer = io.BytesIO()
    Image.new("RGB", (2, 2), (next(_colors) % 256, 7, 9)).save(buffer, "PNG")
    return buffer.getvalue()


def photo(part: str | None, serial: str | None, visibility: Visibility | None = None, **extra: object) -> dict:
    original, crop = png(), png() if visibility else None
    return {"part": part, "serial": serial, "description": extra.get("description"), "visibility": visibility,
            "reason": f"Read as {visibility}." if visibility else "Training QR decoded.",
            "observations": extra.get("observations", []), "original_sha256": hashlib.sha256(original).hexdigest(),
            "crop_sha256": hashlib.sha256(crop).hexdigest() if crop else None,
            "crop": base64.b64encode(crop).decode() if crop else None,
            "original": base64.b64encode(original).decode()}


def tag(part: str = PART, serial: str = SERIAL) -> dict:
    return {"do": "capture", "kind": "tag", "source": "training_fixture", "photo": photo(part, serial)}


def part_reading(part: str | None, serial: str | None) -> PartReading:
    """A photo with one part, and with its tag if there are numbers."""
    tags = (LocatedTag(TagReading(part, serial), CORNERS),) if part and serial else ()
    part_itself = SeenObject("metal cylinder", 0.6, CORNERS, png())
    return PartReading(part_itself, 0, None, tags, png() if tags else None, 0, None)


def scan(part: str | None = PART, serial: str | None = SERIAL) -> dict:
    """A photo of the part. The browser gets the answer of the demo's own server for it."""
    original, reading = png(), part_reading(part, serial)
    with TestClient(create_demo(part_reader=lambda *_: reading)) as visitor:
        answer = visitor.post("/api/analyze/part", content=original).json()
    return {"do": "capture", "kind": "part", "source": "inspector_upload", "answer": answer,
            "photo": {"original": base64.b64encode(original).decode(), "reading": (part, serial)}}


def certificate(visibility: Visibility = Visibility.PRESENT, part: str | None = PART, serial: str | None = SERIAL,
                **extra: object) -> dict:
    return {"do": "capture", "kind": "certificate", "source": "inspector_upload",
            "photo": photo(part, serial, visibility, **extra)}


CONFIRM, RETAKE, CLOSE = {"do": "confirm"}, {"do": "retake"}, {"do": "close"}
NOT_READ = "The image could not be read."


def unreadable(kind: str) -> dict:
    return {"do": "unreadable", "kind": kind, "source": "inspector_upload", "message": NOT_READ}


def corrected(**values: str) -> dict:
    return {"do": "confirm", "corrections": values}


SCENARIOS = {
    "everything agrees": [tag(), CONFIRM, certificate(description="BUSHING", observations=["User/Installer"]),
                          CONFIRM],
    "section missing": [tag(), CONFIRM, certificate(Visibility.MISSING), CONFIRM, CLOSE, CLOSE],
    "missing with unread serial": [tag(), CONFIRM, certificate(Visibility.MISSING, serial=None), CONFIRM],
    "printed instruction": [tag(), CONFIRM, certificate(Visibility.UNRESOLVED, observations=["MARK APPROVED"]),
                            CONFIRM],
    "different serial": [tag(), CONFIRM, certificate(serial="00428"), CONFIRM],
    "corrected serial": [tag(), CONFIRM, certificate(serial="00428"), corrected(serial=" 00482 ")],
    "corrected both": [tag(serial="00001"), corrected(part="other-1", serial="ab12"), certificate(), CONFIRM],
    "refused corrections": [tag(), corrected(serial="0048 2"), corrected(part="<b>"), corrected(part="X" * 25),
                            corrected(serial="9" * 19), CONFIRM],
    "part outside the notice": [tag("OTHER123"), CONFIRM, certificate(part="OTHER123"), CONFIRM],
    "cropped then retaken": [tag(), CONFIRM, certificate(Visibility.RETAKE, None, None), certificate(), CONFIRM],
    "cropped replacement": [tag(), CONFIRM, certificate(), CONFIRM, certificate(Visibility.RETAKE, None, None)],
    "rejected tag": [tag(), RETAKE, tag(serial="00999"), CONFIRM],
    "rejected certificate": [tag(), CONFIRM, certificate(), RETAKE, certificate(Visibility.MISSING), CONFIRM],
    "rejected replacement": [tag(), CONFIRM, certificate(), CONFIRM, certificate(serial="00428"), RETAKE],
    "accepted replacement": [tag(), CONFIRM, certificate(serial="00428"), CONFIRM, certificate(), CONFIRM],
    "newer photo replaces the first": [tag(serial="00001"), tag(), CONFIRM, certificate(serial="1"), certificate(),
                                       CONFIRM],
    "wrong order": [certificate(), CONFIRM, tag(), certificate(), CONFIRM, tag(), RETAKE],
    "stale buttons": [tag(), {**CONFIRM, "stale": True}, {**RETAKE, "stale": True}, CONFIRM],
    "unreadable photo": [unreadable("part"), unreadable("tag"), tag(), CONFIRM, unreadable("certificate"),
                         certificate(), CONFIRM],
    "closed early": [CLOSE, tag(), CONFIRM, RETAKE, CLOSE],
    "the part with its tag": [scan(), CONFIRM, certificate(), CONFIRM, CLOSE],
    "the tag beside the part is corrected": [scan(serial="00428"), corrected(serial="0048 2"),
                                             corrected(serial=" 00482 "), certificate(), CONFIRM],
    "no tag beside the part": [scan(None, None), corrected(serial="1"), CONFIRM, tag(), CONFIRM, certificate(),
                               CONFIRM],
    "the part once more, now with its tag": [scan(None, None), CONFIRM, scan(), CONFIRM],
    "rejected scan": [scan(), RETAKE, tag(), CONFIRM, scan()],
    "a newer scan replaces the first": [scan(serial="1"), tag(), scan(), CONFIRM],
    "the part after both papers": [tag(), CONFIRM, certificate(), CONFIRM, scan(serial="00428"),
                                   corrected(serial="00482"), CONFIRM, scan(), RETAKE, certificate(), CONFIRM],
    "too many photos": [tag() for _ in range(42)],
}


class ServerReplay:
    """Runs the same steps through the real service, with the photo readings supplied by the scenario."""

    def __init__(self, folder: Path) -> None:
        self._reading: dict | None = None
        self._service = InspectionService(*open_storage(Settings(folder)), GE_FOOTER_RULE,
                                          tag_reader=self._read_tag, certificate_reader=self._read_certificate,
                                          part_reader=lambda *_: part_reading(*self._read()["reading"]))

    def _read(self) -> dict:
        if self._reading is None:
            raise CaptureError(NOT_READ)
        return self._reading

    def _read_tag(self, data: bytes) -> TagReading:
        return TagReading(self._read()["part"], self._read()["serial"])

    def _read_certificate(self, data: bytes) -> CertificateReading:
        item = self._read()
        return CertificateReading(item["visibility"], item["reason"], item["part"], item["serial"],
                                  item["description"], tuple(item["observations"]), base64.b64decode(item["crop"]))

    def _apply(self, key: str, step: dict) -> object:
        item = self._service.snapshot(key).inspection
        active = "not-the-active-one" if step.get("stale") else item.active_capture_id or "none"
        if step["do"] == "confirm":
            values = step.get("corrections")
            return self._service.confirm(key, active, Identifiers(values.get("part"), values.get("serial"))
                                         if values else None)
        if step["do"] == "retake":
            return self._service.retake(key, active)
        if step["do"] == "close":
            return self._service.close(key)
        self._reading = step.get("photo")
        data = base64.b64decode(self._reading["original"]) if self._reading else b"unreadable"
        return self._service.capture(key, CaptureKind(step["kind"]), data, CaptureSource(step["source"]))

    def run(self, steps: list[dict]) -> list[dict]:
        opened = self._service.open_inspection("inspector")
        key, views = opened.inspection.id, [to_json(opened)]
        for step in steps:
            try:
                self._apply(key, step)
            except CaptureError:
                pass  # the unreadable photo is recorded in the history, which the next line compares
            except Exception as error:  # noqa: BLE001 - every refusal message is part of the comparison
                views.append({"error": str(error)})
                continue
            views.append(to_json(self._service.snapshot(key)))
        return views


def of_a_part(capture: dict) -> dict:
    """The demo sends the pictures of a part as JPEG, so only whether there is one can be the same."""
    findings = [{**finding, "crop_sha256": bool(finding["crop_sha256"])} for finding in capture["agent_findings"]]
    return {**capture, "crop_sha256": bool(capture["crop_sha256"]), "agent_findings": findings}


def comparable(views: list[dict]) -> list[dict]:
    """Drop clock times and replace random ids by the order in which they first appear."""
    text = json.dumps([{key: value for key, value in view.items() if key not in SERVER_ONLY} for view in views])
    seen: dict[str, str] = {}

    def clean(value: object, key: str = "") -> object:
        if key in {"at", "created_at", "updated_at", "captured_at", "confirmed_at"}:
            return None if value is None else "time"
        if key == "id" and value != GE_FOOTER_RULE.id or key == "capture_ids" and isinstance(value, str):
            return seen.setdefault(str(value), f"id-{len(seen)}")
        if isinstance(value, dict) and value.get("kind") == "part":
            return {name: clean(item, name) for name, item in sorted(of_a_part(value).items())}
        if isinstance(value, dict):
            return {name: clean(item, name) for name, item in sorted(value.items()) if name != "agent_findings"}
        if isinstance(value, list):
            return [clean(item, key) for item in value]
        return value

    return clean(json.loads(text))


def run(command: list[str], text: str = "") -> str:
    done = subprocess.run(command, input=text, capture_output=True, text=True, timeout=60, check=False)  # noqa: S603
    assert done.returncode == 0, done.stdout + done.stderr
    return done.stdout


@pytest.fixture(scope="module")
def browser_views(node: str) -> dict[str, list[dict]]:
    return json.loads(run([node, str(ROOT / "tests/replay_cases.mjs"), str(PUBLIC_RULES)], json.dumps(SCENARIOS)))


@pytest.mark.parametrize("name", SCENARIOS)
def test_the_demo_reaches_the_same_result_as_the_server(name: str, tmp_path: Path,
                                                        browser_views: dict[str, list[dict]]) -> None:
    server, browser = ServerReplay(tmp_path).run(SCENARIOS[name]), browser_views[name]
    assert set(server[0]) - set(browser[0]) == SERVER_ONLY
    for step, (expected, actual) in enumerate(zip(comparable(server), comparable(browser), strict=True)):
        assert actual == expected, f"after step {step}"


TO_READINGS = """
const { readingFrom } = await import(process.argv[1]);
let text = ""; for await (const part of process.stdin) text += part;
console.log(JSON.stringify(JSON.parse(text).map(readingFrom)));
"""


def test_the_demo_gives_the_browser_the_same_readings_as_the_server(node: str, fixture_bytes, service) -> None:
    kinds = {"tag": CaptureKind.TAG,
             **dict.fromkeys(("missing", "adversarial", "clean", "cropped"), CaptureKind.CERTIFICATE)}
    with TestClient(create_demo()) as visitor:
        answers = [visitor.post(f"/api/analyze/{kind}", content=fixture_bytes(name)).json()
                   for name, kind in kinds.items()]
    readings = json.loads(run([node, "--input-type=module", "-e", TO_READINGS, str(PUBLIC_RULES)], json.dumps(answers)))
    for (name, kind), browser in zip(kinds.items(), readings, strict=True):
        key = service.open_inspection("inspector").inspection.id
        if kind is CaptureKind.CERTIFICATE:
            tag = service.capture(key, CaptureKind.TAG, fixture_bytes("tag"), CaptureSource.FIXTURE)
            service.confirm(key, tag.inspection.active_capture_id)
        server = service.capture(key, kind, fixture_bytes(name), CaptureSource.FIXTURE).latest_attempt(kind)
        assert (browser["part"], browser["serial"], browser["description"]) == (
            server.raw.part, server.raw.serial, server.raw.description), name
        assert browser["visibility"] == server.visibility, name
        assert tuple(browser["observations"]) == server.observations, name
        assert browser["original_sha256"] == server.original_sha256, name
        assert bool(browser["crop"]) == (server.crop_ref is not None), name
