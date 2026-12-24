"""The places where cases can be kept, for tests that must pass with each of them."""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from partsdesk.config import Settings
from partsdesk.storage.factory import Storage, open_storage


@contextmanager
def storage_in(_: str, folder: Path) -> Iterator[Storage]:
    yield open_storage(Settings(folder))


def kept_photos(_: Storage, folder: Path) -> list[str]:
    """The names of all photos and crops that are stored now."""
    root = Settings(folder).evidence_dir
    return sorted(str(path.relative_to(root)) for path in root.rglob("*.*"))
