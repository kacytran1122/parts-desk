"""Part photos over HTTP, with a stand-in for the part model."""
from __future__ import annotations

import json
from pathlib import Path

import cv2
import pytest
from bench_scene import training_scene
from fastapi.testclient import TestClient
from make_fixtures import NOTICE_PART, SERIAL
from part_model import FakeSession, seen

from partsdesk.api.app import create_app
from partsdesk.config import Settings
from partsdesk.vision.detector import DetectorError, PartDetector

TOKEN = "test-operator-token-0123456789"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
FIXTURES = Path(__file__).resolve().parents[1] / "src/partsdesk/static/fixtures"
PHOTO = FIXTURES / "part.jpg"


def settings(tmp_path: Path, **more: str) -> Settings:
    return Settings.from_env({"PARTS_DESK_DATA_DIR": str(tmp_path / "data"), "PARTS_DESK_OPS_TOKEN": TOKEN, **more})


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    scene = training_scene(cv2.imread(str(FIXTURES / "tag.png")), NOTICE_PART, SERIAL)
    bushing = seen("metal cylinder", scene.camera.project(scene.bushing.rims()), cv2.imread(str(PHOTO)))
    monkeypatch.setattr(PartDetector, "load", lambda path: PartDetector(FakeSession(bushing)))
    model = tmp_path / "part-model.onnx"
    model.write_bytes(b"stand-in")
    return TestClient(create_app(settings(tmp_path, PARTS_DESK_PART_MODEL=str(model), PARTS_DESK_QR_WIDTH_MM="70")))


def post(client: TestClient, path: str, body: dict | None = None) -> dict:
    response = client.post(path, headers=AUTH, json=body or {})
    assert response.status_code == 200, response.text
    return response.json()


def reviewed(client: TestClient) -> str:
    """The address of an inspection with both papers confirmed."""
    base = f"/api/inspections/{post(client, '/api/inspections')['id']}"
    for variant in ("tag", "missing"):
        pending = post(client, f"{base}/fixtures", {"variant": variant})["pending"]
        post(client, f"{base}/captures/{pending['id']}/confirm")
    return base


def test_the_training_photo_of_the_part_goes_all_the_way_to_the_report(client) -> None:
    with client:
        base = reviewed(client)
        assert client.get(base, headers=AUTH).json()["part"] is None
        body = post(client, f"{base}/fixtures", {"variant": "part"})
        assert (body["stage"], body["pending"]["kind"]) == ("confirming_part", "part")
        capture = f"{base}/captures/{body['pending']['id']}"
        original = client.get(f"{capture}/original", headers=AUTH)
        assert original.headers["content-type"] == "image/jpeg" and original.content == PHOTO.read_bytes()
        for subject in ("part", "part_tag", "size"):
            crop = client.get(f"{capture}/findings/{subject}", headers=AUTH)
            assert crop.status_code == 200 and crop.headers["content-type"] == "image/png"
        assert client.get(f"{capture}/findings/data_plate", headers=AUTH).status_code == 404

        post(client, f"{capture}/confirm")
        report = client.get(f"{base}/report", headers=AUTH).json()
        assert report["stage"] == "review_ready" and report["part"]["agent_findings"][0]["value"] == "metal cylinder"
        questions = {point["subject"]: point["sides"] for point in report["judge"]["open_questions"]}
        assert questions["part"] == [
            {"who": "Certificate", "value": "BUSHING"}, {"who": "Detector", "value": "metal cylinder"}]


def test_an_uploaded_part_photo_can_be_retaken_but_not_corrected(client) -> None:
    with client:
        base = reviewed(client)
        body = client.post(f"{base}/uploads/part", headers=AUTH,
                           files={"photo": ("part.jpg", PHOTO.read_bytes(), "image/jpeg")}).json()
        capture = f"{base}/captures/{body['pending']['id']}"
        refused = client.post(f"{capture}/confirm", headers=AUTH, json={"serial": "00428"})
        assert refused.status_code == 422 and "nothing to correct" in refused.json()["detail"]
        assert post(client, f"{capture}/retake")["stage"] == "review_ready"


def width_of_the_part(body: dict) -> int:
    size = next(finding for finding in body["pending"]["agent_findings"] if finding["subject"] == "size")
    return int(size["value"].split(" ")[0])


def test_the_training_photo_is_measured_with_its_own_code_and_an_upload_with_the_configured_one(client) -> None:
    with client:
        base = reviewed(client)
        body = post(client, f"{base}/fixtures", {"variant": "part"})
        assert width_of_the_part(body) == pytest.approx(48, abs=1)  # its code is 35 mm wide
        post(client, f"{base}/captures/{body['pending']['id']}/retake")
        body = client.post(f"{base}/uploads/part", headers=AUTH, files={"photo": PHOTO.read_bytes()}).json()
        assert width_of_the_part(body) == pytest.approx(96, abs=3)  # the server is set to 70 mm


def test_an_uploaded_part_photo_may_come_with_its_camera(client) -> None:
    camera = json.loads(PHOTO.with_suffix(".json").read_text())["camera"]
    with client:
        base = reviewed(client)
        address, photo = f"{base}/uploads/part", {"photo": PHOTO.read_bytes()}
        for wrong, message in ({"fx": -1}, "Check: fx."), ({"secret-key": 1}, "only the known fields"):
            refused = client.post(address, headers=AUTH, files=photo, data={"camera": json.dumps({**camera, **wrong})})
            assert refused.status_code == 422 and message in refused.json()["detail"]
            assert "secret-key" not in refused.text
        body = client.post(address, headers=AUTH, files=photo, data={"camera": json.dumps(camera)}).json()
        size = next(finding for finding in body["pending"]["agent_findings"] if finding["subject"] == "size")
        assert size["source"] == "QR code as a ruler, with camera data"


def test_the_configuration_says_whether_part_photos_can_be_checked(client, tmp_path) -> None:
    with client, TestClient(create_app(settings(tmp_path / "other"))) as plain:
        assert client.get("/api/config", headers=AUTH).json() == {"mode": "drill", "part_photos": True}
        assert plain.get("/api/config", headers=AUTH).json() == {"mode": "drill"}


def test_a_server_without_the_model_refuses_part_photos_clearly(tmp_path) -> None:
    with TestClient(create_app(settings(tmp_path))) as plain:
        base = reviewed(plain)
        refused = plain.post(f"{base}/fixtures", headers=AUTH, json={"variant": "part"})
        assert refused.status_code == 503 and "no part model" in refused.json()["detail"]


def test_the_app_does_not_start_with_a_file_that_is_not_the_part_model(tmp_path) -> None:
    (tmp_path / "wrong.onnx").write_bytes(b"not a model")
    with pytest.raises(DetectorError, match="wrong.onnx"):
        create_app(settings(tmp_path, PARTS_DESK_PART_MODEL=str(tmp_path / "wrong.onnx")))
