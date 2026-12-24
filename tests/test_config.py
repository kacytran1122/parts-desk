"""Settings come only from the environment, and problems never repeat a value."""
from pathlib import Path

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
