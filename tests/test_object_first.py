"""An inspection starts with the object itself: one photo shows the part and the tag beside it."""
from __future__ import annotations

from dataclasses import replace

import cv2
import numpy as np
import pytest
from bench_scene import paper_tag
from make_fixtures import tag as printed_tag
from part_model import FakeSession
from test_part_inspection import BUSHING, PHOTO, results, scene

from partsdesk.agents.finding import Subject
from partsdesk.agents.planner import MAX_PHOTOS
from partsdesk.domain import CaptureKind, CaptureSource, CaptureStatus, Identifiers, Stage
from partsdesk.report import Snapshot
from partsdesk.rules import GE_FOOTER_RULE
from partsdesk.service import CaptureError, CorrectionError, InspectionService
from partsdesk.storage.factory import Storage
from partsdesk.vision.detector import PartDetector
from partsdesk.vision.images import encode_png
from partsdesk.vision.part_photo import PartPhotoReader

TAG, CERT, PART = CaptureKind.TAG, CaptureKind.CERTIFICATE, CaptureKind.PART
FIX, UPLOAD = CaptureSource.FIXTURE, CaptureSource.UPLOAD


@pytest.fixture
def service(storage: Storage, clock) -> InspectionService:
    """Its part model sees the bushing of the training photo."""
    return InspectionService(*storage, GE_FOOTER_RULE, clock,
                             part_reader=PartPhotoReader(PartDetector(FakeSession(BUSHING))))


def with_tags(*serials: str) -> bytes:
    """A photo of the bushing with these tags beside it."""
    sheets = [paper_tag(cv2.cvtColor(np.asarray(printed_tag(serial)), cv2.COLOR_RGB2BGR), 42, y, -5)
              for serial, y in zip(serials, (24, -40), strict=False)]
    return encode_png(replace(scene(), sheets=tuple(sheets)).draw())


def scanned(service: InspectionService, photo: bytes, corrections: Identifiers | None = None) -> Snapshot:
    """A new inspection whose first photo is confirmed."""
    key = service.open_inspection("inspector").inspection.id
    waiting = service.capture(key, PART, photo, UPLOAD)
    assert waiting.inspection.stage is Stage.CONFIRMING_PART
    return service.confirm(key, waiting.inspection.active_capture_id, corrections)


def test_one_photo_of_the_part_also_gives_the_numbers_of_its_tag(service) -> None:
    after = scanned(service, encode_png(PHOTO))
    assert after.inspection.stage is Stage.AWAITING_CERTIFICATE
    part, tag = after.confirmed(PART), after.confirmed(TAG)
    assert part.agent_findings[0].value == "cylinder"
    assert (tag.confirmed.part, tag.confirmed.serial) == ("1856M94P01", "00482")
    assert (tag.original_sha256, tag.source) == (part.original_sha256, UPLOAD)
    assert service.evidence(after.inspection.id, tag.id, "original") == encode_png(PHOTO)


def test_the_history_says_that_one_confirmation_counted_for_both(service) -> None:
    *_, last = scanned(service, encode_png(PHOTO)).events
    assert (last.type, last.to_stage) == ("capture_confirmed", Stage.AWAITING_CERTIFICATE)
    assert last.detail == "Part photo confirmed by the inspector, with the tag beside the part."


def test_nothing_counts_before_the_inspector_confirms_the_photo(service) -> None:
    key = service.open_inspection("inspector").inspection.id
    waiting = service.capture(key, PART, encode_png(PHOTO), UPLOAD)
    assert [waiting.confirmed(kind) for kind in CaptureKind] == [None] * 3
    after = service.retake(key, waiting.inspection.active_capture_id)
    assert after.inspection.stage is Stage.AWAITING_TAG and [photo.kind for photo in after.captures] == [PART]


def test_the_checks_do_not_depend_on_where_the_tag_was_read(service, fixture_bytes) -> None:
    key = service.open_inspection("inspector").inspection.id
    alone = service.confirm(key, service.capture(key, TAG, fixture_bytes("tag"), FIX).inspection.active_capture_id)
    found = []
    for start in (scanned(service, encode_png(PHOTO)), alone):
        paper = service.capture(start.inspection.id, CERT, fixture_bytes("mismatch"), FIX)
        after = service.confirm(start.inspection.id, paper.inspection.active_capture_id)
        assert after.inspection.stage is Stage.REVIEW_READY
        found.append((results(after), after.review_status, [point.subject for point in after.judgement.disagreements]))
    assert found[0] == found[1] and found[0][2] == [Subject.SERIAL_NUMBER]


