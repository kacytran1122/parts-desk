"""Live calls, Vercel and HTML files are gone, and nothing may quietly bring them back."""
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
REMOVED = ("chert", "livekit", "facetime", "imessage", "vercel")
OURS = ("src", "scripts", "deploy", "frontend/src", "frontend/public", "frontend/scripts", ".github", ".devcontainer")
FILES = tuple(path for folder in OURS for path in sorted((ROOT / folder).rglob("*")))
CHECKED = tuple(path for path in FILES if path.suffix in {".py", ".ts", ".tsx", ".js", ".mjs", ".css", ".yml", ".json",
                                                          ".sh", ".bicep", ".md"})


@pytest.mark.parametrize("path", CHECKED, ids=lambda path: str(path.relative_to(ROOT)))
def test_nothing_mentions_what_was_removed(path: Path) -> None:
    text = path.read_text(encoding="utf-8").lower()
    assert not [name for name in REMOVED if name in text]


def test_react_writes_the_pages_so_there_are_no_html_files() -> None:
    """Node.js builds them into frontend/dist, which is not part of the repo."""
    assert not [path for path in (*FILES, *(ROOT / "frontend").iterdir()) if path.suffix == ".html"]


def test_locked_packages_exclude_the_removed_live_call_libraries() -> None:
    packages = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))["package"]
    assert not [item["name"] for item in packages if any(name in item["name"] for name in REMOVED)]
