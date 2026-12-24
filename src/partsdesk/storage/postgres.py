"""Postgres for cases and photos, for a server whose own files do not last, such as a container on Azure.

It is made for a small hosted database: few connections, open only while they are used, and nothing that
outlives a transaction, so an address that shares connections ("transaction pooling") is fine too.
"""
from __future__ import annotations

import logging
import os
import re
import socket
from collections.abc import Iterable, Iterator, Mapping, Sequence
from contextlib import AbstractContextManager, contextmanager
from threading import BoundedSemaphore, Timer
from typing import Any

import psycopg
from psycopg import errors, sql
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import DictRow, dict_row

from partsdesk.storage.database import SCHEMA, Connection, NoAnswer, Rows, StorageUnavailable
from partsdesk.storage.evidence import EvidenceError, StoredFile, evidence_ref, sha256

SCHEMA_NAME = "parts_desk"  # not "public", which some hosts publish through a web API of their own
QUEUE = 1856_94_01  # any fixed number; every transaction that may change a case waits in this queue
MAX_CONNECTIONS = 4  # at once
CONNECT_SECONDS = 15  # a hosted database may have to wake up first
# A network may drop a connection without a word. Without these, a request would then wait for many minutes.
KEEPALIVE = {"keepalives_idle": 10, "keepalives_interval": 5, "keepalives_count": 3, "tcp_user_timeout": 20_000}
LOCAL = {"", "localhost", "127.0.0.1", "::1"}
LIMITS = {"statement_timeout": "20s", "lock_timeout": "15s",
          "idle_in_transaction_session_timeout": "30s"}  # so a server that vanished does not block the queue
DEADLINE = 60  # seconds; the database keeps to the limits above, but whatever is between us may just fall silent
LOST = (psycopg.OperationalError, errors.IdleInTransactionSessionTimeout)
# SQLite counts its rows by itself. The photos are files there.
ONLY_HERE = """
ALTER TABLE captures ADD COLUMN IF NOT EXISTS rowid BIGINT GENERATED ALWAYS AS IDENTITY;
CREATE TABLE IF NOT EXISTS evidence(
  ref TEXT PRIMARY KEY, inspection_id TEXT NOT NULL REFERENCES inspections(id) ON DELETE CASCADE, data BYTEA NOT NULL);
CREATE INDEX IF NOT EXISTS evidence_by_inspection ON evidence(inspection_id);
"""
TABLES = SCHEMA + ONLY_HERE
NO_ANSWER = "The database did not answer. Reload the page and look at the inspection before you try again."
FULL = "The database is full. Whoever runs this server has to make room before anything new can be stored."
ONLY_READING = ("The database takes no changes now. Inspections can still be read. "
                "Tell whoever runs this server, because it may be full.")
log = logging.getLogger("partsdesk")


class DatabaseSetupError(RuntimeError):
    """The database cannot be used. The message is for whoever runs the server, without the password."""


def _read_address(url: str) -> dict[str, Any]:
    """Refuses what cannot be right here. Postgres would name it in its error message, with parts of the password."""
    try:
        given = {name: value for name, value in conninfo_to_dict(url).items() if value}
    except psycopg.Error:
        given = {"host": "@"}
    # An @ or / in the password that is not encoded moves the rest of it into the host, the port or the name.
    if "@" in f"{given.get('host')}{given.get('dbname')}" or re.search(r"[^\d,]", str(given.get("port", ""))):
        raise DatabaseSetupError("PARTS_DESK_DATABASE_URL cannot be read. Special characters in the password must be "
                                 "percent-encoded, such as %40 for @ and %2F for /.")
    if "service" in given or not (given.get("host") or given.get("hostaddr")):
        raise DatabaseSetupError("PARTS_DESK_DATABASE_URL has to name the host: postgresql://user:password@host/name.")
    return given


def _encryption(given: Mapping[str, Any]) -> str:
    """At least encrypted. "verify-..." also checks who is at the other end."""
    if (given.get("sslrootcert") or os.environ.get("PGSSLROOTCERT")) == "system":
        return "verify-full"  # it accepts nothing less
    asked = os.environ.get("PGSSLMODE", "")
    return asked if asked.startswith("verify-") else "require"


def connection_options(url: str) -> dict[str, Any]:
    """What to connect with. The way to another computer is encrypted, unless the address itself says otherwise."""
    given = _read_address(url)
    hosts = f"{given.get('host', '')},{given.get('hostaddr', '')}".split(",")
    elsewhere = any(host not in LOCAL and not host.startswith("/") for host in hosts)
    return {"connect_timeout": CONNECT_SECONDS, **KEEPALIVE,
            **({"sslmode": _encryption(given)} if elsewhere else {}), **given}


class _Queries:
    """Our queries on a Postgres connection."""

    def __init__(self, connection: psycopg.Connection) -> None:
        self._connection = connection

    def execute(self, query: str, values: Sequence[Any] = ()) -> Rows:
        return self._connection.execute(query.replace("?", "%s"), values, binary=True)  # half the memory for photos

    def executemany(self, query: str, rows: Sequence[Sequence[Any]]) -> None:
        for values in rows:  # psycopg would send them all at once, which not every shared connection can take
            self.execute(query, values)


