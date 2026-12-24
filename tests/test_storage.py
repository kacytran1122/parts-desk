"""Cases and photos are kept the same way in files and in Postgres."""
from __future__ import annotations

import io
import os
import stat
import threading
from dataclasses import replace
from pathlib import Path

import pytest
from storages import kept_photos

from partsdesk.domain import Inspection, Stage
from partsdesk.rules import GE_FOOTER_RULE
from partsdesk.storage import repository as repo
from partsdesk.storage.evidence import EvidenceError, EvidenceFiles, sha256
from partsdesk.storage.factory import Storage

CASE = Inspection("abc123", "judging", Stage.AWAITING_TAG, "operator", 1.5, 1.5, None, 0)


@pytest.fixture
def opened(storage: Storage) -> Storage:
    """A storage with one inspection."""
    with storage.database.transaction() as db:
        repo.add_rule(db, GE_FOOTER_RULE)
        repo.insert_inspection(db, CASE, GE_FOOTER_RULE)
    return storage


# Cases ------------------------------------------------------------------------

def test_a_change_that_fails_leaves_nothing_behind(opened: Storage) -> None:
    with pytest.raises(ZeroDivisionError), opened.database.transaction() as db:
        repo.append_event(db, CASE, "note", "half done", 2.0)
        raise ZeroDivisionError
    with opened.database.transaction() as db:
        assert repo.get_inspection(db, CASE.id) == CASE and repo.list_events(db, CASE.id) == ()


