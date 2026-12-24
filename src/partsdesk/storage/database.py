"""The tables, and SQLite for a server that keeps its own files."""
from __future__ import annotations

import os
import sqlite3
from collections.abc import Iterator, Mapping, Sequence
from contextlib import AbstractContextManager, closing, contextmanager
from pathlib import Path
from typing import Any, Protocol

BUSY_TIMEOUT_SECONDS = 8

Row = Mapping[str, Any]


class Rows(Protocol):
    def fetchone(self) -> Row | None: ...

    def __iter__(self) -> Iterator[Row]: ...


class Connection(Protocol):
    """What the queries need. They are written once, with ? for each value, and run on SQLite and on Postgres."""

    def execute(self, query: str, values: Sequence[Any] = ()) -> Rows: ...

    def executemany(self, query: str, rows: Sequence[Sequence[Any]]) -> object: ...


class Database(Protocol):
    def transaction(self) -> AbstractContextManager[Connection]:
        """Commit everything in the block together, or nothing. Transactions run one after another."""

    def reading(self) -> AbstractContextManager[Connection]:
        """For looking only. It shows a single moment and never waits for a transaction."""

    def close(self) -> None: ...


class StorageUnavailable(Exception):
    """Cases and photos cannot be stored or read now. The message is safe to show."""


class NoAnswer(StorageUnavailable):
    """The database did not answer. What was sent may be stored all the same."""


SCHEMA = """
CREATE TABLE IF NOT EXISTS rule_revisions(
  id TEXT NOT NULL, version INTEGER NOT NULL, notice_id TEXT NOT NULL, source_url TEXT NOT NULL,
  scope TEXT NOT NULL, predicates TEXT NOT NULL, PRIMARY KEY(id, version));
CREATE TABLE IF NOT EXISTS inspections(
  id TEXT PRIMARY KEY, training_case TEXT NOT NULL, stage TEXT NOT NULL, operator TEXT NOT NULL,
  created_at DOUBLE PRECISION NOT NULL, updated_at DOUBLE PRECISION NOT NULL, active_capture_id TEXT,
  last_seq INTEGER NOT NULL DEFAULT 0,
  rule_id TEXT NOT NULL, rule_version INTEGER NOT NULL,
  FOREIGN KEY(rule_id, rule_version) REFERENCES rule_revisions(id, version));
CREATE TABLE IF NOT EXISTS captures(
  id TEXT PRIMARY KEY, inspection_id TEXT NOT NULL REFERENCES inspections(id) ON DELETE CASCADE, kind TEXT NOT NULL,
  source TEXT NOT NULL, status TEXT NOT NULL, captured_at DOUBLE PRECISION NOT NULL, raw TEXT NOT NULL,
  confirmed TEXT, confirmed_at DOUBLE PRECISION, visibility TEXT, reason TEXT NOT NULL, observations TEXT NOT NULL,
  original_sha256 TEXT NOT NULL, crop_sha256 TEXT, original_ref TEXT, crop_ref TEXT);
CREATE INDEX IF NOT EXISTS captures_by_inspection ON captures(inspection_id, kind);
CREATE TABLE IF NOT EXISTS agent_findings(
  capture_id TEXT NOT NULL REFERENCES captures(id) ON DELETE CASCADE, position INTEGER NOT NULL, agent TEXT NOT NULL,
  subject TEXT NOT NULL, claim TEXT NOT NULL, source TEXT NOT NULL, value TEXT, confidence DOUBLE PRECISION,
  lines TEXT NOT NULL, crop_sha256 TEXT, crop_ref TEXT, PRIMARY KEY(capture_id, subject));
CREATE TABLE IF NOT EXISTS findings(
  inspection_id TEXT NOT NULL REFERENCES inspections(id) ON DELETE CASCADE, check_name TEXT NOT NULL,
  result TEXT NOT NULL, capture_ids TEXT NOT NULL, evaluated TEXT NOT NULL, rule TEXT,
  evaluated_at DOUBLE PRECISION NOT NULL,
  PRIMARY KEY(inspection_id, check_name));
CREATE TABLE IF NOT EXISTS events(
  inspection_id TEXT NOT NULL REFERENCES inspections(id) ON DELETE CASCADE, seq INTEGER NOT NULL,
  at DOUBLE PRECISION NOT NULL, type TEXT NOT NULL, from_stage TEXT, to_stage TEXT, detail TEXT NOT NULL,
  PRIMARY KEY(inspection_id, seq));
"""


class SqliteDatabase:
    """One connection per unit of work."""

    def __init__(self, path: Path) -> None:
        self._path = path
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(path.parent, 0o700)  # the database and WAL hold inspection identifiers
        with closing(self._connect()) as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self._path, timeout=BUSY_TIMEOUT_SECONDS, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        return connection

    def transaction(self) -> AbstractContextManager[Connection]:
        return self._work("BEGIN IMMEDIATE")

    def reading(self) -> AbstractContextManager[Connection]:
        return self._work("BEGIN")

    @contextmanager
    def _work(self, begin: str) -> Iterator[Connection]:
        with closing(self._connect()) as connection:
            connection.execute(begin)
            try:
                yield connection
            except BaseException:
                connection.execute("ROLLBACK")
                raise
            connection.execute("COMMIT")

    def close(self) -> None:
        """Nothing stays open between transactions."""