@contextmanager
def _deadline(connection: psycopg.Connection) -> Iterator[None]:
    """Hangs up when the work takes too long, which ends the wait for an answer with an error."""
    with socket.socket(fileno=os.dup(connection.fileno())) as line:  # ours, so it cannot be somebody else's by then
        timer = Timer(DEADLINE, line.shutdown, (socket.SHUT_RDWR,))
        timer.daemon = True
        timer.start()
        try:
            yield
        finally:
            timer.cancel()


def _create_tables(connection: psycopg.Connection[DictRow], schema: str) -> None:
    """Changes nothing when they are up to date, so the server also starts while the database only allows reading."""
    version = sha256(TABLES.encode())
    found = connection.execute("SELECT obj_description(to_regnamespace(%s), 'pg_namespace') AS version", (schema,))
    if found.fetchone()["version"] == version:
        return
    name = sql.Identifier(schema)
    connection.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(name))
    connection.execute(TABLES)
    connection.execute(sql.SQL("COMMENT ON SCHEMA {} IS {}").format(name, sql.Literal(version)))


class PostgresDatabase:
    """One connection per unit of work. One that stays open could break in the meantime, and would keep a hosted
    database from going to sleep."""

    def __init__(self, url: str, schema: str | None = None) -> None:
        schema = schema or SCHEMA_NAME
        limits = sql.SQL("; ").join(sql.SQL("SET LOCAL {} TO {}").format(sql.Identifier(limit), sql.Literal(value))
                                    for limit, value in LIMITS.items())
        self._together = sql.SQL("{}; SET LOCAL search_path TO {}").format(limits, sql.Identifier(schema))
        self._alone = sql.SQL("{}; SELECT pg_advisory_xact_lock({})").format(self._together, sql.Literal(QUEUE))
        self._reading = sql.SQL("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY; {}").format(self._together)
        self._options, self._places = connection_options(url), BoundedSemaphore(MAX_CONNECTIONS)
        try:
            with self._connect() as connection, connection.transaction():
                connection.execute(self._alone)
                _create_tables(connection, schema)
        except psycopg.Error as error:
            raise DatabaseSetupError(f"The database cannot be used: {error}") from None

    @contextmanager
    def _connect(self) -> Iterator[psycopg.Connection[DictRow]]:
        with psycopg.connect(**self._options, autocommit=True, prepare_threshold=None,
                             row_factory=dict_row) as connection, _deadline(connection):
            connection.isolation_level = psycopg.IsolationLevel.READ_COMMITTED  # sees what the one before it changed
            yield connection

    def transaction(self, alone: bool = True) -> AbstractContextManager[Connection]:
        """`alone` waits for all others that are, like SQLite does. Photos never change, so they need not wait."""
        return self._work(self._alone if alone else self._together)

    def reading(self) -> AbstractContextManager[Connection]:
        return self._work(self._reading)

    @contextmanager
    def _work(self, first: sql.Composed) -> Iterator[Connection]:
        storing = False
        if not self._places.acquire(timeout=CONNECT_SECONDS):
            raise NoAnswer(NO_ANSWER)
        try:
            with self._connect() as connection, connection.transaction():
                connection.execute(first)
                yield _Queries(connection)
                storing = True  # from here on, any error leaves open whether it was stored
        except (errors.DiskFull, errors.ReadOnlySqlTransaction) as error:
            log.warning("The database refused a change: %s", error)
            raise StorageUnavailable(FULL if isinstance(error, errors.DiskFull) else ONLY_READING) from error
        except psycopg.Error as error:
            if not storing and not isinstance(error, LOST):
                raise
            log.warning("The database did not answer: %s", error)
            raise NoAnswer(NO_ANSWER) from error
        finally:
            self._places.release()


class PostgresEvidence:
    """Photos in a table beside the cases."""

    def __init__(self, database: PostgresDatabase) -> None:
        self._database = database

    def save_all(self, inspection_id: str, capture_id: str, files: Mapping[str, bytes]) -> dict[str, StoredFile]:
        stored = {name: StoredFile(evidence_ref(inspection_id, capture_id, name), sha256(data))
                  for name, data in files.items()}
        with self._database.transaction(alone=False) as db:
            db.executemany("INSERT INTO evidence(ref, inspection_id, data) VALUES(?,?,?)",
                           [(stored[name].ref, inspection_id, data) for name, data in files.items()])
        return stored

    def read(self, ref: str) -> bytes:
        with self._database.reading() as db:
            row = db.execute("SELECT data FROM evidence WHERE ref=?", (ref,)).fetchone()
        if row is None:
            raise EvidenceError("Evidence is not available.")
        return row["data"]

    def delete_all(self, refs: Iterable[str]) -> None:
        with self._database.transaction(alone=False) as db:
            db.executemany("DELETE FROM evidence WHERE ref=?", [(ref,) for ref in refs])
