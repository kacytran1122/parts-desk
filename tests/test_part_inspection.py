"""The photo of the part after both papers, from the capture to the judge. A stand-in replaces the part model."""
from __future__ import annotations

import hashlib
from collections.abc import Callable

import cv2
import numpy as np
import pytest
from bench_scene import training_scene
from make_fixtures import tag as printed_tag
from part_model import FakeSession, SeenByModel, seen
from storages import kept_photos

from partsdesk.agents.finding import Subject
from partsdesk.domain import CaptureKind, CaptureSource, CaptureStatus, Identifiers, Stage
from partsdesk.rules import GE_FOOTER_RULE
from partsdesk.service import CorrectionError, InspectionService, NotFound, PartPhotosUnavailable, WorkflowError
from partsdesk.storage.factory import Storage
from partsdesk.vision.detector import PartDetector
from partsdesk.vision.images import CaptureError, encode_png
from partsdesk.vision.part_photo import PartPhotoReader

TAG, CERT, PART = CaptureKind.TAG, CaptureKind.CERTIFICATE, CaptureKind.PART
FIX, UPLOAD = CaptureSource.FIXTURE, CaptureSource.UPLOAD


def scene(serial: str = "00482"):  # noqa: ANN201
    tag = cv2.cvtColor(np.asarray(printed_tag(serial)), cv2.COLOR_RGB2BGR)
    return training_scene(tag, "1856M94P01", serial)


PHOTO = scene().draw()
BUSHING = seen("metal cylinder", scene().camera.project(scene().bushing.rims()), PHOTO)


@pytest.fixture
def desk(storage: Storage, clock, fixture_bytes) -> Callable[..., tuple[InspectionService, str]]:
    """A service whose part model sees the given objects, and an inspection with both papers confirmed."""
    def ready(*objects: SeenByModel) -> tuple[InspectionService, str]:
        service = InspectionService(*storage, GE_FOOTER_RULE, clock,
                                    part_reader=PartPhotoReader(PartDetector(FakeSession(*objects))))
        key = service.open_inspection("inspector").inspection.id
        for kind, name in ((TAG, "tag"), (CERT, "missing")):
            photo = service.capture(key, kind, fixture_bytes(name), FIX)
            service.confirm(key, photo.inspection.active_capture_id)
        return service, key

    return ready


def results(snapshot) -> dict:  # noqa: ANN001
    return {finding.check: finding.result for finding in snapshot.findings}


def test_a_confirmed_part_photo_joins_the_record_and_changes_no_check(desk) -> None:
    service, key = desk(BUSHING)
    before = service.snapshot(key)
    waiting = service.capture(key, PART, encode_png(PHOTO), UPLOAD)
    assert waiting.inspection.stage is Stage.CONFIRMING_PART and waiting.confirmed(PART) is None
    after = service.confirm(key, waiting.inspection.active_capture_id)
    assert after.inspection.stage is Stage.REVIEW_READY
    assert (results(after), after.review_status) == (results(before), before.review_status)
    part = after.confirmed(PART)
    assert part.raw == Identifiers("1856M94P01", "00482")
    assert [(finding.subject, finding.value) for finding in part.agent_findings] == [
        (Subject.PART, "cylinder"), (Subject.PART_TAG, "1856M94P01 / 00482"), (Subject.DATA_PLATE, None)]
    for subject in (Subject.PART, Subject.PART_TAG):
        stored = next(finding.crop for finding in part.agent_findings if finding.subject is subject)
        assert hashlib.sha256(service.finding_crop(key, part.id, subject)).hexdigest() == stored.sha256
    assert service.evidence(key, part.id, "crop") == service.finding_crop(key, part.id, Subject.PART)


def test_confirming_a_part_photo_never_reads_like_approving_the_part(desk) -> None:
    service, key = desk(BUSHING)
    waiting = service.capture(key, PART, encode_png(PHOTO), UPLOAD)
    events = service.confirm(key, waiting.inspection.active_capture_id).events
    assert events[-1].detail == "Part photo confirmed by the inspector."
    assert events[-2].detail.startswith("Inspector upload: The part looks like a cylinder.")


def test_a_photo_in_which_nothing_was_found_is_still_the_inspectors_to_judge(desk) -> None:
    service, key = desk()
    waiting = service.capture(key, PART, encode_png(PHOTO), UPLOAD)
    assert waiting.pending().status is CaptureStatus.PENDING
    assert waiting.pending().reason.startswith("No part was found in the photo.")


