"""Requests are signed in and size-checked from their headers, before any body is read."""
import asyncio
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from test_api import AUTH, FIXTURES, TOKEN, make_client, post

from partsdesk.api.deps import ANALYSIS_LIMIT
from partsdesk.rules import GE_FOOTER_RULE
from partsdesk.service import InspectionService
from partsdesk.storage.evidence import EvidenceStore
from partsdesk.vision.images import MAX_BYTES
from partsdesk.vision.qr import TagReading

UPLOAD = "/api/inspections/0123456789ab/uploads/tag"


def send_without_a_body(app, path: str, headers: dict[str, str]) -> int:
    """Send only the request line and headers, and fail if the app asks for the body."""
    sent: list[dict] = []

    async def receive() -> dict:
        raise AssertionError("The body was read.")

    async def send(message: dict) -> None:
        sent.append(message)

    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "scheme": "https",
             "path": path, "raw_path": path.encode(), "query_string": b"", "root_path": "",
             "headers": [(name.lower().encode(), value.encode()) for name, value in headers.items()],
             "client": ("203.0.113.9", 40000), "server": ("parts-desk.example", 443)}
    asyncio.run(app(scope, receive, send))
    return sent[0]["status"]


@pytest.mark.parametrize("path", [UPLOAD, "/api/inspections"])
def test_anonymous_requests_are_refused_before_the_body_is_read(tmp_path: Path, path: str) -> None:
    _, app = make_client(tmp_path)
    kind = "multipart/form-data; boundary=x" if path == UPLOAD else "application/json"
    assert send_without_a_body(app, path, {"Content-Type": kind, "Content-Length": "60000000"}) == 401


@pytest.mark.parametrize("length", [str(MAX_BYTES * 3), "9" * 5000])
def test_a_declared_length_over_the_limit_is_refused_before_reading(tmp_path: Path, length: str) -> None:
    _, app = make_client(tmp_path)
    assert send_without_a_body(app, UPLOAD, {**AUTH, "Content-Length": length}) == 413


@pytest.mark.parametrize(("path", "size"), [(UPLOAD, MAX_BYTES * 2), ("/api/inspections", 200_000)])
def test_a_streamed_body_stops_at_the_limit(tmp_path: Path, path: str, size: int) -> None:
    client, _ = make_client(tmp_path)
    head = b'--x\r\nContent-Disposition: form-data; name="photo"; filename="a.png"\r\n\r\n'

    def chunks() -> Iterator[bytes]:
        yield head
        for _ in range(size // 65536 + 1):
            yield b"0" * 65536

    kind = "multipart/form-data; boundary=x" if path == UPLOAD else "application/json"
    with client:
        response = client.post(path, headers={**AUTH, "Content-Type": kind}, content=chunks())
    assert response.status_code == 413


def test_bad_tokens_from_others_never_lock_the_operator_out(tmp_path: Path) -> None:
    client, _ = make_client(tmp_path)
    with client:
        for _ in range(15):
            client.get("/api/config", headers={"Authorization": "Bearer guess"})
        assert client.get("/api/config", headers={"Authorization": "Bearer guess"}).status_code == 429
        assert client.get("/api/config", headers=AUTH).status_code == 200


def test_refusals_keep_the_security_headers(tmp_path: Path) -> None:
    client, _ = make_client(tmp_path)
    with client:
        refused = client.get("/api/config")
    assert refused.status_code == 401 and TOKEN not in refused.text
    assert refused.headers["cache-control"] == "no-store"
    assert "default-src 'self'" in refused.headers["content-security-policy"]
    assert refused.headers["strict-transport-security"].startswith("max-age=")


def test_only_a_few_photos_are_analyzed_at_once(tmp_path: Path) -> None:
    client, app = make_client(tmp_path)
    lock, running, busiest = threading.Lock(), [0], [0]

    def slow_reader(_: bytes) -> TagReading:
        with lock:
            running[0] += 1
            busiest[0] = max(busiest[0], running[0])
        time.sleep(0.05)
        with lock:
            running[0] -= 1
        return TagReading("1856M94P01", "00482")

    app.state.service = InspectionService(tmp_path / "slow.sqlite3", EvidenceStore(tmp_path / "slow"),
                                          GE_FOOTER_RULE, tag_reader=slow_reader)
    with client:
        cases = [post(client, "/api/inspections").json()["id"] for _ in range(6)]

    async def upload_all() -> list[int]:
        photo = (FIXTURES / "tag.png").read_bytes()
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="https://desk.example") as http:
            sent = await asyncio.gather(*(http.post(f"/api/inspections/{key}/uploads/tag", headers=AUTH,
                                                    files={"photo": ("tag.png", photo, "image/png")})
                                          for key in cases))
        return [response.status_code for response in sent]

    assert asyncio.run(upload_all()) == [200] * 6
    assert busiest[0] == ANALYSIS_LIMIT
