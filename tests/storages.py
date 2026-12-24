"""The two places where cases can be kept, for tests that must pass with both.

The Postgres half needs a database that may be written to:
    PARTS_DESK_TEST_DATABASE_URL=postgresql://user:password@127.0.0.1/postgres uv run pytest
"""
from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import psycopg
import pytest
from psycopg import sql

from partsdesk.config import Settings
from partsdesk.storage.factory import Storage, open_storage
from partsdesk.storage.postgres import PostgresDatabase, PostgresEvidence

URL = os.environ.get("PARTS_DESK_TEST_DATABASE_URL", "")
if os.environ.get("CI") and not URL:
    raise RuntimeError("The checks on GitHub have to test with Postgres too.")


@contextmanager
def own_schema() -> Iterator[str]:
    """A name for tables that no other test uses. They are removed at the end."""
    if not URL:
        pytest.skip("Set PARTS_DESK_TEST_DATABASE_URL to test with Postgres.")
    name = f"test_{uuid.uuid4().hex}"
    yield name
    with psycopg.connect(URL, autocommit=True) as connection:
        connection.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(name)))


@contextmanager
def storage_in(place: str, folder: Path) -> Iterator[Storage]:
    if place == "files":
        yield open_storage(Settings(folder))
        return
    with own_schema() as schema:
        database = PostgresDatabase(URL, schema)
        yield Storage(database, PostgresEvidence(database))
        database.close()


def kept_photos(storage: Storage, folder: Path) -> list[str]:
    """The names of all photos and crops that are stored now."""
    if isinstance(storage.evidence, PostgresEvidence):
        with storage.database.transaction() as db:
            return sorted(row["ref"] for row in db.execute("SELECT ref FROM evidence"))
    root = Settings(folder).evidence_dir
    return sorted(str(path.relative_to(root)) for path in root.rglob("*.*"))
