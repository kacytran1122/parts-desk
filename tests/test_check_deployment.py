"""The deployment check carries the operator token, so it must not leak it."""
from __future__ import annotations

import threading
import urllib.error
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import check_deployment
import pytest
from fastapi.testclient import TestClient
from part_model import training_part_reader
from test_api import AUTH, make_client, start_with_confirmed_tag
from test_api import TOKEN as APP_TOKEN

from partsdesk.api import app as full_app
from partsdesk.config import Settings

TOKEN = "not-a-real-token"
WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/ci.yml"


class Listener(HTTPServer):
    """A local server that writes down which paths were asked for, and with which token."""

    def __init__(self, redirect_to: str = "") -> None:
        super().__init__(("127.0.0.1", 0), Handler)
        self.asked: list[tuple[str, str | None]] = []
        self.redirect_to = redirect_to
        self.address = f"http://127.0.0.1:{self.server_port}"
        threading.Thread(target=self.serve_forever, daemon=True).start()


class Handler(BaseHTTPRequestHandler):
    server: Listener

    def do_GET(self) -> None:
        self.server.asked.append((self.path, self.headers["Authorization"]))
        self.send_response(302 if self.server.redirect_to else 200)
        if self.server.redirect_to:
            self.send_header("Location", self.server.redirect_to)
        self.end_headers()
        self.wfile.write(b'{"status": "ok"}')

    def log_message(self, *_: object) -> None:
        """Keep the test output clean."""


@pytest.fixture
def listen() -> Iterator[type[Listener]]:
    servers: list[Listener] = []

    def start(redirect_to: str = "") -> Listener:
        servers.append(Listener(redirect_to))
        return servers[-1]

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


def test_the_health_check_does_not_send_the_token(listen) -> None:
    desk = listen()
    server = check_deployment.Server(desk.address, TOKEN)
    check_deployment.wait_until_healthy(server)
    server.get("/api/config")
    assert desk.asked == [("/healthz", None), ("/api/config", f"Bearer {TOKEN}")]


def test_the_token_does_not_follow_a_redirect(listen) -> None:
    other = listen()
    desk = listen(redirect_to=other.address)
    with pytest.raises(urllib.error.HTTPError):
        check_deployment.Server(desk.address, TOKEN).get("/api/config")
    assert len(desk.asked) == 1 and other.asked == []


def test_a_proxy_never_sees_what_is_sent_to_this_computer(listen, monkeypatch: pytest.MonkeyPatch) -> None:
    desk, proxy = listen(), listen()
    for name in ("no_proxy", "NO_PROXY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("http_proxy", proxy.address)
    check_deployment.Server(desk.address, TOKEN).get("/api/config")
    assert len(desk.asked) == 1 and proxy.asked == []


@pytest.mark.parametrize("address", ["http://desk.example", "ftp://127.0.0.1", "desk.example"])
def test_only_https_is_used_for_other_computers(address: str) -> None:
    with pytest.raises(SystemExit, match="https"):
        check_deployment.Server(address, TOKEN)


def test_a_token_that_cannot_be_sent_is_refused_and_not_repeated(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PARTS_DESK_OPS_TOKEN", f"first-line\n{TOKEN}")
    monkeypatch.setattr("sys.argv", ["check_deployment.py", "http://127.0.0.1:9"])
    monkeypatch.setattr(check_deployment, "START_SECONDS", 0)
    with pytest.raises(SystemExit) as stopped:
        check_deployment.main()
    assert "token" in str(stopped.value) and TOKEN not in str(stopped.value)


class RealApp:
    """The app, asked the way the script asks a server."""

    def __init__(self, client: TestClient) -> None:
        self._client = client

    def get(self, path: str) -> bytes:
        return self._client.get(path, headers=AUTH).content

    def post(self, path: str, body: dict | None = None) -> dict:
        return self._client.post(path, headers=AUTH, json=body or {}).json()


def test_the_walk_begins_with_the_part_and_ends_with_a_closed_inspection(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    model = tmp_path / "part-model.onnx"
    model.write_bytes(b"stand-in")
    monkeypatch.setattr(full_app.PartDetector, "load", lambda path: path)
    monkeypatch.setattr(full_app, "PartPhotoReader", lambda *_: training_part_reader())
    client = TestClient(full_app.create_app(Settings(tmp_path / "data", ops_token=APP_TOKEN, part_model=model)))
    number = check_deployment.walk(RealApp(client))
    assert client.get(f"/api/inspections/{number}", headers=AUTH).json()["stage"] == "closed"
    printed, workflow = capsys.readouterr().out, WORKFLOW.read_text()
    waits_for = ["the same photo gives the numbers of the tag", "mismatch photo analyzed"]
    assert sorted(waits_for, key=printed.index) == waits_for
    assert all(f'"{words}"' in workflow for words in waits_for), "a step on GitHub waits for these words"


def test_an_earlier_inspection_has_to_be_there_with_the_same_photos(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    client, _ = make_client(tmp_path)
    key = start_with_confirmed_tag(client)
    check_deployment.look_again(RealApp(client), key)
    assert "its photos are the same: 1" in capsys.readouterr().out
    (photo,) = (tmp_path / "evidence").rglob("*-original.png")
    photo.write_bytes(b"\x89PNG\r\n\x1a\nanother photo")
    with pytest.raises(SystemExit, match="photos are the same"):
        check_deployment.look_again(RealApp(client), key)
    with pytest.raises(SystemExit, match="still there"):
        check_deployment.look_again(RealApp(client), "0123456789ab")


def test_only_the_number_of_an_inspection_is_looked_up(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PARTS_DESK_OPS_TOKEN", TOKEN)
    monkeypatch.setattr("sys.argv", ["check_deployment.py", "http://127.0.0.1:9", "../config"])
    monkeypatch.setattr(check_deployment, "START_SECONDS", 0)
    with pytest.raises(SystemExit, match="number of an inspection"):
        check_deployment.main()


@pytest.mark.parametrize(("size", "right"), [
    ("48 × 48 × 36 mm", True), ("49 × 49 × 35 mm", True), ("48 × 48 × 30 mm", False), ("covers 62 × 38 mm", False),
    (None, False)])
def test_the_training_part_has_to_come_out_with_its_true_size(size: str | None, right: bool) -> None:
    assert check_deployment.is_the_training_part(size) is right
