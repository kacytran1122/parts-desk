"""Postgres, for a server without a disk of its own, such as a container on Azure."""
from __future__ import annotations

import logging
import os
import re
import socket
import struct
import threading
import time
import traceback
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager, suppress
from dataclasses import replace
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.conninfo import conninfo_to_dict
from storages import URL, own_schema, storage_in
from test_api import AUTH, TOKEN, post, start_with_confirmed_tag

from partsdesk.api.app import create_app
from partsdesk.config import Settings
from partsdesk.domain import Inspection, Stage
from partsdesk.rules import GE_FOOTER_RULE
from partsdesk.storage import repository as repo
from partsdesk.storage.database import NoAnswer, StorageUnavailable
from partsdesk.storage.factory import Storage
from partsdesk.storage.postgres import (LIMITS, MAX_CONNECTIONS, SCHEMA_NAME, TABLES, DatabaseSetupError,
                                         PostgresDatabase, PostgresEvidence, connection_options)

CASE = Inspection("abc123", "judging", Stage.AWAITING_TAG, "operator", 1.5, 1.5, None, 0)
GUIDE = Path(__file__).resolve().parents[1] / "deploy/azure/README.md"
DAY = 24 * 60 * 60


@pytest.fixture
def storage(tmp_path: Path) -> Iterator[Storage]:
    with storage_in("postgres", tmp_path) as storage:
        with storage.database.transaction() as db:
            repo.add_rule(db, GE_FOOTER_RULE)
            repo.insert_inspection(db, CASE, GE_FOOTER_RULE)
        yield storage


def url_with(setting: str) -> str:
    """The address of the same database, with another default for its sessions."""
    return f"{URL}{'&' if '?' in URL else '?'}options=-c%20{setting.replace('=', '%3D')}"


def nobody_there(*_: object, **__: object) -> None:
    raise psycopg.OperationalError("connection refused")


@contextmanager
def silent_database(seconds: float) -> Iterator[str]:
    """Lets everybody in, and then says nothing until it hangs up."""
    welcome = struct.pack("!cii", b"R", 8, 0) + struct.pack("!cic", b"Z", 5, b"I")  # signed in, ready for a query

    def serve() -> None:
        with suppress(OSError):  # closed at the end of the test
            while True:
                visitor, _ = server.accept()
                visitor.recv(1024)
                visitor.sendall(welcome)
                threading.Timer(seconds, visitor.close).start()

    with socket.create_server(("127.0.0.1", 0)) as server:
        threading.Thread(target=serve, daemon=True).start()
        yield f"postgresql://desk@127.0.0.1:{server.getsockname()[1]}/parts?sslmode=disable&gssencmode=disable"


# The address ------------------------------------------------------------------

@pytest.mark.parametrize(("url", "mode"), [
    ("postgresql://desk:secret@db.example.com/parts", "require"),
    ("postgres://desk:secret@db.example.com:6543/parts?connect_timeout=5", "require"),
    ("postgresql://desk:secret@db.example.com/parts?sslmode=verify-full", "verify-full"),
    ("postgresql://desk:secret@database/parts?sslmode=disable", "disable"),  # the operator's own decision
    ("postgresql://desk:secret@127.0.0.1/parts", None),
    ("postgresql://desk:secret@localhost,db.example.com/parts", "require"),
    ("postgresql://desk:secret@/parts?host=/run/postgresql", None),
    ("postgresql://desk:secret@db.example.com/parts?sslrootcert=system", "verify-full"),  # accepts nothing less
    ("postgresql://desk:secret@localhost/parts?hostaddr=203.0.113.7", "require"),
    ("postgresql://desk:secret@db.example.com/parts?sslmode=", "require"),
])
def test_the_way_to_another_computer_is_encrypted(url: str, mode: str | None) -> None:
    assert connection_options(url).get("sslmode") == mode


