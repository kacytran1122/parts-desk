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
