"""The live-call adapter is optional: off by default, and unknown to the rest of the app."""
import ast
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from partsdesk.api.app import create_app
from partsdesk.config import Settings
from partsdesk.domain import CaptureKind
from partsdesk.inputs.disabled import NoLiveInput
from partsdesk.inputs.live_call.adapter import LiveCallInput
from partsdesk.inputs.live_call.speech.prompts import CERTIFICATE_REQUEST, CERTIFICATE_RETAKE, FRAMING_CUE
from test_api import AUTH, LIVE, make_client, post

ROOT = Path(__file__).resolve().parents[1]
INPUTS = ROOT / "src/partsdesk/inputs"
PROVIDER_WORDS = ("live_call", "chert", "livekit")
CASE = "abcdef012345"


def imported_names(path: Path) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            names |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            names |= {f"{node.module or ''}.{alias.name}" for alias in node.names}
    return names


def provider_imports(path: Path) -> set[str]:
    return {name for name in imported_names(path) if any(word in name.lower() for word in PROVIDER_WORDS)}


# Import boundary ----------------------------------------------------------

def test_nothing_outside_inputs_imports_live_call_code() -> None:
    files = [path for folder in ("src", "scripts", "web/api") for path in (ROOT / folder).rglob("*.py")
             if not path.is_relative_to(INPUTS)]
    assert len(files) > 15
    assert {str(path.relative_to(ROOT)): found for path in files if (found := provider_imports(path))} == {}


def test_only_the_registry_reaches_into_the_live_call_package() -> None:
    assert {path.name for path in INPUTS.glob("*.py") if provider_imports(path)} == {"registry.py"}


def test_default_app_starts_without_loading_live_call_code(tmp_path: Path) -> None:
    script = ("import sys\n"
              "from partsdesk.api.app import create_app\n"
              "from partsdesk.config import Settings\n"
              "create_app(Settings.from_env({'PARTS_DESK_DATA_DIR': sys.argv[1]}))\n"
              "print([name for name in sys.modules if 'live_call' in name or name.split('.')[0] == 'livekit'])\n")
    done = subprocess.run([sys.executable, "-c", script, str(tmp_path)],  # noqa: S603 - fixed interpreter and script
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "[]"


# Feature flag -------------------------------------------------------------

@pytest.mark.parametrize("flag", ["", "0", "true", "yes"])
def test_live_calls_stay_off_unless_the_flag_is_exactly_one(tmp_path: Path, flag: str) -> None:
    app = create_app(Settings.from_env({"PARTS_DESK_DATA_DIR": str(tmp_path), "PARTS_DESK_LIVE": flag}))
    assert isinstance(app.state.live_input, NoLiveInput)


def test_live_flag_loads_the_live_call_adapter(tmp_path: Path) -> None:
    _, app = make_client(tmp_path, LIVE)
    assert isinstance(app.state.live_input, LiveCallInput)


@pytest.mark.parametrize(("method", "path"), [
    ("POST", "expect-photo"), ("POST", "facetime"), ("POST", "facetime/end"), ("POST", "capture-tag"),
    ("GET", "preview"),
])
def test_disabled_live_routes_need_sign_in_and_then_say_they_are_off(tmp_path: Path, method: str, path: str) -> None:
    client, _ = make_client(tmp_path)
    with client:
        url = f"/api/inspections/{CASE}/{path}"
        assert client.request(method, url).status_code == 401
        refused = client.request(method, url, headers=AUTH)
        assert refused.status_code == 503 and "off" in refused.json()["detail"]


def test_disabled_webhook_is_throttled(tmp_path: Path) -> None:
    client, _ = make_client(tmp_path)
    with client:
        codes = [client.post("/api/chert/messages", content=b"{}").status_code for _ in range(121)]
    assert codes[0] == 503 and codes[-1] == 429


def test_confirm_retake_and_close_work_with_live_calls_off(tmp_path: Path) -> None:
    client, _ = make_client(tmp_path)
    with client:
        key = post(client, "/api/inspections").json()["id"]
        first = post(client, f"/api/inspections/{key}/fixtures", {"variant": "tag"}).json()["pending"]["id"]
        assert post(client, f"/api/inspections/{key}/captures/{first}/retake").status_code == 200
        second = post(client, f"/api/inspections/{key}/fixtures", {"variant": "tag"}).json()["pending"]["id"]
        assert post(client, f"/api/inspections/{key}/captures/{second}/confirm").status_code == 200
        assert post(client, f"/api/inspections/{key}/close").json()["stage"] == "closed"


# Spoken prompts when a call is active -------------------------------------

class RecordingCalls:
    def __init__(self) -> None:
        self.log: list[tuple[str, ...]] = []

    def say(self, inspection_id: str, text: str) -> bool:
        self.log.append(("say", inspection_id, text))
        return True

    def clear_prompts(self, inspection_id: str) -> None:
        self.log.append(("clear", inspection_id))

    def request_end(self, inspection_id: str) -> bool:
        self.log.append(("end", inspection_id))
        return True


@pytest.fixture
def calls() -> RecordingCalls:
    return RecordingCalls()


@pytest.fixture
def adapter(calls: RecordingCalls) -> LiveCallInput:
    return LiveCallInput(SimpleNamespace(), None, calls=calls)


def test_confirmed_tag_asks_the_caller_for_the_certificate(adapter: LiveCallInput, calls: RecordingCalls) -> None:
    adapter.tag_confirmed(CASE)
    assert calls.log == [("say", CASE, CERTIFICATE_REQUEST)]


@pytest.mark.parametrize(("kind", "prompt"), [(CaptureKind.TAG, FRAMING_CUE),
                                              (CaptureKind.CERTIFICATE, CERTIFICATE_RETAKE)])
def test_retake_drops_stale_prompts_before_the_new_cue(adapter: LiveCallInput, calls: RecordingCalls,
                                                       kind: CaptureKind, prompt: str) -> None:
    adapter.retake_requested(CASE, kind)
    assert calls.log == [("clear", CASE), ("say", CASE, prompt)]


def test_closing_the_inspection_ends_the_call(adapter: LiveCallInput, calls: RecordingCalls) -> None:
    adapter.inspection_closed(CASE)
    assert calls.log == [("clear", CASE), ("end", CASE)]


def test_worksheet_actions_reach_the_active_adapter(tmp_path: Path) -> None:
    app = create_app(Settings.from_env({"PARTS_DESK_DATA_DIR": str(tmp_path)}))
    seen: list[tuple[str, ...]] = []
    quiet = app.state.live_input
    app.state.live_input = SimpleNamespace(
        running=quiet.running,
        tag_confirmed=lambda key: seen.append(("tag", key)),
        retake_requested=lambda key, kind: seen.append(("retake", key, str(kind))),
        inspection_closed=lambda key: seen.append(("closed", key)))
    with TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 50000)) as client:
        key = client.post("/api/inspections", json={}).json()["id"]
        base = f"/api/inspections/{key}"
        first = client.post(f"{base}/fixtures", json={"variant": "tag"}).json()["pending"]["id"]
        client.post(f"{base}/captures/{first}/retake", json={})
        second = client.post(f"{base}/fixtures", json={"variant": "tag"}).json()["pending"]["id"]
        client.post(f"{base}/captures/{second}/confirm", json={})
        client.post(f"{base}/close", json={})
    assert seen == [("retake", key, "tag"), ("tag", key), ("closed", key)]
