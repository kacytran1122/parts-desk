"""Opens the place where cases and photos are kept."""
from __future__ import annotations

from typing import NamedTuple

from partsdesk.config import Settings
from partsdesk.storage.database import Database, SqliteDatabase
from partsdesk.storage.evidence import EvidenceFiles, EvidenceStore


class Storage(NamedTuple):
    database: Database
    evidence: EvidenceStore


def open_storage(settings: Settings) -> Storage:
    return Storage(SqliteDatabase(settings.db_path), EvidenceFiles(settings.evidence_dir))
