"""Chooses where cases and photos are kept: in Postgres when its address is set, else in files."""
from __future__ import annotations

from typing import NamedTuple

from partsdesk.config import Settings
from partsdesk.storage.database import Database, SqliteDatabase
from partsdesk.storage.evidence import EvidenceFiles, EvidenceStore


class Storage(NamedTuple):
    database: Database
    evidence: EvidenceStore


def open_storage(settings: Settings) -> Storage:
    if not settings.database_url:
        return Storage(SqliteDatabase(settings.db_path), EvidenceFiles(settings.evidence_dir))
    from partsdesk.storage.postgres import PostgresDatabase, PostgresEvidence  # its driver is not needed for files

    database = PostgresDatabase(settings.database_url)
    return Storage(database, PostgresEvidence(database))
