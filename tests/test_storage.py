import io
import os
import stat
from pathlib import Path

import pytest

from partsdesk.storage.evidence import EvidenceError, EvidenceStore


def test_evidence_files_are_private_and_hashed(tmp_path: Path) -> None:
    store = EvidenceStore(tmp_path / "evidence")
    stored = store.save("abc123", "cap1", "original.png", b"\x89PNGdata")
    assert stored.ref == "abc123/cap1-original.png"
    assert len(stored.sha256) == 64
    assert store.read(stored.ref) == b"\x89PNGdata"
    assert stat.S_IMODE((tmp_path / "evidence").stat().st_mode) == 0o700
    assert stat.S_IMODE((tmp_path / "evidence" / stored.ref).stat().st_mode) == 0o600


@pytest.mark.parametrize("ref", ["../escape.png", "/etc/passwd", "a/../../b", "a/b/c.png"])
def test_evidence_refs_cannot_escape_the_store(tmp_path: Path, ref: str) -> None:
    store = EvidenceStore(tmp_path / "evidence")
    with pytest.raises(EvidenceError):
        store.read(ref)


def test_several_files_are_saved_together_or_not_at_all(tmp_path: Path) -> None:
    store = EvidenceStore(tmp_path / "evidence")
    stored = store.save_all("abc123", "cap1", {"original.png": b"photo", "serial_number.png": b"crop"})
    assert store.read(stored["serial_number.png"].ref) == b"crop"
    with pytest.raises(EvidenceError):
        store.save_all("abc123", "cap2", {"original.png": b"photo", "../escape.png": b"crop"})
    assert not list((tmp_path / "evidence").rglob("cap2*"))


def test_unsafe_names_are_refused(tmp_path: Path) -> None:
    store = EvidenceStore(tmp_path / "evidence")
    with pytest.raises(EvidenceError):
        store.save("../x", "cap", "original.png", b"x")


def test_delete_is_idempotent(tmp_path: Path) -> None:
    store = EvidenceStore(tmp_path / "evidence")
    stored = store.save("abc", "cap", "crop.png", b"x")
    store.delete(stored.ref)
    store.delete(stored.ref)
    with pytest.raises(EvidenceError):
        store.read(stored.ref)


def test_an_interrupted_write_leaves_no_partial_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = EvidenceStore(tmp_path / "evidence")

    class FullDisk(io.BytesIO):
        def write(self, _: bytes) -> int:
            raise OSError("No space left on device")

    def open_full_disk(descriptor: int, _: str) -> FullDisk:
        os.close(descriptor)
        return FullDisk()

    monkeypatch.setattr("partsdesk.storage.evidence.os.fdopen", open_full_disk)
    with pytest.raises(OSError, match="No space left"):
        store.save("abc123", "cap1", "original.png", b"photo")
    assert not list((tmp_path / "evidence").rglob("*.png"))
