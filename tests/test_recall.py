"""Earlier inspections of the same part, looked up in the real storage: files and Postgres."""
from __future__ import annotations

from collections.abc import Callable

import pytest

from partsdesk.domain import CaptureKind, CaptureSource, Identifiers, ReviewStatus
from partsdesk.memory.recall import RECALLED, recall
from partsdesk.report import Snapshot
from partsdesk.service import InspectionService
from partsdesk.storage.factory import Storage

TAG, CERTIFICATE, FIX = CaptureKind.TAG, CaptureKind.CERTIFICATE, CaptureSource.FIXTURE


@pytest.fixture
def with_tag(service: InspectionService, clock, fixture_bytes) -> Callable[..., Snapshot]:
    """Opens an inspection a minute after the last one and confirms its tag."""
    def inspect(serial: str | None = None) -> Snapshot:
        clock.advance(60)
        key = service.open_inspection("inspector").inspection.id
        waiting = service.capture(key, TAG, fixture_bytes("tag"), FIX).inspection.active_capture_id
        return service.confirm(key, waiting, Identifiers(None, serial) if serial else None)

    return inspect


@pytest.fixture
def compared(service: InspectionService, with_tag, fixture_bytes) -> Callable[..., Snapshot]:
    """An inspection in which both papers were confirmed, with another serial number if one is given."""
    def inspect(serial: str | None = None, paper: str = "clean") -> Snapshot:
        key = with_tag(serial).inspection.id
        waiting = service.capture(key, CERTIFICATE, fixture_bytes(paper), FIX).inspection.active_capture_id
        return service.confirm(key, waiting, Identifiers(None, serial) if serial else None)

    return inspect


def recalled(storage: Storage, now: Snapshot) -> list[str]:
    with storage.database.reading() as db:
        return [item.inspection_id for item in recall(db, now.inspection, now.confirmed(TAG))]


def test_the_same_part_is_recognised_in_a_later_inspection(storage, compared, with_tag) -> None:
    first, second = compared(), with_tag()
    assert recalled(storage, second) == [first.inspection.id]
    assert recalled(storage, first) == []  # what came later is not "earlier"


def test_the_certificate_alone_is_enough_to_recognise_it(storage, compared, with_tag) -> None:
    other = compared(paper="mismatch")  # the tag says 00482 and the certificate 00428
    assert recalled(storage, with_tag("00428")) == [other.inspection.id]


def test_another_serial_number_is_another_part(storage, compared, with_tag) -> None:
    compared("00483")  # both papers read 00482, but only what the inspector confirmed counts
    assert recalled(storage, with_tag()) == []


def test_only_the_newest_ones_are_recalled(storage, compared, with_tag) -> None:
    keys = [compared().inspection.id for _ in range(RECALLED + 2)]
    assert recalled(storage, with_tag()) == keys[::-1][:RECALLED]


def test_an_inspection_that_never_compared_papers_is_not_recalled(storage, with_tag, service, fixture_bytes) -> None:
    """There is nothing to look at in it, and it would take the place of one that tells something."""
    key = with_tag().inspection.id
    assert recalled(storage, with_tag()) == []
    service.capture(key, CERTIFICATE, fixture_bytes("clean"), FIX)  # nobody has confirmed it
    assert recalled(storage, with_tag()) == []


def test_nothing_is_recalled_before_the_tag_is_confirmed(storage, compared, service, clock) -> None:
    compared()
    clock.advance(60)
    assert recalled(storage, service.open_inspection("inspector")) == []


def test_it_remembers_when_that_was_and_how_the_papers_looked(storage, compared, with_tag) -> None:
    first, now = compared(paper="missing"), with_tag()
    with storage.database.reading() as db:
        (item,) = recall(db, now.inspection, now.confirmed(TAG))
    assert (item.opened_at, item.review) == (first.inspection.created_at, ReviewStatus.INSPECTOR_REVIEW)