@pytest.mark.parametrize(("name", "value", "mode"), [
    ("PGSSLMODE", "verify-full", "verify-full"), ("PGSSLMODE", "disable", "require"),
    ("PGSSLROOTCERT", "system", "verify-full")])
def test_the_environment_can_only_ask_for_more(
        monkeypatch: pytest.MonkeyPatch, name: str, value: str, mode: str) -> None:
    monkeypatch.setenv(name, value)
    assert connection_options("postgresql://desk:secret@db.example.com/parts")["sslmode"] == mode


@pytest.mark.parametrize("url", ["postgresql:///parts", "postgresql://desk:secret@/parts", "postgresql://?service=desk",
                                 "postgresql://desk:secret@localhost/parts?service=desk"])
def test_the_address_has_to_name_the_host_itself(url: str) -> None:
    """Else it comes from somewhere else, and we could not tell whether the way has to be encrypted."""
    with pytest.raises(DatabaseSetupError, match="has to name the host"):
        connection_options(url)


def test_what_the_address_says_comes_before_our_own_choices() -> None:
    options = connection_options("postgresql://db.example.com/parts?connect_timeout=5&keepalives_idle=9")
    assert (options["connect_timeout"], options["keepalives_idle"]) == ("5", "9")


@pytest.mark.parametrize("url", ["postgresql://desk:se%cret@db.example.com/parts", "postgresql://desk:secret@[::1/parts",
                                 "postgresql://desk:secret@db.example.com/parts?secret=1",
                                 "postgresql://desk:se@cret@db.example.com/parts",  # read as the host cret@db...
                                 "postgresql://desk:se/cret@db.example.com/parts",  # read as the port se
                                 "postgresql://desk:12/cret@db.example.com/parts"])
def test_an_address_that_cannot_be_read_is_not_repeated(url: str) -> None:
    with pytest.raises(DatabaseSetupError, match="PARTS_DESK_DATABASE_URL") as refused:
        connection_options(url)
    assert "cret" not in "".join(traceback.format_exception(refused.value))


def test_a_database_that_does_not_answer_stops_the_start_and_keeps_the_password(tmp_path: Path) -> None:
    settings = Settings(tmp_path, database_url="postgresql://desk:hunter2-secret@127.0.0.1:1/parts")
    with pytest.raises(DatabaseSetupError, match="Connection refused") as refused:
        create_app(settings)
    assert "hunter2" not in "".join(traceback.format_exception(refused.value))


# The database -----------------------------------------------------------------

def test_the_tables_are_not_in_the_public_schema(storage: Storage) -> None:
    """Some hosts publish that one through a web API of their own."""
    with storage.database.transaction() as db:
        ours = {row["table_schema"] for row in db.execute(
            "SELECT table_schema FROM information_schema.tables WHERE table_name IN ('inspections', 'evidence')")}
    assert "public" not in ours


def test_starting_again_keeps_the_cases() -> None:
    with own_schema() as schema:
        for _ in range(2):
            with PostgresDatabase(URL, schema).transaction() as db:
                repo.add_rule(db, GE_FOOTER_RULE)
                if not list(db.execute("SELECT id FROM inspections")):
                    repo.insert_inspection(db, CASE, GE_FOOTER_RULE)
        with PostgresDatabase(URL, schema).reading() as db:
            assert repo.get_inspection(db, CASE.id) == CASE


def test_starting_again_brings_new_tables(monkeypatch: pytest.MonkeyPatch) -> None:
    with own_schema() as schema:
        PostgresDatabase(URL, schema)
        monkeypatch.setattr("partsdesk.storage.postgres.TABLES", TABLES + "CREATE TABLE later(id TEXT)")
        for _ in range(2):  # the second time, creating it would fail
            with PostgresDatabase(URL, schema).reading() as db:
                assert list(db.execute("SELECT id FROM later")) == []


def test_several_servers_can_start_at_once() -> None:
    with own_schema() as schema, ThreadPoolExecutor(8) as threads:
        assert len(list(threads.map(lambda _: PostgresDatabase(URL, schema), range(8)))) == 8