def test_there_is_nothing_to_correct_in_a_part_photo(desk) -> None:
    service, key = desk(BUSHING)
    waiting = service.capture(key, PART, encode_png(PHOTO), UPLOAD).inspection.active_capture_id
    with pytest.raises(CorrectionError, match="nothing to correct"):
        service.confirm(key, waiting, Identifiers(None, "00428"))
    assert service.snapshot(key).inspection.stage is Stage.CONFIRMING_PART


def test_a_retake_returns_to_the_review_and_deletes_the_crops(desk, storage, tmp_path) -> None:
    service, key = desk(BUSHING)
    waiting = service.capture(key, PART, encode_png(PHOTO), UPLOAD).inspection.active_capture_id
    snapshot = service.retake(key, waiting)
    assert snapshot.inspection.stage is Stage.REVIEW_READY and snapshot.confirmed(PART) is None
    assert snapshot.events[-1].detail == "Part photo rejected. Retake requested."
    assert [ref for ref in kept_photos(storage, tmp_path) if waiting in ref] == [f"{key}/{waiting}-original.png"]
    with pytest.raises(NotFound):
        service.finding_crop(key, waiting, Subject.PART)


def test_between_the_tag_and_the_certificate_there_is_no_part_photo(desk, fixture_bytes) -> None:
    service, _ = desk(BUSHING)
    key = service.open_inspection("inspector").inspection.id
    service.confirm(key, service.capture(key, TAG, fixture_bytes("tag"), FIX).inspection.active_capture_id)
    with pytest.raises(WorkflowError):
        service.capture(key, PART, encode_png(PHOTO), UPLOAD)


def test_an_unreadable_part_photo_is_noted_and_refused(desk) -> None:
    service, key = desk(BUSHING)
    with pytest.raises(CaptureError):
        service.capture(key, PART, b"GIF89a", UPLOAD)
    assert service.snapshot(key).events[-1].type == "part_unreadable"


def test_photos_that_fail_change_the_plan_only_for_what_they_show(desk, fixture_bytes) -> None:
    service, key = desk(BUSHING)
    for _ in range(2):
        after = service.capture(key, CERT, fixture_bytes("cropped"), FIX)
    assert (after.plan.next.name, after.plan.advice) == ("part", None)
    plans = []
    for _ in range(3):
        waiting = service.capture(key, PART, encode_png(PHOTO), UPLOAD)
        assert waiting.plan.next.title == "Check the part photo"
        plans.append(service.retake(key, waiting.inspection.active_capture_id).plan)
    assert [(plan.next.name, plan.advice is None) for plan in plans] == [
        ("part", True), ("part", False), ("issuer", True)]


def test_a_server_without_the_part_model_says_so_and_records_nothing(service, fixture_bytes) -> None:
    key = service.open_inspection("inspector").inspection.id
    for kind, name in ((TAG, "tag"), (CERT, "missing")):
        service.confirm(key, service.capture(key, kind, fixture_bytes(name), FIX).inspection.active_capture_id)
    before = service.snapshot(key)
    assert service.reads_part_photos is False
    with pytest.raises(PartPhotosUnavailable, match="no part model"):
        service.capture(key, PART, fixture_bytes("tag"), UPLOAD)
    assert service.snapshot(key) == before


def test_the_judge_reports_the_wrong_tag_beside_the_part(desk) -> None:
    service, key = desk(BUSHING)
    assert service.reads_part_photos is True
    waiting = service.capture(key, PART, encode_png(scene("00428").draw()), UPLOAD)
    seen_early = {point.subject for point in waiting.judgement.disagreements}
    assert Subject.SERIAL_NUMBER not in seen_early  # the photo is not confirmed yet
    judgement = service.confirm(key, waiting.inspection.active_capture_id).judgement
    (point,) = [item for item in judgement.disagreements if item.subject is Subject.SERIAL_NUMBER]
    assert [side.value for side in point.sides] == ["00482", "00428"]


def test_a_new_certificate_keeps_the_confirmed_part_photo(desk, fixture_bytes) -> None:
    service, key = desk(BUSHING)
    service.confirm(key, service.capture(key, PART, encode_png(PHOTO), UPLOAD).inspection.active_capture_id)
    replaced = service.capture(key, CERT, fixture_bytes("clean"), FIX)
    after = service.confirm(key, replaced.inspection.active_capture_id)
    assert after.confirmed(PART) is not None and after.inspection.stage is Stage.REVIEW_READY
