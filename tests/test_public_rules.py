"""The public site keeps cases in the browser, so it has its own copy of the inspection rules.

These tests replay the same inspections through both copies and compare everything the worksheet
shows after every step: findings, review status, history, messages and the draft request.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import subprocess
import sys
from itertools import count
from pathlib import Path

import pytest
from PIL import Image

from partsdesk.config import Settings
from partsdesk.domain import CaptureKind, CaptureSource, Identifiers, Visibility
from partsdesk.report import to_json
from partsdesk.rules import GE_FOOTER_RULE
from partsdesk.service import CaptureError, InspectionService
from partsdesk.storage.factory import open_storage
from partsdesk.vision.certificate import CertificateReading
from partsdesk.vision.qr import TagReading

ROOT = Path(__file__).resolve().parents[1]
PUBLIC_RULES = ROOT / "frontend/src/backends/cases.ts"  # Node.js runs TypeScript as it is
PART, SERIAL = "1856M94P01", "00482"
# The public site has no accounts, checks no part photos and has no agents that a judge could compare.
SERVER_ONLY = {"operator", "training_case", "part", "judge"}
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


def certificate(visibility: Visibility = Visibility.PRESENT, part: str | None = PART, serial: str | None = SERIAL,
                **extra: object) -> dict:
    return {"do": "capture", "kind": "certificate", "source": "inspector_upload",
            "photo": photo(part, serial, visibility, **extra)}


CONFIRM, RETAKE, CLOSE = {"do": "confirm"}, {"do": "retake"}, {"do": "close"}
UNREADABLE = {"do": "unreadable", "source": "inspector_upload", "message": "The image could not be read."}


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
    "unreadable photo": [UNREADABLE, tag(), CONFIRM, UNREADABLE, certificate(), CONFIRM],
    "closed early": [CLOSE, tag(), CONFIRM, RETAKE, CLOSE],
    "too many photos": [tag() for _ in range(42)],
}


class ServerReplay:
    """Runs the same steps through the real service, with the photo readings supplied by the scenario."""

    def __init__(self, folder: Path) -> None:
        self._reading: dict | None = None
        self._service = InspectionService(*open_storage(Settings(folder)), GE_FOOTER_RULE,
                                          tag_reader=self._read_tag, certificate_reader=self._read_certificate)

    def _read_tag(self, data: bytes) -> TagReading:
        if self._reading is None:
            raise CaptureError(UNREADABLE["message"])
        return TagReading(self._reading["part"], self._reading["serial"])

    def _read_certificate(self, data: bytes) -> CertificateReading:
        if self._reading is None:
            raise CaptureError(UNREADABLE["message"])
        item = self._reading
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
        kind = step.get("kind") or ("tag" if item.stage == "awaiting_tag" else "certificate")
        data = base64.b64decode(self._reading["original"]) if self._reading else b"unreadable"
        return self._service.capture(key, CaptureKind(kind), data, CaptureSource(step["source"]))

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


def comparable(views: list[dict]) -> list[dict]:
    """Drop clock times and replace random ids by the order in which they first appear."""
    text = json.dumps([{key: value for key, value in view.items() if key not in SERVER_ONLY} for view in views])
    seen: dict[str, str] = {}

    def clean(value: object, key: str = "") -> object:
        if key in {"at", "created_at", "updated_at", "captured_at", "confirmed_at"}:
            return None if value is None else "time"
        if key == "id" and value != GE_FOOTER_RULE.id or key == "capture_ids" and isinstance(value, str):
            return seen.setdefault(str(value), f"id-{len(seen)}")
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
def test_public_site_reaches_the_same_result_as_the_server(name: str, tmp_path: Path,
                                                           browser_views: dict[str, list[dict]]) -> None:
    server, browser = ServerReplay(tmp_path).run(SCENARIOS[name]), browser_views[name]
    assert set(server[0]) - set(browser[0]) == SERVER_ONLY
    for step, (expected, actual) in enumerate(zip(comparable(server), comparable(browser), strict=True)):
        assert actual == expected, f"after step {step}"


PUBLIC_ANALYZER = """
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from index import analyze
print(json.dumps([analyze(Path(sys.argv[2], f"{name}.png").read_bytes(), "tag" if name == "tag" else "certificate")
                  for name in sys.argv[3:]]))
"""
TO_READINGS = """
const { readingFrom } = await import(process.argv[1]);
let text = ""; for await (const part of process.stdin) text += part;
console.log(JSON.stringify(JSON.parse(text).map(readingFrom)));
"""


def test_public_analyzer_gives_the_browser_the_same_readings_as_the_server(node: str, fixture_bytes, service) -> None:
    names = ["tag", "missing", "adversarial"]
    fixtures = ROOT / "web/public/static/fixtures"
    answers = run([sys.executable, "-B", "-c", PUBLIC_ANALYZER, str(ROOT / "web/api"), str(fixtures), *names])
    readings = json.loads(run([node, "--input-type=module", "-e", TO_READINGS, str(PUBLIC_RULES)], answers))
    for name, browser in zip(names, readings, strict=True):
        kind = CaptureKind.TAG if name == "tag" else CaptureKind.CERTIFICATE
        key = service.open_inspection("inspector").inspection.id
        if kind is CaptureKind.CERTIFICATE:
            tag = service.capture(key, CaptureKind.TAG, fixture_bytes("tag"), CaptureSource.FIXTURE)
            service.confirm(key, tag.inspection.active_capture_id)
        server = service.capture(key, kind, fixture_bytes(name), CaptureSource.FIXTURE).pending()
        assert (browser["part"], browser["serial"], browser["description"]) == (
            server.raw.part, server.raw.serial, server.raw.description), name
        assert browser["visibility"] == server.visibility, name
        assert tuple(browser["observations"]) == server.observations, name
        assert browser["original_sha256"] == server.original_sha256, name
        assert bool(browser["crop"]) == (server.crop_ref is not None), name
