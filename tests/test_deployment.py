"""The files that describe a deployment use the names, ports and paths that the app really has."""
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from partsdesk.api.app import create_app
from partsdesk.config import MIN_TOKEN_LENGTH, Settings

ROOT = Path(__file__).resolve().parents[1]
AZURE, AZURE_DEMO = "deploy/azure/main.bicep", "deploy/azure/demo.bicep"
AZURE_WAITS = 30  # seconds between asking a server to stop and ending it
SECONDS_TO_START = 50
FULL_APP = {"ops_token": "t" * MIN_TOKEN_LENGTH}
DEPLOYMENTS = ("Dockerfile", "deploy/start.sh", AZURE, AZURE_DEMO, "deploy/azure/README.md", "render.yaml",
               ".env.example", "README.md")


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


@pytest.mark.parametrize(("name", "pattern", "settings"), [
    (AZURE, r"path: '([^']+)'", FULL_APP),
    (AZURE_DEMO, r"path: '([^']+)'", {"public_demo": True}),
    ("render.yaml", r"healthCheckPath: (\S+)", FULL_APP),
])
def test_the_health_check_of_a_deployment_needs_no_token(name: str, pattern: str, settings: dict,
                                                         tmp_path: Path) -> None:
    [path] = re.findall(pattern, text_of(name))
    with TestClient(create_app(Settings(tmp_path, **settings))) as client:
        assert client.get(path).json() == {"status": "ok"}


@pytest.mark.parametrize("name", [AZURE, AZURE_DEMO])
def test_azure_sends_requests_to_the_port_of_the_container(name: str) -> None:
    assert number(r"var port = (\d+)", name) == number(r"\bPORT=(\d+)", "Dockerfile")


@pytest.mark.parametrize("name", [AZURE, AZURE_DEMO])
def test_azure_checks_a_server_at_the_start_and_goes_on_checking_it(name: str) -> None:
    assert re.findall(r"type: '(\w+)', httpGet: health", text_of(name)) == ["Startup", "Readiness", "Liveness"]


@pytest.mark.parametrize("name", [AZURE, AZURE_DEMO])
def test_azure_sees_within_a_second_that_a_server_is_ready(name: str) -> None:
    """The first visitor after a pause waits for both checks. When they ran every five seconds, that took twelve."""
    assert number(r"type: 'Startup', httpGet: health, periodSeconds: (\d+)", name) == 1
    assert number(r"type: 'Readiness', httpGet: health, periodSeconds: (\d+)", name) == 1


@pytest.mark.parametrize("name", [AZURE, AZURE_DEMO])
def test_azure_gives_a_server_time_to_start(name: str) -> None:
    """A database may have to wake up first."""
    assert number(r"type: 'Startup'.*failureThreshold: (\d+)", name) >= SECONDS_TO_START


def test_azure_refuses_a_token_that_the_app_would_refuse() -> None:
    assert number(r"@minLength\((\d+)\)\n@secure\(\)\nparam operatorToken", AZURE) == MIN_TOKEN_LENGTH


@pytest.mark.parametrize("name", [AZURE, AZURE_DEMO])
def test_the_server_gives_up_on_a_photo_before_azure_ends_it(name: str) -> None:
    """Azure waits 30 seconds. Its newer kind of environment, express, refuses a file that asks for another number."""
    assert "terminationGracePeriodSeconds:" not in text_of(name)
    assert number(r"--timeout-graceful-shutdown (\d+)", "deploy/start.sh") < AZURE_WAITS


def test_github_stops_a_server_as_azure_does() -> None:
    assert number(r"docker stop -t (\d+)", ".github/workflows/ci.yml") == AZURE_WAITS


@pytest.mark.parametrize("name", [AZURE, AZURE_DEMO])
def test_azure_runs_one_small_server_at_most_and_stops_it_when_nobody_uses_it(name: str) -> None:
    """Every further copy, and every hour without visitors, would cost money."""
    assert number(r"minReplicas: (\d+)", name) == 0 and number(r"maxReplicas: (\d+)", name) == 1
    assert number(r"cpu: (\d+)", name) == 1 and number(r"memory: '(\d+)Gi'", name) == 2


@pytest.mark.parametrize("name", [AZURE, AZURE_DEMO])
def test_azure_stores_no_logs_because_they_would_cost_extra(name: str) -> None:
    """The setting has to be left out for that. Azure refuses the word 'none', although its reference lists it."""
    assert "appLogsConfiguration:" not in text_of(name)


def test_the_demo_on_azure_is_switched_on_and_holds_no_secrets() -> None:
    assert "{ name: 'PARTS_DESK_PUBLIC_DEMO', value: '1' }" in text_of(AZURE_DEMO)
    assert not re.search(r"@secure|secrets:|secretRef|operatorToken|databaseUrl", text_of(AZURE_DEMO))


def test_both_servers_on_azure_share_one_environment() -> None:
    """Whoever starts with the demo and adds the full app later must not change the first one."""
    first, second = (re.findall(r"^resource environment .*?^}", text_of(name), re.MULTILINE | re.DOTALL)
                     for name in (AZURE, AZURE_DEMO))
    assert len(first) == 1 and first == second