@pytest.mark.parametrize("use", ["transaction", "reading"])
def test_nothing_can_block_the_database_for_long(storage: Storage, use: str) -> None:
    with getattr(storage.database, use)() as db:
        assert {name: db.execute(f"SHOW {name}").fetchone()[name] for name in LIMITS} == LIMITS


def test_a_change_sees_what_the_one_before_it_has_stored() -> None:
    """It waits for that one first. A stricter default of the database would show it an older state."""
    with own_schema() as schema:
        database = PostgresDatabase(url_with("default_transaction_isolation=serializable"), schema)
        with database.transaction() as db:
            assert db.execute("SHOW transaction_isolation").fetchone()["transaction_isolation"] == "read committed"


def test_nothing_stays_behind_on_a_connection(storage: Storage) -> None:
    """Some hosts hand the same connection to somebody else after each transaction."""
    with storage.database.transaction() as db:
        for _ in range(12):
            repo.get_inspection(db, CASE.id)
        assert list(db.execute("SELECT name FROM pg_prepared_statements")) == []


def test_no_connection_stays_open(storage: Storage) -> None:
    """It could break in the meantime, and it would keep a hosted database awake until its free hours run out."""
    with storage.database.transaction() as db:
        process = db.execute("SELECT pg_backend_pid() AS process").fetchone()["process"]
    with psycopg.connect(URL, autocommit=True) as other:
        deadline = time.monotonic() + 10
        while other.execute("SELECT 1 FROM pg_stat_activity WHERE pid=%s", (process,)).fetchone():
            assert time.monotonic() < deadline, "The connection stays open."
            time.sleep(0.01)
    assert not [thread for thread in threading.enumerate() if isinstance(thread, threading.Timer)]


