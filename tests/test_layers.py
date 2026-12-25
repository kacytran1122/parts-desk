"""The layers at work together, in the real service: what one inspection teaches, the next one uses."""
from __future__ import annotations

from collections.abc import Callable

import pytest

from partsdesk.domain import CaptureKind, CaptureSource, Identifiers
from partsdesk.report import Snapshot, to_json
from partsdesk.service import CaptureError, InspectionService

TAG, CERTIFICATE, FIX = CaptureKind.TAG, CaptureKind.CERTIFICATE, CaptureSource.FIXTURE


@pytest.fixture
def with_tag(service: InspectionService, clock, fixture_bytes) -> Callable[[], str]:
    """Opens an inspection a minute after the last one and confirms its tag."""
    def inspect() -> str:
        clock.advance(60)
        key = service.open_inspection("inspector").inspection.id
        waiting = service.capture(key, TAG, fixture_bytes("tag"), FIX)
        return service.confirm(key, waiting.inspection.active_capture_id).inspection.id

    return inspect


@pytest.fixture
def add_certificate(service: InspectionService, fixture_bytes) -> Callable[..., Snapshot]:
    """Photographs a certificate and confirms it, with a correction if one is given."""
    def add(key: str, name: str, typed: str | None = None) -> Snapshot:
        waiting = service.capture(key, CERTIFICATE, fixture_bytes(name), FIX)
        return service.confirm(key, waiting.inspection.active_capture_id, Identifiers(None, typed) if typed else None)

    return add


def next_task(snapshot: Snapshot) -> str:
    return snapshot.plan.next.name


def test_a_correction_in_one_inspection_is_a_hint_in_the_next(service, with_tag, add_certificate, fixture_bytes):
    add_certificate(with_tag(), "mismatch", typed="00482")
    waiting = service.capture(with_tag(), CERTIFICATE, fixture_bytes("mismatch"), FIX)
    texts = [hint["text"] for hint in to_json(waiting)["hints"] if hint["subject"] == "serial_number"]
    assert texts == ["Inspectors have corrected 2 to 8 and 8 to 2 before. Look closely at each 2 and 8."]
    assert waiting.pending().raw.serial == "00428"  # a hint never changes what was read


def test_there_are_no_hints_before_anybody_corrected_something(service, with_tag, add_certificate, fixture_bytes):
    add_certificate(with_tag(), "clean")
    assert service.capture(with_tag(), CERTIFICATE, fixture_bytes("clean"), FIX).hints == ()


def test_the_plan_follows_the_inspection(service, with_tag, add_certificate, fixture_bytes):
    opened = service.open_inspection("inspector")
    assert (next_task(opened), opened.plan.next.who) == ("tag", "QR reader")
    waiting = service.capture(opened.inspection.id, TAG, fixture_bytes("tag"), FIX)
    assert (next_task(waiting), waiting.plan.next.who) == ("tag", "You")
    key = with_tag()
    assert next_task(service.snapshot(key)) == "certificate"
    assert next_task(add_certificate(key, "missing")) == "issuer"  # this server has no part model
    assert service.close(key).plan.next is None


def test_photos_that_fail_twice_change_the_plan_until_one_works(service, with_tag, fixture_bytes):
    key = with_tag()
    usual = service.snapshot(key).plan.next.reason
    for _ in range(2):
        with pytest.raises(CaptureError):
            service.capture(key, CERTIFICATE, b"no picture", FIX)
    assert service.snapshot(key).plan.next.reason.startswith("2 photos in a row could not be used.")
    unusable = service.capture(key, CERTIFICATE, fixture_bytes("cropped"), FIX)
    assert unusable.plan.next.reason.startswith("3 photos")
    assert next_task(unusable) == "certificate" and usual != unusable.plan.next.reason


def test_a_part_that_comes_back_is_noticed_and_planned_for(with_tag, add_certificate):
    first = add_certificate(with_tag(), "missing").inspection
    again = to_json(add_certificate(with_tag(), "clean"))
    (point,) = [point for point in again["judge"]["open_questions"] if point["subject"] == "seen_before"]
    assert "needed a review" in point["statement"]
    assert again["seen_before"] == [
        {"id": first.id, "opened_at": first.created_at, "review_status": "inspector_review_needed"}]
    assert "look_back" in [task["name"] for task in again["plan"]["tasks"]]


def test_the_report_says_where_a_rule_comes_from(with_tag, add_certificate):
    report = to_json(add_certificate(with_tag(), "missing"))
    points = {point["subject"]: point["reference"] for point in
              [*report["judge"]["disagreements"], *report["judge"]["open_questions"]]}
    assert points["issuer_footer"]["source"] == "FAA Form 8130-3"
    assert points["description"]["source"] == report_source(report)
    assert points["part"] is None  # better no source than a wrong one
    tasks = {task["name"]: task["reference"] for task in report["plan"]["tasks"]}
    assert "EASA" in tasks["issuer"]["source"] and "8130-3" in tasks["decide"]["source"]
    assert set(tasks["issuer"]) == {"title", "text", "source", "url"}
    assert set(report["plan"]) == {"goal", "advice", "tasks"}


def report_source(report: dict) -> str:
    return f"FAA notice {report['rule']['notice_id']}"


def test_words_printed_on_a_photo_never_search_the_library(with_tag, add_certificate, monkeypatch):
    asked: list[str] = []
    monkeypatch.setattr("partsdesk.report.find", asked.append)
    report = to_json(add_certificate(with_tag(), "adversarial"))
    assert any("IGNORE" in line for line in report["certificate"]["observations"])
    assert asked and not any("IGNORE" in question or "BUSHING" in question for question in asked)
