"""Settings come only from the environment, and problems never repeat a value."""
import re
from pathlib import Path

import pytest

from partsdesk.config import Settings


def test_default_settings_start_a_local_drill() -> None:
    settings = Settings.from_env({})
    assert settings == Settings(data_dir=Path("data")) and settings.problems() == ()


def test_weak_token_is_reported_without_its_value() -> None:
    problems = Settings.from_env({"PARTS_DESK_OPS_TOKEN": "hunter2"}).problems()
    assert len(problems) == 1 and "hunter2" not in problems[0]


def test_version_one_database_is_left_alone(tmp_path: Path) -> None:
    settings = Settings.from_env({"PARTS_DESK_DATA_DIR": str(tmp_path)})
    assert settings.db_path.parent == tmp_path and settings.db_path.name != "parts-desk.sqlite3"


def test_the_part_model_is_optional_and_a_missing_file_is_reported_without_its_path(tmp_path: Path) -> None:
    assert Settings.from_env({}).part_model is None
    lost = Settings.from_env({"PARTS_DESK_PART_MODEL": str(tmp_path / "gone.onnx")})
    assert lost.problems() == ("PARTS_DESK_PART_MODEL does not point to a file.",)
    (tmp_path / "gone.onnx").write_bytes(b"model")
    assert lost.problems() == () and lost.part_model == tmp_path / "gone.onnx"


def test_every_problem_is_reported_at_once() -> None:
    settings = Settings.from_env({"PARTS_DESK_OPS_TOKEN": "short", "PARTS_DESK_PART_MODEL": "/nowhere/model.onnx"})
    assert len(settings.problems()) == 2


@pytest.mark.parametrize(("text", "on"), [("", False), ("0", False), ("1", True), (" 1 ", True)])
def test_the_public_demo_is_off_until_it_is_switched_on(text: str, on: bool) -> None:
    settings = Settings.from_env({"PARTS_DESK_PUBLIC_DEMO": text})
    assert settings.public_demo is on and settings.problems() == ()


@pytest.mark.parametrize("text", ["yes", "true", "on", "2"])
def test_another_word_for_the_public_demo_is_reported(text: str) -> None:
    assert Settings.from_env({"PARTS_DESK_PUBLIC_DEMO": text}).problems() == (
        "PARTS_DESK_PUBLIC_DEMO must be 1, or empty.",)


def test_the_width_of_printed_codes_is_a_number_of_millimetres() -> None:
    assert Settings.from_env({}).qr_width_mm is None
    known = Settings.from_env({"PARTS_DESK_QR_WIDTH_MM": " 35.5 "})
    assert known.qr_width_mm == 35.5 and known.problems() == ()


@pytest.mark.parametrize("width", ["wide", "nan", "inf", "-35", "0", "4", "501", "35mm", "35,5"])
def test_an_impossible_width_is_reported_without_its_value(width: str) -> None:
    assert Settings.from_env({"PARTS_DESK_QR_WIDTH_MM": width}).problems() == (
        "PARTS_DESK_QR_WIDTH_MM must be a number of millimetres from 5 to 500.",)


def test_the_address_of_a_database_is_optional() -> None:
    assert Settings.from_env({}).database_url == ""
    for address in ("postgresql://desk:pw@db.example.com/parts?sslmode=require", "postgres://desk@localhost"):
        settings = Settings.from_env({"PARTS_DESK_DATABASE_URL": f" {address} "})
        assert settings.database_url == address and settings.problems() == ()


@pytest.mark.parametrize("address", ["mysql://desk:pw@db/parts", "postgresql+psycopg://desk:pw@db/parts", "db/parts",
                                     "host=db password=pw", "postgresql:desk:pw@db/parts"])
def test_another_kind_of_address_is_reported_without_its_value(address: str) -> None:
    assert Settings.from_env({"PARTS_DESK_DATABASE_URL": address}).problems() == (
        "PARTS_DESK_DATABASE_URL must start with postgresql://.",)


def test_printed_settings_do_not_show_secrets() -> None:
    settings = Settings.from_env({"PARTS_DESK_OPS_TOKEN": "hunter2" * 4,
                                  "PARTS_DESK_DATABASE_URL": "postgresql://desk:hunter2@db.example.com/parts"})
    assert "hunter2" not in f"{settings} {settings!r}"


@pytest.fixture
def with_boxer(tmp_path: Path) -> dict[str, str]:
    """Settings for a Boxer that is there."""
    for name in ("run_boxer.py", "python", "model.onnx"):
        (tmp_path / name).write_text("")
    (tmp_path / "python").chmod(0o700)
    return {"PARTS_DESK_SIZE_METHOD": "boxer", "PARTS_DESK_BOXER_DIR": str(tmp_path), "PARTS_DESK_QR_WIDTH_MM": "35",
            "PARTS_DESK_BOXER_PYTHON": str(tmp_path / "python"), "PARTS_DESK_PART_MODEL": str(tmp_path / "model.onnx")}


def test_boxer_is_only_needed_when_it_is_chosen(tmp_path: Path, with_boxer: dict[str, str]) -> None:
    assert Settings.from_env(with_boxer).problems() == ()
    lost = {"PARTS_DESK_BOXER_DIR": str(tmp_path / "gone"), "PARTS_DESK_BOXER_PYTHON": str(tmp_path / "gone/python")}
    assert Settings.from_env({**with_boxer, **lost, "PARTS_DESK_SIZE_METHOD": "qr"}).problems() == ()
    for paths in (lost, dict.fromkeys(lost, "")):
        assert Settings.from_env({**with_boxer, **paths}).problems() == (
            "PARTS_DESK_BOXER_DIR does not point to a folder with run_boxer.py.",
            "PARTS_DESK_BOXER_PYTHON does not point to a program.")


def test_a_python_that_cannot_be_started_is_reported(tmp_path: Path, with_boxer: dict[str, str]) -> None:
    (tmp_path / "python").chmod(0o600)
    assert Settings.from_env(with_boxer).problems() == ("PARTS_DESK_BOXER_PYTHON does not point to a program.",)


@pytest.mark.parametrize("missing", ["PARTS_DESK_QR_WIDTH_MM", "PARTS_DESK_PART_MODEL"])
def test_a_boxer_that_could_never_measure_is_reported(with_boxer: dict[str, str], missing: str) -> None:
    assert Settings.from_env({**with_boxer, missing: ""}).problems() == (
        "PARTS_DESK_SIZE_METHOD=boxer also needs PARTS_DESK_PART_MODEL and PARTS_DESK_QR_WIDTH_MM.",)


def test_an_unknown_size_method_is_reported_without_its_value() -> None:
    assert Settings.from_env({"PARTS_DESK_SIZE_METHOD": "guess"}).problems() == (
        "PARTS_DESK_SIZE_METHOD must be qr or boxer.",)


def test_the_example_file_lists_every_setting() -> None:
    root = Path(__file__).resolve().parents[1]
    used = set(re.findall(r"PARTS_DESK_[A-Z_]+", (root / "src/partsdesk/config.py").read_text()))
    assert used == set(re.findall(r"^(PARTS_DESK_[A-Z_]+)=", (root / ".env.example").read_text(), re.MULTILINE))
