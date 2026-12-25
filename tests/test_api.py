import hashlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from partsdesk.api.app import create_app
from partsdesk.config import Settings

TOKEN = "test-operator-token-0123456789"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
FIXTURES = Path(__file__).resolve().parents[1] / "src/partsdesk/static/fixtures"


def make_client(tmp_path: Path):
    app = create_app(Settings.from_env({"PARTS_DESK_DATA_DIR": str(tmp_path), "PARTS_DESK_OPS_TOKEN": TOKEN}))
    return TestClient(app), app


def post(client: TestClient, path: str, body: dict | None = None):
    return client.post(path, headers=AUTH, json=body or {})


def start_with_confirmed_tag(client: TestClient) -> str:
    key = post(client, "/api/inspections").json()["id"]
    pending = post(client, f"/api/inspections/{key}/fixtures", {"variant": "tag"}).json()["pending"]
    post(client, f"/api/inspections/{key}/captures/{pending['id']}/confirm")
    return key


def test_operator_token_is_required(tmp_path: Path) -> None:
    client, _ = make_client(tmp_path)
    with client:
        assert client.post("/api/inspections").status_code == 401
        assert client.post("/api/inspections", headers={"Authorization": "Bearer wrong"}).status_code == 401
        assert post(client, "/api/inspections").status_code == 200


def test_repeated_bad_tokens_are_throttled(tmp_path: Path) -> None:
    client, _ = make_client(tmp_path)
    with client:
        codes = [client.get("/api/config", headers={"Authorization": "Bearer nope"}).status_code for _ in range(12)]
        assert codes[:10] == [401] * 10 and codes[-1] == 429


def test_local_drill_without_token_allows_same_origin_only(tmp_path: Path) -> None:
    settings = Settings.from_env({"PARTS_DESK_DATA_DIR": str(tmp_path)})
    local = TestClient(create_app(settings), base_url="http://127.0.0.1:8000", client=("127.0.0.1", 50000))
    rebound = TestClient(create_app(settings), base_url="http://attacker.example", client=("127.0.0.1", 50001))
    remote = TestClient(create_app(settings), client=("10.0.0.5", 50000))
    with local, rebound, remote:
        assert local.post("/api/inspections", json={}).status_code == 200
        assert local.post("/api/inspections", json={}, headers={"Origin": "http://127.0.0.1:8000"}).status_code == 200
        assert local.post("/api/inspections", json={}, headers={"Origin": "https://evil.example"}).status_code == 403
        assert local.post("/api/inspections", json={}, headers={"X-Forwarded-For": "203.0.113.9"}).status_code == 401
        assert rebound.post("/api/inspections", json={}).status_code == 401  # DNS rebinding: Host is not local
        assert remote.post("/api/inspections", json={}).status_code == 401


def test_app_refuses_to_start_with_a_weak_token(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError):
        create_app(Settings.from_env({"PARTS_DESK_DATA_DIR": str(tmp_path), "PARTS_DESK_OPS_TOKEN": "short"}))


def test_drill_judging_case_over_http(tmp_path: Path) -> None:
    client, _ = make_client(tmp_path)
    with client:
        key = start_with_confirmed_tag(client)
        body = post(client, f"/api/inspections/{key}/fixtures", {"variant": "missing"}).json()
        assert body["stage"] == "confirming_certificate" and body["pending"]["visibility"] == "section_missing"
        capture_id = body["pending"]["id"]
        body = post(client, f"/api/inspections/{key}/captures/{capture_id}/confirm").json()
        results = {item["check"]: item["result"] for item in body["findings"]}
        assert results == {"identifier_agreement": "match", "issuer_template": "issuer_verification_needed",
                           "faa_notice_scope": "part_named_in_notice"}
        assert body["review_status"] == "inspector_review_needed" and "00482" in body["issuer_draft"]
        assert client.get(f"/api/inspections/{key}", headers=AUTH).headers["cache-control"] == "no-store"

        crop = client.get(f"/api/inspections/{key}/captures/{capture_id}/crop", headers=AUTH)
        assert crop.headers["content-type"] == "image/png"
        assert crop.headers["cache-control"] == "no-store" and crop.headers["x-content-type-options"] == "nosniff"

        report = client.get(f"/api/inspections/{key}/report", headers=AUTH)
        assert "attachment" in report.headers["content-disposition"]
        assert report.json()["exported_at"] and report.json()["certificate"]["original_sha256"]


