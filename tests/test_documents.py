"""The documents point to files, folders and settings that exist."""
import re
from pathlib import Path

import pytest

from partsdesk.inputs.upload import parse_camera

ROOT = Path(__file__).resolve().parents[1]
DOCUMENTS = ("README.md", "docs/technical-plan.md", "deploy/azure/README.md")


@pytest.mark.parametrize("name", DOCUMENTS)
def test_links_lead_to_files_that_exist(name: str) -> None:
    document = ROOT / name
    links = re.findall(r"\]\((?!https?://|#)([^)#\s]+)", document.read_text(encoding="utf-8"))
    assert links and [link for link in links if not (document.parent / link).exists()] == []


@pytest.mark.parametrize("name", ["README.md", "docs/technical-plan.md"])
def test_every_folder_of_the_app_is_explained(name: str) -> None:
    folders = {path.name for path in (ROOT / "src/partsdesk").iterdir() if (path / "__init__.py").exists()}
    named = re.findall(r"\]\((?:\.\./)?src/partsdesk/([a-z]+)/\)", (ROOT / name).read_text(encoding="utf-8"))
    assert folders <= set(named)


def test_the_app_accepts_the_example_of_camera_data() -> None:
    [example] = re.findall(r"```json\n(.+?)```", (ROOT / "README.md").read_text(encoding="utf-8"), re.DOTALL)
    assert parse_camera(example).gravity is not None
