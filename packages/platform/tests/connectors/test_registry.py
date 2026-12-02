"""The connector registry (R4): a connector is on only when its settings say so, an enabled one
without its required settings stops the start naming them, its secrets reach the redactor, and
the platform starts without a disabled connector or one with no credential yet."""

from __future__ import annotations

import dataclasses
import os
from typing import Any, cast

import httpx
import pytest
from pydantic_settings import SettingsConfigDict

from coworkers_platform import connectors


@pytest.fixture(autouse=True)
def _no_connector_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in list(os.environ):
        if name.startswith(tuple(f"COWORKERS_{c.upper()}__" for c in connectors.BY_NAME)):
            monkeypatch.delenv(name)


@pytest.mark.parametrize(
    ("env", "enabled", "error"),
    [
        ({}, set(), None),  # off by default
        ({"COWORKERS_REDMINE__URL": "http://redmine"}, set(), None),  # a URL alone doesn't
        (
            {"COWORKERS_REDMINE__ENABLED": "true", "COWORKERS_REDMINE__URL": "http://redmine"},
            {"redmine"},
            None,
        ),
        ({"COWORKERS_GITEA__ENABLED": "true"}, None, "COWORKERS_GITEA__URL"),
        ({"COWORKERS_GITEA__ENABLED": "maybe"}, None, "COWORKERS_GITEA__ENABLED"),
        ({"COWORKERS_GITEA__ENABLED": ""}, set(), None),  # empty is unset, so off
        (
            {"COWORKERS_GITEA__ENABLED": "true", "COWORKERS_GITEA__URL": ""},
            None,
            "COWORKERS_GITEA__URL",
        ),
        (
            {"COWORKERS_MATTERMOST__ENABLED": "1", "COWORKERS_MATTERMOST__URL": "http://mm"},
            None,
            "COWORKERS_MATTERMOST__TEAM",
        ),
    ],
)
def test_a_connector_is_on_only_when_enabled_with_its_settings(
    monkeypatch: pytest.MonkeyPatch,
    env: dict[str, str],
    enabled: set[str] | None,
    error: str | None,
) -> None:
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    if error is not None:
        with pytest.raises(connectors.ConnectorConfigError, match=error):
            connectors.load()
    else:
        assert set(connectors.load()) == enabled


def test_every_connectors_secrets_reach_the_redactor_enabled_or_not(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name, value in {
        "COWORKERS_REDMINE__ENABLED": "true",
        "COWORKERS_REDMINE__URL": "http://redmine",
        "COWORKERS_REDMINE__ADMIN_PASSWORD": "redmine-pw-1",
        "COWORKERS_MATTERMOST__ENABLED": "true",
        "COWORKERS_MATTERMOST__URL": "http://mm",
        "COWORKERS_MATTERMOST__TEAM": "t",
        "COWORKERS_MATTERMOST__ADMIN_PASSWORD": "mm-pw-2",
        "COWORKERS_GITEA__ADMIN_PASSWORD": "gitea-pw-3",  # off, but still in the environment
    }.items():
        monkeypatch.setenv(name, value)
    values = {v for v, _ in connectors.secret_values()}
    assert values == {"redmine-pw-1", "mm-pw-2", "gitea-pw-3"}


class _Store:
    """Credentials on file for every connector but Gitea, as before its setup has run."""

    async def get(self, _conn: Any, name: str, *, kind: str) -> str | None:
        return None if name.startswith("gitea") else f"token-for-{name}"


async def test_the_platform_builds_the_enabled_connectors_that_have_a_credential() -> None:
    enabled = {
        name: connectors.BY_NAME[name].settings(enabled=True, url=f"http://{name}")
        for name in ("redmine", "gitea")  # bookstack and mattermost are off
    }
    credentials = await connectors.ready(cast(Any, None), cast(Any, _Store()), enabled)
    servers = connectors.build_servers(enabled, credentials, {})
    assert sorted(servers) == ["redmine"]


def test_a_server_that_writes_as_the_bot_gets_its_own_bots_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The worker's and the evals' servers write as the agent's bot only with the bots'
    credentials the bootstrap kept for that tool (R15c); a tool that impersonates gets none."""
    got: dict[str, dict[str, Any]] = {}
    for name in ("redmine", "bookstack", "wikijs"):

        def build(*_args: Any, name: str = name, **kwargs: Any) -> str:
            got[name] = kwargs
            return name

        monkeypatch.setitem(
            connectors.BY_NAME, name, dataclasses.replace(connectors.BY_NAME[name], server=build)
        )
    enabled = {
        name: connectors.BY_NAME[name].settings(
            enabled=True, url=f"http://{name}", account_email="coworkers@corp.example"
        )
        for name in ("redmine", "bookstack", "wikijs")
    }
    writers = {"bookstack": {"help-bot": ("help-bot@corp.example", "bs-token")}}
    connectors.build_servers(enabled, dict.fromkeys(enabled, "token"), writers)
    assert got["bookstack"]["bot_credentials"] == writers["bookstack"]
    assert got["wikijs"]["bot_credentials"] == {}  # none kept there: its writes are refused
    assert "bot_credentials" not in got["redmine"]


async def test_setup_skips_the_disabled_and_goes_on_past_a_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ran: list[str] = []

    def ensure(name: str, error: Exception | None) -> Any:
        async def run(_setup: Any, _cfg: Any) -> None:
            ran.append(name)
            if error is not None:
                raise error

        return run

    errors: dict[str, Exception] = {
        "redmine": connectors.ConnectorSetupError("no admin"),
        "gitea": httpx.ConnectError("refused"),
    }
    monkeypatch.setattr(
        connectors,
        "CONNECTORS",
        tuple(
            # Bot accounts (D40) are tested on their own, with a database.
            dataclasses.replace(c, ensure=ensure(c.name, errors.get(c.name)), bots=None)
            for c in connectors.CONNECTORS
        ),
    )
    enabled = {
        name: connectors.BY_NAME[name].settings(enabled=True, url=f"http://{name}")
        for name in ("redmine", "gitea", "bookstack")  # mattermost is off
    }
    failed = await connectors.ensure_all(cast(Any, None), enabled)
    assert (ran, failed) == (["redmine", "gitea", "bookstack"], ["redmine", "gitea"])


def test_a_second_chat_connector_stops_the_start(monkeypatch: pytest.MonkeyPatch) -> None:
    """R10: at most one chat connector is on, so every message has one place to answer in."""
    mattermost = connectors.BY_NAME["mattermost"]

    class OtherSettings(mattermost.settings):
        model_config = SettingsConfigDict(env_prefix="COWORKERS_OTHERCHAT__")

    other = dataclasses.replace(mattermost, name="otherchat", settings=OtherSettings)
    monkeypatch.setattr(connectors, "CONNECTORS", (*connectors.CONNECTORS, other))
    monkeypatch.setattr(connectors, "BY_NAME", {**connectors.BY_NAME, "otherchat": other})
    for prefix in ("COWORKERS_MATTERMOST__", "COWORKERS_OTHERCHAT__"):
        for name, value in {"ENABLED": "true", "URL": "http://chat", "TEAM": "t"}.items():
            monkeypatch.setenv(prefix + name, value)
    with pytest.raises(connectors.ConnectorConfigError, match="mattermost and otherchat"):
        connectors.load()
    monkeypatch.setenv("COWORKERS_OTHERCHAT__ENABLED", "false")
    assert connectors.chat_connector(connectors.load()) is mattermost