def test_a_small_database_is_not_flooded_with_connections(storage: Storage, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("partsdesk.storage.postgres.CONNECT_SECONDS", 0.1)
    with ExitStack() as at_once:
        for _ in range(MAX_CONNECTIONS):
            at_once.enter_context(storage.database.reading())
        with pytest.raises(NoAnswer), storage.database.reading():
            pytest.fail("There was one more connection.")
    with storage.database.reading() as db:
        assert repo.get_inspection(db, CASE.id) == CASE


def test_an_outage_is_reported_in_our_own_words_and_leaves_no_trace(
        storage: Storage, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    ref = storage.evidence.save_all(CASE.id, "cap", {"crop.png": b"x"})["crop.png"].ref
    with monkeypatch.context() as outage:
        outage.setattr(psycopg, "connect", nobody_there)
        for _ in range(MAX_CONNECTIONS):
            for use, what in ((storage.evidence.read, ref), (storage.evidence.delete_all, [ref])):
                with pytest.raises(NoAnswer, match="^The database did not answer."):
                    use(what)
    assert "The database did not answer: connection refused" in caplog.text
    assert storage.evidence.read(ref) == b"x"


@pytest.mark.parametrize("use", ["transaction", "reading"])
def test_a_database_that_falls_silent_does_not_hold_a_request_for_ever(
        storage: Storage, monkeypatch: pytest.MonkeyPatch, use: str) -> None:
    """Such as a proxy between us and the database that is stuck. The network itself is fine then."""
    connect, started = psycopg.connect, time.monotonic()
    with silent_database(seconds=4) as url, monkeypatch.context() as silence:
        silence.setattr("partsdesk.storage.postgres.DEADLINE", 0.2)
        silence.setattr(psycopg, "connect", lambda **options: connect(**{**options, **conninfo_to_dict(url)}))
        with pytest.raises(NoAnswer), getattr(storage.database, use)():
            pytest.fail("The database never said that it is ready.")
    assert time.monotonic() - started < 2


def test_a_change_that_took_too_long_is_reported_like_a_lost_connection(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(LIMITS, "idle_in_transaction_session_timeout", "100ms")
    with own_schema() as schema:
        database = PostgresDatabase(URL, schema)
        with pytest.raises(NoAnswer), database.transaction() as db:
            time.sleep(0.4)
            db.execute("SELECT 1")


@pytest.mark.parametrize(("code", "message"), [("53100", "^The database is full."),
                                              ("25006", "^The database takes no changes now.")])
def test_a_database_that_takes_nothing_new_says_so(storage: Storage, code: str, message: str) -> None:
    with storage.database.transaction() as db:
        db.execute("CREATE FUNCTION refuse() RETURNS trigger LANGUAGE plpgsql AS "
                   f"$$ BEGIN RAISE EXCEPTION 'project size limit' USING ERRCODE = '{code}'; END $$")
        db.execute("CREATE TRIGGER no_space BEFORE INSERT ON evidence EXECUTE FUNCTION refuse()")
    with pytest.raises(StorageUnavailable, match=message) as refused:
        storage.evidence.save_all(CASE.id, "cap", {"crop.png": b"x"})
    assert not isinstance(refused.value, NoAnswer)  # it did answer, so nothing was stored


def test_any_error_while_storing_leaves_open_whether_it_was_stored(storage: Storage) -> None:
    """Some hosts report a connection that broke with a code of their own."""
    with storage.database.transaction() as db:
        db.execute("CREATE FUNCTION refuse() RETURNS trigger LANGUAGE plpgsql AS "
                   "$$ BEGIN RAISE EXCEPTION 'the server is gone' USING ERRCODE = 'XX000'; END $$")
        db.execute("CREATE CONSTRAINT TRIGGER late AFTER INSERT ON events DEFERRABLE INITIALLY DEFERRED "
                   "FOR EACH ROW EXECUTE FUNCTION refuse()")
    with pytest.raises(NoAnswer), storage.database.transaction() as db:
        repo.append_event(db, CASE, "note", "an event", 2.0)
    with pytest.raises(psycopg.errors.InvalidTextRepresentation), storage.database.transaction() as db:
        db.execute("SELECT CAST('x' AS INTEGER)")  # before that, a mistake of ours stays one


def test_queries_are_sent_one_at_a_time(storage: Storage, monkeypatch: pytest.MonkeyPatch) -> None:
    """The shared connections of some hosts lose track when a client sends several at once, as psycopg likes to do."""
    def not_here(_: object) -> None:
        raise AssertionError("Several queries were sent at once.")

    monkeypatch.setattr(psycopg.Pipeline, "__enter__", not_here)
    storage.evidence.save_all(CASE.id, "cap", {"original.png": b"photo", "crop.png": b"x"})
    assert storage.evidence.read("abc123/cap-crop.png") == b"x"


def test_deleting_an_inspection_deletes_all_of_it(storage: Storage) -> None:
    storage.evidence.save_all(CASE.id, "cap", {"original.png": b"photo", "crop.png": b"x"})
    with storage.database.transaction() as db:
        repo.append_event(db, CASE, "note", "an event", 2.0)
        db.execute("DELETE FROM inspections WHERE id=?", (CASE.id,))
        assert list(db.execute("SELECT ref FROM evidence")) == list(db.execute("SELECT seq FROM events")) == []


# The whole server -------------------------------------------------------------

def test_the_guide_makes_room_in_a_database_that_its_host_has_locked() -> None:
    """The SQL editor of a host sends each block as it is."""
    commands = re.findall(r"```sql\n(.+?)```", GUIDE.read_text(encoding="utf-8"), re.DOTALL)
    now = time.time()
    with own_schema() as schema:
        database = PostgresDatabase(URL, schema)
        photos = PostgresEvidence(database)
        with database.transaction() as db:
            repo.add_rule(db, GE_FOOTER_RULE)
            for name, days in (("old", 91), ("recent", 89)):
                changed = replace(CASE, id=name, created_at=now - 200 * DAY, updated_at=now - days * DAY)
                repo.insert_inspection(db, changed, GE_FOOTER_RULE)
        for name in ("old", "recent"):
            photos.save_all(name, "photo", {"original.png": os.urandom(500_000)})
        with psycopg.connect(url_with("default_transaction_read_only=on"), autocommit=True) as owner:
            def stored_bytes() -> int:
                return owner.execute("SELECT pg_total_relation_size(%s)", (f"{schema}.evidence",)).fetchone()[0]

            full = stored_bytes()
            for command in commands:
                assert command.count(f"{SCHEMA_NAME}.") == 1
                owner.execute(command.replace(f"{SCHEMA_NAME}.", f"{schema}."))
            with database.reading() as db:
                assert [row["id"] for row in db.execute("SELECT id FROM inspections")] == ["recent"]
                assert [row["inspection_id"] for row in db.execute("SELECT inspection_id FROM evidence")] == ["recent"]
            photos.save_all("recent", "next", {"original.png": os.urandom(400_000)})
            assert stored_bytes() - full < 100_000  # the new photo has taken the place of the old one


def test_cases_outlive_the_server_and_its_disk(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                               caplog: pytest.LogCaptureFixture) -> None:
    """Azure throws the container away, with all of its files."""
    caplog.set_level(logging.DEBUG)
    with own_schema() as schema:
        monkeypatch.setattr("partsdesk.storage.postgres.SCHEMA_NAME", schema)

        def server(disk: str) -> TestClient:
            return TestClient(create_app(Settings(tmp_path / disk, ops_token=TOKEN, database_url=URL)))

        with server("first") as client:
            key = start_with_confirmed_tag(client)
            pending = post(client, f"/api/inspections/{key}/fixtures", {"variant": "missing"}).json()["pending"]
            before = client.get(f"/api/inspections/{key}", headers=AUTH).json()
        with server("second") as client:
            assert client.get(f"/api/inspections/{key}", headers=AUTH).json() == before
            photo = client.get(f"/api/inspections/{key}/captures/{pending['id']}/original", headers=AUTH)
            assert photo.headers["content-type"] == "image/png" and len(photo.content) > 10_000
            done = post(client, f"/api/inspections/{key}/captures/{pending['id']}/confirm").json()
            assert done["review_status"] == "inspector_review_needed"
    assert not [path for path in tmp_path.rglob("*") if path.is_file()]
    assert URL not in caplog.text and psycopg.conninfo.conninfo_to_dict(URL)["password"] not in caplog.text


def test_a_full_database_that_only_allows_reading_still_shows_the_cases(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Some hosts do that. The server starts whenever somebody visits, so this has to work from its start."""
    with own_schema() as schema:
        monkeypatch.setattr("partsdesk.storage.postgres.SCHEMA_NAME", schema)
        with TestClient(create_app(Settings(tmp_path, ops_token=TOKEN, database_url=URL))) as client:
            case = f"/api/inspections/{start_with_confirmed_tag(client)}"
            before = client.get(case, headers=AUTH).json()
        only_reading = url_with("default_transaction_read_only=on")
        with TestClient(create_app(Settings(tmp_path, ops_token=TOKEN, database_url=only_reading))) as client:
            assert client.get(case, headers=AUTH).json() == before
            assert client.get(f"{case}/captures/{before['tag']['id']}/original", headers=AUTH).status_code == 200
            refused = post(client, "/api/inspections")
    assert refused.status_code == 503 and refused.json()["detail"].startswith("The database takes no changes now.")


def test_a_database_that_stops_answering_gives_a_clear_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with own_schema() as schema:
        monkeypatch.setattr("partsdesk.storage.postgres.SCHEMA_NAME", schema)
        client = TestClient(create_app(Settings(tmp_path, ops_token=TOKEN, database_url=URL)))
        with monkeypatch.context() as outage:
            outage.setattr(psycopg, "connect", nobody_there)
            answer = post(client, "/api/inspections")
        assert answer.status_code == 503 and answer.json()["detail"].startswith("The database did not answer.")
        assert post(client, "/api/inspections").status_code == 200
