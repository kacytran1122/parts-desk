"""Postgres, for a server without a disk of its own, such as a container on Azure."""
from __future__ import annotations

import logging
import time
import traceback
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient
from storages import URL, own_schema, storage_in
from test_api import AUTH, TOKEN, post, start_with_confirmed_tag

from partsdesk.api.app import create_app
from partsdesk.config import Settings
from partsdesk.domain import Inspection, Stage
from partsdesk.rules import GE_FOOTER_RULE
from partsdesk.storage import repository as repo
from partsdesk.storage.database import NoAnswer, StorageUnavailable
from partsdesk.storage.factory import Storage
from partsdesk.storage.postgres import LIMITS, TABLES, DatabaseSetupError, PostgresDatabase, connection_options

CASE = Inspection("abc123", "judging", Stage.AWAITING_TAG, "operator", 1.5, 1.5, None, 0)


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


@pytest.mark.parametrize(("setting", "mode"), [("verify-full", "verify-full"), ("disable", "require")])
def test_the_environment_can_only_ask_for_more(monkeypatch: pytest.MonkeyPatch, setting: str, mode: str) -> None:
    monkeypatch.setenv("PGSSLMODE", setting)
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
            database = PostgresDatabase(URL, schema)
            with database.transaction() as db:
                repo.add_rule(db, GE_FOOTER_RULE)
                if not list(db.execute("SELECT id FROM inspections")):
                    repo.insert_inspection(db, CASE, GE_FOOTER_RULE)
            database.close()
        database = PostgresDatabase(URL, schema)
        with database.transaction() as db:
            assert repo.get_inspection(db, CASE.id) == CASE
        database.close()


def test_starting_again_brings_new_tables(monkeypatch: pytest.MonkeyPatch) -> None:
    with own_schema() as schema:
        PostgresDatabase(URL, schema).close()
        monkeypatch.setattr("partsdesk.storage.postgres.TABLES", TABLES + "CREATE TABLE later(id TEXT)")
        for _ in range(2):  # the second time, creating it would fail
            database = PostgresDatabase(URL, schema)
            with database.reading() as db:
                assert list(db.execute("SELECT id FROM later")) == []
            database.close()


def test_several_servers_can_start_at_once() -> None:
    with own_schema() as schema, ThreadPoolExecutor(8) as threads:
        for database in threads.map(lambda _: PostgresDatabase(URL, schema), range(8)):
            database.close()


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
        database.close()


def test_nothing_stays_behind_on_a_connection(storage: Storage) -> None:
    """Some hosts hand the same connection to somebody else after each transaction."""
    with storage.database.transaction() as db:
        for _ in range(12):
            repo.get_inspection(db, CASE.id)
        assert list(db.execute("SELECT name FROM pg_prepared_statements")) == []


def test_connections_are_closed_when_nobody_needs_them(monkeypatch: pytest.MonkeyPatch) -> None:
    """Else a hosted database never goes to sleep, and its free hours run out."""
    monkeypatch.setattr("partsdesk.storage.postgres.IDLE_SECONDS", 0.2)
    with own_schema() as schema, psycopg.connect(URL, autocommit=True) as other:
        database = PostgresDatabase(URL, schema)
        with database.transaction() as db:
            process = db.execute("SELECT pg_backend_pid() AS process").fetchone()["process"]
        deadline = time.monotonic() + 10
        while other.execute("SELECT 1 FROM pg_stat_activity WHERE pid=%s", (process,)).fetchone():
            assert time.monotonic() < deadline, "The connection stays open."
            time.sleep(0.05)
        database.close()


def test_a_connection_that_the_host_closed_is_replaced(storage: Storage) -> None:
    with storage.database.transaction() as db:
        process = db.execute("SELECT pg_backend_pid() AS process").fetchone()["process"]
    with psycopg.connect(URL, autocommit=True) as other:
        other.execute("SELECT pg_terminate_backend(%s)", (process,))
    with storage.database.transaction() as db:
        assert repo.get_inspection(db, CASE.id) == CASE


def test_a_database_that_is_gone_is_reported_in_our_own_words(
        storage: Storage, caplog: pytest.LogCaptureFixture) -> None:
    storage.database.close()
    ref = "abc123/cap-crop.png"
    for use, what in ((storage.evidence.read, ref), (storage.evidence.delete_all, [ref])):
        with pytest.raises(NoAnswer, match="^The database did not answer."):
            use(what)
    assert "The database did not answer" in caplog.text


def test_the_first_request_after_an_outage_works(monkeypatch: pytest.MonkeyPatch) -> None:
    """Left alone, the pool of connections waits longer after each failure, and requests fail for that long too."""
    def nobody_there(*_: object, **__: object) -> None:
        raise psycopg.OperationalError("connection refused")

    monkeypatch.setattr("partsdesk.storage.postgres.CONNECT_SECONDS", 0.4)
    with own_schema() as schema:
        database = PostgresDatabase(URL, schema)
        with monkeypatch.context() as outage:
            outage.setattr(psycopg.Connection, "connect", nobody_there)
            for _ in range(4):
                with pytest.raises(NoAnswer), database.reading():
                    pytest.fail("There is no connection.")
        with database.reading() as db:
            assert list(db.execute("SELECT id FROM inspections")) == []
        database.close()


def test_a_change_that_took_too_long_is_reported_like_a_lost_connection(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(LIMITS, "idle_in_transaction_session_timeout", "100ms")
    with own_schema() as schema:
        database = PostgresDatabase(URL, schema)
        with pytest.raises(NoAnswer), database.transaction() as db:
            time.sleep(0.4)
            db.execute("SELECT 1")
        database.close()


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


def test_a_server_that_stopped_has_let_go_of_the_database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The same as a database that stops answering, which has to give a clear error."""
    with own_schema() as schema:
        monkeypatch.setattr("partsdesk.storage.postgres.SCHEMA_NAME", schema)
        app = create_app(Settings(tmp_path, ops_token=TOKEN, database_url=URL))
        with TestClient(app) as client:
            assert post(client, "/api/inspections").status_code == 200
        answer = post(client, "/api/inspections")
    assert answer.status_code == 503 and answer.json()["detail"].startswith("The database did not answer.")
