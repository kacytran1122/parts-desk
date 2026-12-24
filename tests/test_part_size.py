"""The rough size of the part: from the photo and what is known about it to the finding and its picture."""
from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
import pytest
from bench_scene import QR_WIDTH
from part_model import FakeSession, seen
from size_views import SCENE

from partsdesk.agents import part_agent
from partsdesk.agents.finding import AgentFinding, Subject
from partsdesk.domain import CaptureKind, CaptureSource
from partsdesk.geometry.base import PartView, PhotoFacts, Shape, SizeEstimate, SizeUnavailable
from partsdesk.geometry.qr_scale_estimator import QrScaleEstimator
from partsdesk.inputs.training import read_training_photo
from partsdesk.rules import GE_FOOTER_RULE
from partsdesk.service import InspectionService
from partsdesk.storage.evidence import EvidenceStore
from partsdesk.vision.detector import PartDetector
from partsdesk.vision.images import encode_png
from partsdesk.vision.part_photo import MAX_CROP_EDGE, PartPhotoReader

PHOTO = SCENE.draw()
BUSHING = SCENE.camera.project(SCENE.bushing.rims())
LINE = ((100.0, 100.0), (400.0, 100.0), (400.0, 300.0))
KNOWN_WIDTH = PhotoFacts(qr_width_mm=QR_WIDTH)


class Prepared:
    """An estimator with a prepared answer, or a prepared reason for having none."""

    def __init__(self, answer: SizeEstimate | SizeUnavailable) -> None:
        self._answer = answer
        self.views: list[PartView] = []

    def estimate(self, view: PartView) -> SizeEstimate:
        self.views.append(view)
        if isinstance(self._answer, SizeUnavailable):
            raise self._answer
        return self._answer


def size_finding(estimator: object, *outlines: np.ndarray, photo: np.ndarray = PHOTO,
                 facts: PhotoFacts = KNOWN_WIDTH) -> AgentFinding | None:
    session = FakeSession(*(seen("metal cylinder", outline, photo) for outline in outlines))
    reading = PartPhotoReader(PartDetector(session), estimator)(encode_png(photo), facts)
    return {finding.subject: finding for finding in part_agent.report(reading)}.get(Subject.SIZE)


def estimate(shape: Shape, height: float | None) -> SizeEstimate:
    return SizeEstimate(shape, 61.6, 38.2, height, "Test ruler", (LINE,))


def test_an_upright_round_part_gets_a_rough_size_and_a_picture_of_the_fit() -> None:
    finding = size_finding(QrScaleEstimator(), BUSHING)
    assert finding.value in {f"{wide} × {wide} × {high} mm" for wide in (47, 48, 49) for high in (35, 36, 37)}
    wide, _, high = finding.value.removesuffix(" mm").split(" × ")
    assert finding.claim == (f"About {wide} mm wide and {high} mm high, if the part is round, stands upright and the "
                             "tag lies flat beside it. This is a rough estimate, not a measurement.")
    assert finding.source == "QR code as a ruler" and finding.confidence is None
    picture = cv2.imdecode(np.frombuffer(finding.crop.png, np.uint8), cv2.IMREAD_COLOR)
    drawn = (np.abs(picture.astype(int) - (0, 215, 255)).sum(axis=2) < 30).sum()
    assert 400 < max(picture.shape) <= MAX_CROP_EDGE and drawn > 500


def test_the_area_that_a_part_covers_is_not_called_its_size() -> None:
    finding = size_finding(Prepared(estimate(Shape.COVERED, None)), BUSHING)
    assert finding.value == "covers 62 × 38 mm"
    assert finding.claim == ("From this angle the part covers about 62 × 38 mm of the surface, if the tag lies flat "
                             "beside it. The part itself can be smaller. This is a rough estimate, not a measurement.")


def test_a_box_around_the_part_is_reported_as_such() -> None:
    finding = size_finding(Prepared(estimate(Shape.BOX, 20.4)), BUSHING)
    assert (finding.value, finding.source) == ("62 × 38 × 20 mm", "Test ruler")
    assert finding.claim == ("A box around the part is about 62 × 38 × 20 mm, if the tag lies flat beside it. Such a "
                             "box often comes out too large, most of all for flat parts. This is a rough estimate, "
                             "not a measurement.")


def test_a_very_flat_part_is_not_zero_millimetres_high() -> None:
    assert size_finding(Prepared(estimate(Shape.ROUND, 0.2)), BUSHING).value == "62 × 38 × 1 mm"