def test_correction_is_recorded_alongside_raw_value(tmp_path: Path) -> None:
    client, _ = make_client(tmp_path)
    with client:
        key = start_with_confirmed_tag(client)
        pending = post(client, f"/api/inspections/{key}/fixtures", {"variant": "mismatch"}).json()["pending"]
        body = post(client, f"/api/inspections/{key}/captures/{pending['id']}/confirm", {"serial": "00482"}).json()
        assert body["certificate"]["raw"]["serial"] == "00428"
        assert body["certificate"]["corrected_fields"] == ["serial"]


def test_conflicts_and_validation_errors(tmp_path: Path) -> None:
    client, _ = make_client(tmp_path)
    with client:
        key = post(client, "/api/inspections").json()["id"]
        first = post(client, f"/api/inspections/{key}/fixtures", {"variant": "tag"}).json()["pending"]["id"]
        post(client, f"/api/inspections/{key}/fixtures", {"variant": "tag"})
        stale = post(client, f"/api/inspections/{key}/captures/{first}/confirm")
        assert stale.status_code == 409 and "active candidate" in stale.json()["detail"]
        assert post(client, f"/api/inspections/{key}/fixtures", {"variant": "missing"}).status_code == 409
        assert post(client, f"/api/inspections/{key}/fixtures", {"variant": "../etc"}).status_code == 422
        assert client.get("/api/inspections/000000000000", headers=AUTH).status_code == 404
        assert client.get("/api/inspections/not-an-id", headers=AUTH).status_code == 422
        upload = client.post(f"/api/inspections/{key}/uploads/tag", headers=AUTH,
                             files={"photo": ("x.gif", b"GIF89a", "image/gif")})
        assert upload.status_code == 422


def test_refused_requests_never_repeat_submitted_text(tmp_path: Path) -> None:
    client, _ = make_client(tmp_path)
    with client:
        key = post(client, "/api/inspections").json()["id"]
        photo = ("tag.png", (FIXTURES / "tag.png").read_bytes(), "image/png")
        answers = [
            client.post(f"/api/inspections/{key}/uploads/tag", headers=AUTH,
                        files={"photo": photo, "camera": ("<img src=x>APPROVED.json", b"APPROVED", "text/plain")}),
            client.post(f"/api/inspections/{key}/uploads/tag", headers=AUTH, data={"photo": "APPROVED"}),
            post(client, f"/api/inspections/{key}/fixtures", {"variant": "APPROVED", "<b>APPROVED</b>": 1}),
            client.get("/api/inspections/APPROVED", headers=AUTH)]
    for answer in answers:
        assert answer.status_code == 422 and "APPROVED" not in answer.text and answer.json()["detail"]
    assert "camera" in answers[0].text and "variant" in answers[2].text  # but the field is named


def test_upload_events_and_close(tmp_path: Path) -> None:
    client, _ = make_client(tmp_path)
    with client:
        key = post(client, "/api/inspections").json()["id"]
        upload = client.post(f"/api/inspections/{key}/uploads/tag", headers=AUTH,
                             files={"photo": ("tag.png", (FIXTURES / "tag.png").read_bytes(), "image/png")})
        assert upload.json()["pending"]["source"] == "inspector_upload"
        events = client.get(f"/api/inspections/{key}/events?after=1", headers=AUTH).json()
        assert events["events"][0]["seq"] == 2 and events["last_seq"] >= 2
        assert post(client, f"/api/inspections/{key}/close").json()["stage"] == "closed"