def test_changes_at_the_same_time_wait_for_each_other(opened: Storage) -> None:
    """Each change reads the last number and writes the next one, so two at once would use the same number."""
    problems: list[Exception] = []

    def write() -> None:
        try:
            for _ in range(5):
                with opened.database.transaction() as db:
                    repo.append_event(db, repo.get_inspection(db, CASE.id), "note", "from a thread", 2.0)
        except Exception as error:
            problems.append(error)

    threads = [threading.Thread(target=write) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    with opened.database.transaction() as db:
        assert (problems, [event.seq for event in repo.list_events(db, CASE.id)]) == ([], list(range(1, 41)))


def test_looking_never_waits_for_a_change_and_sees_one_moment(opened: Storage) -> None:
    with opened.database.transaction() as db, opened.database.reading() as looking:
        repo.append_event(db, CASE, "note", "not stored yet", 2.0)
        assert repo.get_inspection(looking, CASE.id) == CASE
    with opened.database.reading() as looking:
        assert repo.get_inspection(looking, CASE.id).last_seq == 1
        with opened.database.transaction() as db:
            repo.append_event(db, repo.get_inspection(db, CASE.id), "note", "stored meanwhile", 3.0)
        assert len(repo.list_events(looking, CASE.id)) == 1
    with opened.database.reading() as looking:
        assert len(repo.list_events(looking, CASE.id)) == 2


def test_the_same_rule_is_stored_once(opened: Storage) -> None:
    changed = replace(GE_FOOTER_RULE, scope="another text")
    with opened.database.transaction() as db:
        repo.add_rule(db, changed)
        assert repo.get_rule(db, CASE.id) == GE_FOOTER_RULE  # a stored version never changes


def test_moments_are_kept_exactly(opened: Storage) -> None:
    moment = 1_766_543_210.123_456
    with opened.database.transaction() as db:
        repo.append_event(db, CASE, "note", "Größe 48 × 36 mm ✓", moment)
    with opened.database.transaction() as db:
        (event,) = repo.list_events(db, CASE.id)
    assert (event.at, event.detail) == (moment, "Größe 48 × 36 mm ✓")


# Photos -----------------------------------------------------------------------

def test_photos_are_kept_with_their_hash(opened: Storage) -> None:
    photo = bytes(range(256)) * 5000
    stored = opened.evidence.save_all(CASE.id, "cap1", {"original.png": photo, "crop.png": b"\x89PNG"})
    assert stored["original.png"].ref == "abc123/cap1-original.png"
    assert stored["original.png"].sha256 == sha256(photo) and len(sha256(photo)) == 64
    assert opened.evidence.read("abc123/cap1-original.png") == photo
    assert opened.evidence.read(stored["crop.png"].ref) == b"\x89PNG"


@pytest.mark.parametrize("ref", ["../escape.png", "/etc/passwd", "a/../../b", "a/b/c.png", "abc123/gone-original.png"])
def test_only_stored_photos_can_be_read(opened: Storage, ref: str) -> None:
    with pytest.raises(EvidenceError):
        opened.evidence.read(ref)


@pytest.mark.parametrize("unsafe", [("../x", "cap", "crop.png"), ("abc123", "../cap", "crop.png"),
                                    ("abc123", "cap", "../escape.png")])
def test_photos_are_saved_together_or_not_at_all(
        opened: Storage, tmp_path: Path, unsafe: tuple[str, str, str]) -> None:
    inspection, capture, name = unsafe
    with pytest.raises(EvidenceError):
        opened.evidence.save_all(inspection, capture, {"original.png": b"photo", name: b"crop"})
    assert kept_photos(opened, tmp_path) == []


def test_photos_can_be_deleted_twice(opened: Storage, tmp_path: Path) -> None:
    stored = opened.evidence.save_all(CASE.id, "cap", dict.fromkeys(("original.png", "crop.png", "part.png"), b"x"))
    crops = [stored["crop.png"].ref, stored["part.png"].ref]
    opened.evidence.delete_all(crops[:1])
    opened.evidence.delete_all(crops)
    assert kept_photos(opened, tmp_path) == [stored["original.png"].ref]


def test_photos_do_not_wait_for_a_change(opened: Storage, tmp_path: Path) -> None:
    """A large one can take a while on its way to the database."""
    with opened.database.transaction():
        ref = opened.evidence.save_all(CASE.id, "cap", {"crop.png": b"x"})["crop.png"].ref
        assert opened.evidence.read(ref) == b"x"
        opened.evidence.delete_all([ref])
    assert kept_photos(opened, tmp_path) == []


# Files ------------------------------------------------------------------------

def test_evidence_files_are_private(tmp_path: Path) -> None:
    ref = EvidenceFiles(tmp_path / "evidence").save_all("abc123", "cap1", {"crop.png": b"photo"})["crop.png"].ref
    assert stat.S_IMODE((tmp_path / "evidence").stat().st_mode) == 0o700
    assert stat.S_IMODE((tmp_path / "evidence" / ref).stat().st_mode) == 0o600


def test_a_full_disk_leaves_no_file_of_the_photo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store, really_open, opened = EvidenceFiles(tmp_path / "evidence"), os.fdopen, []

    class FullDisk(io.BytesIO):
        def write(self, _: bytes) -> int:
            raise OSError("No space left on device")

    def open_file(descriptor: int, mode: str) -> io.BufferedIOBase:
        opened.append(descriptor)
        if len(opened) < 3:
            return really_open(descriptor, mode)
        os.close(descriptor)
        return FullDisk()

    monkeypatch.setattr("partsdesk.storage.evidence.os.fdopen", open_file)
    with pytest.raises(OSError, match="No space left"):
        store.save_all("abc123", "cap1", dict.fromkeys(("original.png", "crop.png", "serial.png", "part.png"), b"x"))
    assert len(opened) == 3 and not list((tmp_path / "evidence").rglob("*.png"))


def test_a_file_that_cannot_be_deleted_is_reported_and_the_others_are_deleted(tmp_path: Path) -> None:
    store = EvidenceFiles(tmp_path / "evidence")
    part = store.save_all("abc123", "cap", {"part.png": b"x"})["part.png"].ref
    (tmp_path / "evidence/abc123/cap-crop.png").mkdir()  # a folder in its place
    with pytest.raises(EvidenceError, match="could not be deleted"):
        store.delete_all(["abc123/cap-crop.png", part])
    assert not (tmp_path / "evidence" / part).exists()