@pytest.mark.parametrize("wrong", [float("nan"), float("inf"), -1.0])
def test_a_size_that_is_no_length_cannot_be_reported(wrong: float) -> None:
    with pytest.raises(ValueError, match="finite"):
        SizeEstimate(Shape.BOX, 40, wrong, 20, "Test ruler", (LINE,))
    with pytest.raises(ValueError, match="finite"):
        estimate(Shape.BOX, wrong)


def test_the_reason_for_a_missing_size_is_given() -> None:
    finding = size_finding(Prepared(SizeUnavailable("The photo was taken from too low.")), BUSHING)
    assert (finding.claim, finding.value) == ("No size was estimated. The photo was taken from too low.", None)
    assert finding.crop is None
    without_width = size_finding(QrScaleEstimator(), BUSHING, facts=PhotoFacts())
    assert "printed width of the QR codes is not set" in without_width.claim


def test_nothing_is_measured_without_a_part() -> None:
    estimator = Prepared(estimate(Shape.BOX, 20))
    assert size_finding(estimator) is None and estimator.views == []


def test_the_estimator_gets_the_clearest_part_the_tag_and_the_facts() -> None:
    estimator = Prepared(estimate(Shape.BOX, 20))
    size_finding(estimator, BUSHING)
    (view,) = estimator.views
    assert view.tag.tag.serial == "00482" and view.facts is KNOWN_WIDTH and view.photo.shape == PHOTO.shape
    assert np.allclose(np.ptp(np.array(view.outline), axis=0), np.ptp(BUSHING, axis=0), atol=6)


def test_a_tag_that_lies_on_the_part_is_no_ruler() -> None:
    """It is higher than the surface that the part stands on, which would make the part look smaller."""
    x, y = SCENE.sheets[0].corners().mean(axis=0)
    under_the_tag = SCENE.camera.project(np.array([(x + sx * 60, y + sy * 60, 0) for sx, sy in
                                                   ((-1, -1), (1, -1), (1, 1), (-1, 1))]))
    finding = size_finding(QrScaleEstimator(), np.clip(under_the_tag, 20, (1580, 1180)))
    assert finding.claim == "No size was estimated. There is no readable tag beside the part to compare it with."


def test_lines_outside_the_photo_do_not_break_the_picture() -> None:
    far = SizeEstimate(Shape.COVERED, 900, 400, None, "Test ruler", (((-5000.0, -90.0), (9e6, 40.0), (700.0, 9000.0)),))
    picture = cv2.imdecode(np.frombuffer(size_finding(Prepared(far), BUSHING).crop.png, np.uint8), cv2.IMREAD_COLOR)
    assert max(picture.shape) == MAX_CROP_EDGE


def test_the_size_is_stored_with_its_picture_and_is_not_judged(tmp_path: Path, clock, fixture_bytes) -> None:
    reader = PartPhotoReader(PartDetector(FakeSession(seen("metal cylinder", BUSHING, PHOTO))), QrScaleEstimator())
    service = InspectionService(tmp_path / "desk.sqlite3", EvidenceStore(tmp_path / "evidence"), GE_FOOTER_RULE, clock,
                                part_reader=reader)
    key = service.open_inspection("inspector").inspection.id
    for kind, name in ((CaptureKind.TAG, "tag"), (CaptureKind.CERTIFICATE, "missing")):
        photo = service.capture(key, kind, fixture_bytes(name), CaptureSource.FIXTURE)
        service.confirm(key, photo.inspection.active_capture_id)
    waiting = service.capture(key, CaptureKind.PART, encode_png(PHOTO), CaptureSource.UPLOAD, KNOWN_WIDTH).inspection
    confirmed = service.confirm(key, waiting.active_capture_id)
    size = next(finding for finding in confirmed.confirmed(CaptureKind.PART).agent_findings
                if finding.subject is Subject.SIZE)
    assert size.value.endswith(" mm") and service.finding_crop(key, waiting.active_capture_id, Subject.SIZE)
    judged = confirmed.judgement
    assert Subject.SIZE not in {point.subject for point in (*judged.disagreements, *judged.open_questions)}


def test_the_training_photo_comes_with_its_camera_and_the_width_of_its_code() -> None:
    photo = read_training_photo("part.jpg")
    assert photo.facts.qr_width_mm == QR_WIDTH and photo.data.startswith(b"\xff\xd8")
    camera = json.loads(photo.facts.camera.model_dump_json())
    assert {name: camera[name] for name in ("fx", "width")} == {"fx": SCENE.camera.focal, "width": SCENE.camera.width}
    assert np.allclose(camera["camera_to_world"], SCENE.camera.pose()["camera_to_world"])
    assert read_training_photo("tag.png").facts == PhotoFacts()