def test_the_inspector_can_correct_the_numbers_of_the_tag_beside_the_part(service, fixture_bytes) -> None:
    after = scanned(service, encode_png(PHOTO), Identifiers(None, " 00428 "))
    part, tag = after.confirmed(PART), after.confirmed(TAG)
    assert (tag.raw.serial, tag.confirmed.serial, part.confirmed.serial) == ("00482", "00428", "00482")
    assert after.events[-1].detail.endswith("with the tag beside the part. Corrected: serial.")
    paper = service.capture(after.inspection.id, CERT, fixture_bytes("mismatch"), FIX)
    judged = service.confirm(after.inspection.id, paper.inspection.active_capture_id).judgement
    assert [point.statement for point in judged.disagreements] == [
        "The inspector corrected the serial number that was read from the part tag."]


@pytest.mark.parametrize("serials", [(), ("00482", "00428")], ids=["no tag", "two different tags"])
def test_when_the_photo_does_not_show_which_tag_it_is_the_tag_is_photographed_next(
        service, fixture_bytes, serials: tuple[str, ...]) -> None:
    after = scanned(service, with_tags(*serials))
    key = after.inspection.id
    assert after.inspection.stage is Stage.AWAITING_TAG
    assert after.confirmed(PART) and after.confirmed(TAG) is None
    assert after.events[-1].detail == "Part photo confirmed by the inspector."
    assert after.plan.next.photo is TAG
    tag = service.capture(key, TAG, fixture_bytes("tag"), FIX)
    assert service.confirm(key, tag.inspection.active_capture_id).inspection.stage is Stage.AWAITING_CERTIFICATE


def test_photos_of_the_part_that_cannot_be_read_count_for_the_part_and_not_for_the_tag(service) -> None:
    key, plans = service.open_inspection("inspector").inspection.id, []
    for _ in range(MAX_PHOTOS):
        with pytest.raises(CaptureError):
            service.capture(key, PART, b"not a picture", UPLOAD)
        plans.append(service.snapshot(key).plan)
    assert [plan.next.photo for plan in plans] == [PART, PART, TAG]
    assert [plan.advice and plan.advice.split()[-1] for plan in plans] == [None, "both.", None]


def test_numbers_that_no_tag_showed_cannot_be_corrected(service) -> None:
    with pytest.raises(CorrectionError, match="nothing to correct"):
        scanned(service, with_tags(), Identifiers(None, "00428"))


def test_a_later_photo_of_the_part_never_replaces_the_tag(service, fixture_bytes) -> None:
    key = scanned(service, encode_png(PHOTO)).inspection.id
    for kind, photo in ((CERT, fixture_bytes("clean")), (PART, with_tags("00428"))):
        after = service.confirm(key, service.capture(key, kind, photo, UPLOAD).inspection.active_capture_id)
    assert after.inspection.stage is Stage.REVIEW_READY
    assert after.confirmed(TAG).confirmed.serial == "00482" and after.confirmed(PART).confirmed.serial == "00428"
    (point,) = after.judgement.disagreements
    assert [side.value for side in point.sides] == ["00482", "00428"]


def test_a_part_that_was_scanned_before_is_recognized(service, fixture_bytes, clock) -> None:
    first = scanned(service, encode_png(PHOTO)).inspection.id
    service.confirm(first, service.capture(first, CERT, fixture_bytes("clean"), FIX).inspection.active_capture_id)
    clock.advance(60)
    assert [before.inspection_id for before in scanned(service, encode_png(PHOTO)).seen_before] == [first]


def test_a_newer_photo_replaces_the_one_that_waits(service) -> None:
    key = service.open_inspection("inspector").inspection.id
    first = service.capture(key, PART, with_tags(), UPLOAD).inspection.active_capture_id
    second = service.capture(key, PART, encode_png(PHOTO), UPLOAD)
    assert next(photo for photo in second.captures if photo.id == first).status is CaptureStatus.REJECTED
    assert service.confirm(key, second.inspection.active_capture_id).inspection.stage is Stage.AWAITING_CERTIFICATE
