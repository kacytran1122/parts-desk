"""Photos and crops, and files for a server that keeps its own. Directories are 0700, files 0600."""
from __future__ import annotations

import hashlib
import os
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

_SAFE_PART = re.compile(r"[A-Za-z0-9_-]{1,64}")
_SAFE_NAME = re.compile(r"[a-z_]{1,24}\.(png|jpeg)")
_REF = re.compile(r"([A-Za-z0-9_-]{1,64})/([A-Za-z0-9_-]{1,64}-[a-z_]{1,24}\.(?:png|jpeg))")


class EvidenceError(Exception):
    """This photo or crop cannot be saved, read or deleted."""


@dataclass(frozen=True)
class StoredFile:
    ref: str
    sha256: str


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def evidence_ref(inspection_id: str, capture_id: str, name: str) -> str:
    if not (_SAFE_PART.fullmatch(inspection_id) and _SAFE_PART.fullmatch(capture_id) and _SAFE_NAME.fullmatch(name)):
        raise EvidenceError("Unsafe evidence name.")
    return f"{inspection_id}/{capture_id}-{name}"


class EvidenceStore(Protocol):
    def save_all(self, inspection_id: str, capture_id: str, files: Mapping[str, bytes]) -> dict[str, StoredFile]:
        """Save every file of one photo, or none of them."""

    def read(self, ref: str) -> bytes: ...

    def delete_all(self, refs: Iterable[str]) -> None:
        """Also fine for photos that are gone already."""


class EvidenceFiles:
    def __init__(self, root: Path) -> None:
        self._root = root
        root.mkdir(parents=True, exist_ok=True)
        os.chmod(root, 0o700)

    def _path(self, ref: str) -> Path:
        """Never outside the root."""
        if not _REF.fullmatch(ref):
            raise EvidenceError("Invalid evidence reference.")
        return self._root / ref

    def _save(self, ref: str, data: bytes) -> StoredFile:
        self._path(ref).parent.mkdir(mode=0o700, exist_ok=True)
        descriptor = os.open(self._path(ref), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
        return StoredFile(ref, sha256(data))

    def save_all(self, inspection_id: str, capture_id: str, files: Mapping[str, bytes]) -> dict[str, StoredFile]:
        refs = {name: evidence_ref(inspection_id, capture_id, name) for name in files}
        try:
            return {name: self._save(refs[name], data) for name, data in files.items()}
        except BaseException:
            self.delete_all(refs.values())
            raise

    def read(self, ref: str) -> bytes:
        try:
            return self._path(ref).read_bytes()
        except OSError as error:
            raise EvidenceError("Evidence file is not available.") from error

    def delete_all(self, refs: Iterable[str]) -> None:
        problems: list[OSError] = []
        for ref in refs:
            try:
                self._path(ref).unlink(missing_ok=True)
            except OSError as error:
                problems.append(error)
        if problems:
            raise EvidenceError("Evidence file could not be deleted.") from problems[0]
