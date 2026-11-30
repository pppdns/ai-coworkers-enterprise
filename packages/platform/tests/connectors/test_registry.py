"""The connector registry (R4): a connector is on only when its settings say so, an enabled one
without its required settings stops the start naming them, its secrets reach the redactor, and
the platform starts without a disabled connector or one with no credential yet."""

from __future__ import annotations

import os
from typing import Any, cast

import pytest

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


def test_every_enabled_connectors_secrets_reach_the_redactor(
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
    }.items():
        monkeypatch.setenv(name, value)
    values = {v for v, _ in connectors.secret_values(connectors.load())}
    assert values == {"redmine-pw-1", "mm-pw-2"}


class _Store:
    """Credentials on file for every connector but Gitea, as before its setup has run."""

    async def get(self, _conn: Any, name: str, *, kind: str) -> str | None:
        return None if name.startswith("gitea") else f"token-for-{name}"


async def test_the_platform_builds_the_enabled_connectors_that_have_a_credential() -> None:
    enabled = {
        name: connectors.BY_NAME[name].settings(enabled=True, url=f"http://{name}")
        for name in ("redmine", "gitea")  # bookstack and mattermost are off
    }
    servers = await connectors.build_servers(cast(Any, None), cast(Any, _Store()), enabled)
    assert sorted(servers) == ["redmine"]
