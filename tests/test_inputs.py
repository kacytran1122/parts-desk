"""The live-call integration is gone, and nothing may quietly bring it back."""
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
REMOVED = ("chert", "livekit", "facetime", "imessage")
CHECKED = tuple(path for folder in ("src", "frontend/src", "web/public", "web/api", ".github", ".devcontainer")
                for path in sorted((ROOT / folder).rglob("*"))
                if path.suffix in {".py", ".ts", ".tsx", ".js", ".html", ".css", ".yml", ".json"})


@pytest.mark.parametrize("path", CHECKED, ids=lambda path: str(path.relative_to(ROOT)))
def test_source_never_mentions_the_removed_live_call_code(path: Path) -> None:
    text = path.read_text(encoding="utf-8").lower()
    assert not [name for name in REMOVED if name in text]


def test_locked_packages_exclude_the_removed_live_call_libraries() -> None:
    packages = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))["package"]
    assert not [item["name"] for item in packages if any(name in item["name"] for name in REMOVED)]
