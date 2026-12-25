"""The public demo: anybody may use it without signing in, so it keeps nothing and protects itself."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import logging
import time
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from part_model import training_part_reader

from partsdesk.api import app as full_app
from partsdesk.api import base, demo
from partsdesk.api.app import create_app
from partsdesk.api.demo import PLACES, PLACES_PER_VISITOR, VISITOR_LIMIT, create_demo, visitor_key
from partsdesk.api.deps import SlidingWindow
from partsdesk.config import Settings
from partsdesk.inputs.training import read_training_photo
from partsdesk.vision.images import MAX_BYTES
from partsdesk.vision.qr import TagReading

TAG, PART = "/api/analyze/tag", "/api/analyze/part"
JPEG = b"\xff\xd8\xff"
ANOTHER = b"\0"  # behind the training photo, it makes the same picture a photo that nobody knows
ANNA, BEN = "203.0.113.9", "203.0.113.10"  # two visitors


@pytest.fixture
def visitor(tmp_path: Path) -> Iterator[TestClient]:
    settings = Settings.from_env({"PARTS_DESK_PUBLIC_DEMO": "1", "PARTS_DESK_DATA_DIR": str(tmp_path / "data")})
    with TestClient(create_app(settings), base_url="https://demo.example", client=("203.0.113.9", 5000)) as client:
        yield client


@pytest.mark.parametrize(("address", "file"), [
    ("/", "landing.html"), ("/desk", "desk.html"), ("/desk/", "desk.html"),
    ("/static/assets/desk.js", "static/assets/desk.js")])
def test_visitors_get_the_pages_that_keep_inspections_in_the_browser(visitor: TestClient, address: str,
                                                                     file: str) -> None:
    answer = visitor.get(address, follow_redirects=False)
    assert answer.status_code == 200 and answer.content == (base.PAGES / "public" / file).read_bytes()
    assert answer.headers["cache-control"] == "no-cache"
    assert "default-src 'self'" in answer.headers["content-security-policy"]


def test_the_training_photos_are_there(visitor: TestClient, fixture_bytes) -> None:
    assert visitor.get("/static/fixtures/tag.png").content == fixture_bytes("tag")


def test_a_server_whose_pages_are_not_built_yet_says_how_to_build_them(tmp_path: Path,
                                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(base, "PAGES", tmp_path)
    with TestClient(create_demo()) as visitor:
        assert visitor.get("/healthz").status_code == 200
        for path in ("/", "/desk"):
            answer = visitor.get(path)
            assert answer.status_code == 503 and "npm run build" in answer.json()["detail"]


def test_a_visitor_can_have_both_papers_read(visitor: TestClient, fixture_bytes) -> None:
    tag = visitor.post(TAG, content=fixture_bytes("tag"))
    assert (tag.json()["part"], tag.json()["serial"]) == ("1856M94P01", "00482")
    assert tag.headers["cache-control"] == "no-store"
    certificate = visitor.post("/api/analyze/certificate", content=fixture_bytes("missing")).json()
    assert (certificate["status"], certificate["serial"]) == ("missing", "00482")
    assert certificate["digest"] == hashlib.sha256(fixture_bytes("missing")).hexdigest()
    assert base64.b64decode(certificate["footer"]).startswith(b"\x89PNG")


def test_a_visitor_can_have_the_part_read_together_with_its_tag() -> None:
    photo = read_training_photo("part.jpg").data
    with TestClient(create_demo(part_reader=training_part_reader())) as visitor:
        assert visitor.get("/api/config").json() == {"mode": "drill", "part_photos": True}
        answer = visitor.post(PART, content=photo).json()
    assert (answer["part"], answer["serial"]) == ("1856M94P01", "00482")
    assert answer["digest"] == hashlib.sha256(photo).hexdigest()
    found = {finding["subject"]: finding for finding in answer["findings"]}
    assert (found["part"]["value"], found["data_plate"]["value"]) == ("cylinder", "metal plate with text")
    assert answer["reason"] == found["part"]["claim"]


def test_the_pictures_of_a_part_are_small_enough_for_a_phone_on_the_road() -> None:
    with TestClient(create_demo(part_reader=training_part_reader())) as visitor:
        answer = visitor.post(PART, content=read_training_photo("part.jpg").data)
    for finding in answer.json()["findings"]:
        picture = base64.b64decode(finding["crop"])
        assert picture.startswith(JPEG) and finding["crop_sha256"] == hashlib.sha256(picture).hexdigest()
    assert len(answer.content) < 400_000


def size_of(part: bytes, server: FastAPI) -> dict:
    with TestClient(server) as visitor:
        findings = visitor.post(PART, content=part).json()["findings"]
    return next(finding for finding in findings if finding["subject"] == "size")


def test_a_size_needs_the_width_of_the_printed_code_and_only_the_training_photo_brings_its_own() -> None:
    training, server = read_training_photo("part.jpg").data, create_demo(part_reader=training_part_reader())
    assert size_of(training, server)["value"] == "48 × 48 × 36 mm"
    unknown = size_of(training + ANOTHER, server)
    assert unknown["value"] is None and "width of the QR codes is not set" in unknown["claim"]


def test_a_demo_without_the_part_model_says_so_and_refuses_part_photos(visitor: TestClient) -> None:
    assert visitor.get("/api/config").json() == {"mode": "drill"}
    refused = visitor.post(PART, content=read_training_photo("part.jpg").data)
    assert refused.status_code == 503 and "no part model" in refused.json()["detail"]


def test_the_demo_uses_the_part_model_and_the_width_of_the_settings(tmp_path: Path,
                                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    model = tmp_path / "part-model.onnx"
    model.write_bytes(b"stand-in")
    monkeypatch.setattr(full_app, "PartPhotoReader", lambda *_: training_part_reader())
    monkeypatch.setattr(full_app.PartDetector, "load", lambda path: path)
    settings = Settings(tmp_path, public_demo=True, part_model=model, qr_width_mm=70)
    size = size_of(read_training_photo("part.jpg").data + ANOTHER, create_app(settings))
    assert int(size["value"].split()[0]) == pytest.approx(96, abs=3)  # its code is really 35 mm wide


def test_nothing_is_kept(visitor: TestClient, tmp_path: Path, fixture_bytes) -> None:
    assert visitor.post(TAG, content=fixture_bytes("tag")).status_code == 200
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("path", ["/api/inspections", "/api/inspections/0123456789ab"])
def test_the_full_app_cannot_be_reached_through_the_demo(visitor: TestClient, path: str) -> None:
    assert [visitor.get(path).status_code, visitor.post(path).status_code] == [404, 404]


@pytest.mark.parametrize(("path", "photo"), [(TAG, b"no photo"), (TAG, b""), (PART, JPEG),
                                             ("/api/analyze/plane", JPEG)])
def test_what_cannot_be_read_is_refused_with_a_reason(path: str, photo: bytes) -> None:
    with TestClient(create_demo(part_reader=training_part_reader())) as visitor:
        refused = visitor.post(path, content=photo)
    assert refused.status_code == 422 and refused.json()["detail"].endswith(".")


class Reader:
    """Stands in for the real one. It takes its time, and notes what it gets."""

    def __init__(self, seconds: float = 0.05) -> None:
        self.photos: list[bytes] = []
        self._seconds, self._running, self.busiest = seconds, 0, 0

    def __call__(self, photo: bytes) -> TagReading:
        self.photos.append(photo)
        self._running += 1
        self.busiest = max(self.busiest, self._running)
        time.sleep(self._seconds)
        self._running -= 1
        return TagReading("1856M94P01", "00482")


async def send(app: FastAPI, *photos: tuple[str, bytes | AsyncIterator[bytes]]) -> list[httpx.Response]:
    """All of them at the same time, each from the address before it."""
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="https://demo.example") as http:
        return await asyncio.gather(*(http.post(TAG, content=photo, headers={"X-Forwarded-For": address})
                                      for address, photo in photos))


async def rounds(app: FastAPI, *groups: list[tuple[str, bytes | AsyncIterator[bytes]]]) -> list[list[int]]:
    """One group after the other."""
    return [[answer.status_code for answer in await send(app, *photos)] for photos in groups]


async def stuck() -> AsyncIterator[bytes]:
    """A photo that never arrives completely."""
    yield b"the first piece"
    await asyncio.sleep(5)


def test_a_photo_over_the_limit_is_refused_while_it_arrives() -> None:
    sent, piece = [], b"0" * 65536

    async def pieces() -> AsyncIterator[bytes]:
        for number in range(1000):  # 64 MB
            sent.append(number)
            yield piece

    refused = asyncio.run(send(create_demo(), (ANNA, pieces())))[0]
    assert refused.status_code == 413 and "12 MB" in refused.json()["detail"]
    assert len(sent) == MAX_BYTES // len(piece) + 1


def test_photos_are_read_one_at_a_time_and_only_a_few_may_wait() -> None:
    reader = Reader()
    crowd = [(f"203.0.113.{number}", b"photo") for number in range(PLACES + 3)]
    answers = asyncio.run(send(create_demo(tag_reader=reader), *crowd))
    assert [answer.status_code for answer in answers] == [200] * PLACES + [503] * 3
    assert reader.busiest == 1
    assert "try again" in answers[-1].json()["detail"] and int(answers[-1].headers["retry-after"]) > 0


def test_uploads_that_never_end_keep_nobody_else_out(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(demo, "UPLOAD_SECONDS", 0.5)
    photos = [*((ANNA, stuck()) for _ in range(PLACES)), (BEN, b"photo")]
    assert asyncio.run(rounds(create_demo(tag_reader=Reader()), photos)) == [
        [408] * PLACES_PER_VISITOR + [503] * (PLACES - PLACES_PER_VISITOR) + [200]]


def test_a_photo_that_never_arrives_gives_up_its_place(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(demo, "PLACES_PER_VISITOR", 1)
    monkeypatch.setattr(demo, "UPLOAD_SECONDS", 0.05)
    app = create_demo(tag_reader=Reader())
    assert asyncio.run(rounds(app, [(ANNA, stuck())], [(ANNA, b"photo")])) == [[408], [200]]


def test_visitors_take_turns() -> None:
    reader = Reader()
    photos = [(ANNA, b"first"), (ANNA, b"second"), (ANNA, b"third"), (BEN, b"of the other visitor")]
    asyncio.run(send(create_demo(tag_reader=reader), *photos))
    assert reader.photos == [b"first", b"of the other visitor", b"second", b"third"]


def test_one_visitor_can_send_only_so_many_photos_a_minute() -> None:
    each = [[(ANNA, b"photo")]] * (VISITOR_LIMIT + 1)
    answers = asyncio.run(rounds(create_demo(tag_reader=Reader(0)), *each, [(BEN, b"photo")]))
    assert answers == [[200]] * VISITOR_LIMIT + [[429], [200]]


def test_a_photo_that_was_refused_does_not_count(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(demo, "PLACES_PER_VISITOR", 1)
    monkeypatch.setattr(demo, "VISITOR_LIMIT", 2)
    three, one = [(ANNA, b"photo")] * 3, [(ANNA, b"photo")]
    assert asyncio.run(rounds(create_demo(tag_reader=Reader()), three, one, one)) == [[200, 503, 503], [200], [429]]


def key(peer: str, came_through: str = "") -> str:
    headers = [(b"x-forwarded-for", came_through.encode())] if came_through else []
    return visitor_key(Request({"type": "http", "client": (peer, 5000), "headers": headers}))


AZURE = "100.100.0.4"  # every request comes from there


@pytest.mark.parametrize(("one", "other"), [
    (key(AZURE, f"198.51.100.1, {ANNA}"), key(AZURE, f"198.51.100.2, {ANNA}")),  # Azure adds the real one at the end
    (key(AZURE, "2001:db8:1:2::1"), key(AZURE, "2001:db8:1:2:ffff::9")),  # one connection has all of these
    (key(AZURE, ANNA), key(AZURE, f"::ffff:{ANNA}")),
    (key("8.8.8.8", ANNA), key("8.8.8.8", BEN)),  # nothing stands in between, so the visitor wrote this
    (key(AZURE, "unknown"), key(AZURE))])
def test_different_addresses_can_belong_to_one_visitor(one: str, other: str) -> None:
    assert one == other


@pytest.mark.parametrize(("one", "other"), [(ANNA, BEN), ("2001:db8:1:2::1", "2001:db8:1:3::1")])
def test_neighbours_are_different_visitors(one: str, other: str) -> None:
    assert key(AZURE, one) != key(AZURE, other)


def test_visitors_who_left_are_forgotten() -> None:
    now = [0.0]
    window = SlidingWindow(limit=1, window=60, clock=lambda: now[0])
    for number in range(100):
        window.record(f"visitor {number}")
    now[0] = 61
    window.record("somebody new")
    assert list(window._hits) == ["somebody new"]


@pytest.mark.parametrize("whole", [True, False], ids=["while waiting", "while sending"])
def test_nothing_is_read_for_a_visitor_who_has_left(whole: bool, caplog: pytest.LogCaptureFixture) -> None:
    asked: list[bytes] = []
    messages = iter([{"type": "http.request", "body": b"photo", "more_body": not whole}])

    async def receive() -> dict:
        return next(messages, {"type": "http.disconnect"})

    async def ignore(_: dict) -> None:
        """Nobody is there to get the answer."""

    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "scheme": "https",
             "path": TAG, "raw_path": TAG.encode(), "query_string": b"", "root_path": "", "headers": [],
             "client": ("203.0.113.9", 40000), "server": ("demo.example", 443)}
    asyncio.run(create_demo(tag_reader=asked.append)(scope, receive, ignore))
    assert asked == []
    assert not [record for record in caplog.records if record.levelno >= logging.ERROR]


@pytest.mark.parametrize(("name", "value"), [("PARTS_DESK_OPS_TOKEN", "t" * 30),
                                             ("PARTS_DESK_DATABASE_URL", "postgresql://desk:pw@db/parts")])
def test_a_demo_does_not_start_with_secrets_that_it_would_ignore(name: str, value: str) -> None:
    with pytest.raises(RuntimeError, match="PARTS_DESK_PUBLIC_DEMO") as refused:
        create_app(Settings.from_env({"PARTS_DESK_PUBLIC_DEMO": "1", name: value}))
    assert value not in str(refused.value)
