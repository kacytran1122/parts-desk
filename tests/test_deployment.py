"""The files that describe a deployment use the names, ports and paths that the app really has."""
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from partsdesk.api.app import create_app
from partsdesk.config import MIN_TOKEN_LENGTH, Settings

ROOT = Path(__file__).resolve().parents[1]
AZURE = "deploy/azure/main.bicep"
DEPLOYMENTS = ("Dockerfile", "deploy/start.sh", AZURE, "deploy/azure/README.md", "render.yaml", ".env.example",
               "README.md")


class Names(dict[str, str]):
    """An empty environment that remembers which names were asked for."""

    def __init__(self) -> None:
        super().__init__()
        self.asked: set[str] = set()

    def get(self, name: str, default: str = "") -> str:
        self.asked.add(name)
        return default


@pytest.fixture(scope="module")
def settings() -> set[str]:
    names = Names()
    Settings.from_env(names)
    return names.asked


def text_of(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def number(pattern: str, name: str) -> int:
    found = re.findall(pattern, text_of(name))
    assert len(found) == 1, f"{pattern} is in {name} {len(found)} times"
    return int(found[0])


@pytest.mark.parametrize("name", DEPLOYMENTS)
def test_a_deployment_uses_only_settings_that_the_app_reads(name: str, settings: set[str]) -> None:
    used = set(re.findall(r"PARTS_DESK_[A-Z_]+", text_of(name))) - {"PARTS_DESK_TEST_DATABASE_URL"}  # for tests only
    assert used and used <= settings


def test_the_example_file_names_every_setting(settings: set[str]) -> None:
    assert set(re.findall(r"^(PARTS_DESK_[A-Z_]+)=", text_of(".env.example"), re.MULTILINE)) == settings


@pytest.mark.parametrize(("name", "pattern", "times"), [
    (AZURE, r"path: '([^']+)'", 2),  # once for the start and once for later
    ("render.yaml", r"healthCheckPath: (\S+)", 1),
])
def test_the_health_check_of_a_deployment_needs_no_token(name: str, pattern: str, times: int, tmp_path: Path) -> None:
    paths = re.findall(pattern, text_of(name))
    with TestClient(create_app(Settings(tmp_path, ops_token="t" * MIN_TOKEN_LENGTH))) as client:
        assert [client.get(path).json() for path in paths] == [{"status": "ok"}] * times


def test_azure_sends_requests_to_the_port_of_the_container() -> None:
    assert number(r"var port = (\d+)", AZURE) == number(r"\bPORT=(\d+)", "Dockerfile")


def test_azure_refuses_a_token_that_the_app_would_refuse() -> None:
    assert number(r"@minLength\((\d+)\)\n@secure\(\)\nparam operatorToken", AZURE) == MIN_TOKEN_LENGTH


def test_azure_waits_longer_for_a_photo_than_the_server_does() -> None:
    server = number(r"--timeout-graceful-shutdown (\d+)", "deploy/start.sh")
    assert number(r"terminationGracePeriodSeconds: (\d+)", AZURE) > server