def test_retake_returns_to_capture_stage(tmp_path: Path) -> None:
    client, _ = make_client(tmp_path)
    with client:
        key = post(client, "/api/inspections").json()["id"]
        pending = post(client, f"/api/inspections/{key}/fixtures", {"variant": "tag"}).json()["pending"]
        body = post(client, f"/api/inspections/{key}/captures/{pending['id']}/retake").json()
        assert body["stage"] == "awaiting_tag" and body["pending"] is None


def test_health_is_public_but_configuration_is_private(tmp_path: Path) -> None:
    client, _ = make_client(tmp_path)
    with client:
        health = client.get("/healthz")
        assert health.status_code == 200 and health.json() == {"status": "ok"}
        assert client.get("/api/config").status_code == 401
        assert client.get("/api/config", headers=AUTH).json() == {"mode": "drill"}


def test_browsers_ask_before_they_use_a_page_or_its_script_again(tmp_path: Path) -> None:
    client, _ = make_client(tmp_path)
    with client:
        for path in ("/", "/desk", "/static/assets/desk.js", "/static/assets/desk.css"):
            assert client.get(path).headers["cache-control"] == "no-cache", path
        script = client.get("/static/assets/desk.js")
        same = client.get("/static/assets/desk.js", headers={"If-None-Match": script.headers["etag"]})
        assert same.status_code == 304 and same.headers["cache-control"] == "no-cache"


def test_index_has_security_headers(tmp_path: Path) -> None:
    client, _ = make_client(tmp_path)
    with client:
        page = client.get("/")
        assert page.status_code == 200 and "Parts Desk" in page.text
        assert "default-src 'self'" in page.headers["content-security-policy"]
        assert page.headers["x-frame-options"] == "DENY"
        assert page.headers["permissions-policy"].startswith("camera=(self), microphone=()"), "only our page may"


@pytest.mark.parametrize(("path", "heading"), [("/", "Does the paper"), ("/desk", "Scan the part")])
def test_landing_page_and_worksheet_open_without_a_token(tmp_path: Path, path: str, heading: str) -> None:
    client, _ = make_client(tmp_path)
    with client:
        page = client.get(path)
        assert page.status_code == 200 and heading in page.text
        assert "script-src 'self'" in page.headers["content-security-policy"]


def test_the_page_offers_its_source_code(tmp_path: Path) -> None:
    """The license asks for this wherever people use the app over a network."""
    client, _ = make_client(tmp_path)
    with client:
        page = client.get("/").text
    assert 'href="https://github.com/kacytran1122/parts-desk"' in page and "AGPL-3.0" in page


def test_agent_findings_and_the_judge_are_in_the_worksheet_and_the_report(tmp_path: Path) -> None:
    client, _ = make_client(tmp_path)
    with client:
        key = start_with_confirmed_tag(client)
        pending = post(client, f"/api/inspections/{key}/fixtures", {"variant": "mismatch"}).json()
        assert pending["judge"] is None
        serial = next(item for item in pending["pending"]["agent_findings"] if item["subject"] == "serial_number")
        assert (serial["agent"], serial["value"], serial["source"]) == ("paper_agent", "00428", "RapidOCR")
        capture = f"/api/inspections/{key}/captures/{pending['pending']['id']}"
        crop = client.get(f"{capture}/findings/serial_number", headers=AUTH)
        assert crop.headers["content-type"] == "image/png" and crop.headers["cache-control"] == "no-store"
        assert hashlib.sha256(crop.content).hexdigest() == serial["crop_sha256"] and serial["has_crop"]
        assert client.get(f"{capture}/findings/serial_number").status_code == 401
        assert client.get(f"{capture}/findings/anything", headers=AUTH).status_code == 422

        post(client, f"{capture}/confirm")
        report = client.get(f"/api/inspections/{key}/report", headers=AUTH).json()
        assert report["judge"]["decision"] == "human_review" and "inspector" in report["judge"]["summary"]
        point = report["judge"]["disagreements"][0]
        assert point.pop("reference")["source"] == "14 CFR 45.15(c)"
        assert point == {
            "subject": "serial_number", "statement": "The part tag and the certificate give different serial numbers.",
            "sides": [{"who": "Part tag", "value": "00482"}, {"who": "Certificate", "value": "00428"}]}
