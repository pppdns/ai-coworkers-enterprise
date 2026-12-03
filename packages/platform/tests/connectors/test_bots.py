"""Bots' own accounts (D40): the bootstrap makes each one ``BOT_GROUPS`` names and keeps it to
exactly those groups, changes nothing on a second start, disables one dropped from the setting,
and never takes over an account it didn't make."""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import Any, ClassVar

import psycopg
import pytest
from pydantic import SecretStr

from coworkers_platform import connectors
from coworkers_platform.connectors import bots
from coworkers_platform.connectors.base import ConnectorSetupError, Found, HostedSettings
from coworkers_platform.connectors.redmine import RedmineSettings
from coworkers_platform.secrets import SecretsStore

pytestmark = pytest.mark.db


@dataclass
class FakeTool:
    """A tool's accounts (login → found) and their groups; ``it`` and ``billing`` exist."""

    accounts: dict[str, Found] = field(default_factory=dict)
    member: dict[str, set[str]] = field(default_factory=dict)
    writes: list[str] = field(default_factory=list)

    async def find(self, login: str, email: str) -> Found | None:
        return self.accounts.get(login)

    async def create(self, login: str, email: str, name: str, groups: set[str]) -> Found:
        self.writes.append(f"create {login}")
        self.accounts[login] = Found(login, email, True)
        self.member[login] = set()
        await self.set_groups(self.accounts[login], groups)
        return self.accounts[login]

    async def groups(self, account: Found) -> set[str]:
        return set(self.member.get(account.id, set()))

    async def set_groups(self, account: Found, groups: set[str]) -> None:
        bots.group_ids(groups, {"it": "1", "billing": "2"}, "fake")
        self.writes.append(f"groups {account.id} {sorted(groups)}")
        self.member[account.id] = set(groups)

    async def set_active(self, account: Found, active: bool) -> None:
        self.writes.append(f"active {account.id} {active}")
        self.accounts[account.id] = replace(account, active=active)


def _cfg(groups: dict[str, list[str]]) -> RedmineSettings:
    return RedmineSettings(
        url="http://x", account_email="coworkers@corp.example", bot_groups=groups
    )


async def test_a_bot_is_made_kept_and_dropped(db_url: str) -> None:
    tool = FakeTool()
    async with await psycopg.AsyncConnection.connect(db_url, autocommit=True) as conn:
        assert await bots.sync(tool, _cfg({"standup-it": ["it"]}), "redmine", conn)
        assert tool.accounts["standup-it"].email == "standup-it@corp.example"
        assert tool.member["standup-it"] == {"it"}
        before = list(tool.writes)
        assert await bots.sync(tool, _cfg({"standup-it": ["it"]}), "redmine", conn) == []
        assert tool.writes == before  # a second start changes nothing

        await bots.sync(tool, _cfg({"standup-it": ["billing"]}), "redmine", conn)
        assert tool.member["standup-it"] == {"billing"}  # exactly the setting's groups

        await bots.sync(tool, _cfg({}), "redmine", conn)  # dropped from the setting
        assert (tool.member["standup-it"], tool.accounts["standup-it"].active) == (set(), False)
        before = list(tool.writes)
        assert await bots.sync(tool, _cfg({}), "redmine", conn) == []
        assert tool.writes == before

        await bots.sync(tool, _cfg({"standup-it": ["it"]}), "redmine", conn)  # back again
        assert (tool.member["standup-it"], tool.accounts["standup-it"].active) == ({"it"}, True)

        # Removed in the tool, and the login taken by someone else: never the bot's.
        tool.accounts["standup-it"] = Found("other", "standup-it@corp.example", True)
        with pytest.raises(ConnectorSetupError, match="didn't make"):
            await bots.sync(tool, _cfg({"standup-it": ["it"]}), "redmine", conn)
        before = list(tool.writes)
        await bots.sync(tool, _cfg({}), "redmine", conn)  # nor disabled as the bot's
        assert tool.writes == before


@pytest.mark.parametrize(
    "email",
    [
        "someone@corp.example",  # a person's
        "standup-it@corp.example",  # the bot's email, but someone else made it and can sign in
    ],
)
async def test_an_account_the_platform_didnt_make_is_left_alone(db_url: str, email: str) -> None:
    tool = FakeTool(accounts={"standup-it": Found("standup-it", email, True)})
    async with await psycopg.AsyncConnection.connect(db_url, autocommit=True) as conn:
        with pytest.raises(ConnectorSetupError, match="didn't make"):
            await bots.sync(tool, _cfg({"standup-it": ["it"]}), "redmine", conn)
        assert tool.writes == []


async def test_a_group_the_tool_doesnt_have_is_an_error(db_url: str) -> None:
    async with await psycopg.AsyncConnection.connect(db_url, autocommit=True) as conn:
        with pytest.raises(ConnectorSetupError, match="no group sales"):
            await bots.sync(FakeTool(), _cfg({"standup-it": ["sales"]}), "redmine", conn)


@dataclass
class FakeWriter(FakeTool):
    """A tool whose server writes as the bot (R15c): credentials it still takes, and bots it
    won't give one, as BookStack without API access."""

    kind: ClassVar[str] = "api_key"
    works: set[str] = field(default_factory=set)
    refuses: set[str] = field(default_factory=set)
    made: int = 0

    async def credential(self, account: Found, have: str | None, cfg: object) -> str:
        if have in self.works:
            return have
        if account.id in self.refuses:
            raise ConnectorSetupError(f"no API access for {account.id}")
        self.made += 1
        new = f"{account.id}-token-{self.made}"
        self.works.add(new)
        return new


async def test_a_writing_bots_credential_is_kept_while_it_works(db_url: str) -> None:
    tool = FakeWriter(refuses={"standup-it"})
    store = SecretsStore("ab" * 32)
    groups = {"help-bot": ["it"], "standup-it": ["it"]}
    name = bots.credential_name("bookstack", "help-bot")
    async with await psycopg.AsyncConnection.connect(db_url, autocommit=True) as conn:
        await bots.sync(tool, _cfg(groups), "bookstack", conn, store)
        first = await store.get(conn, name, kind="api_key")
        assert first == "help-bot-token-1"
        # A bot the tool won't give one is left without; the others go on (its writes refused).
        assert (
            await store.get(conn, bots.credential_name("bookstack", "standup-it"), kind="x") is None
        )
        assert await bots.sync(tool, _cfg(groups), "bookstack", conn, store) == []  # kept
        tool.works.clear()  # revoked in the tool
        assert await bots.sync(tool, _cfg(groups), "bookstack", conn, store) == [
            "help-bot: a new credential to write with"
        ]
        assert await store.get(conn, name, kind="api_key") == "help-bot-token-2"
        assert await bots.credentials(conn, store, "bookstack", _cfg(groups)) == {
            "help-bot": ("help-bot@corp.example", "help-bot-token-2")
        }
        # Removed in the tool and made again: a kept credential is never the new account's,
        # even where the tool can't tell (Wiki.js's password isn't tried at setup).
        del tool.accounts["help-bot"]
        await bots.sync(tool, _cfg(groups), "bookstack", conn, store)
        assert await store.get(conn, name, kind="api_key") == "help-bot-token-3"


async def test_the_workers_servers_write_with_their_own_bots_credentials(
    db_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The worker's servers (``ready_servers``) get the credentials the bootstrap kept, each
    writes-as-bot server its own tool's bots' (R15c); a tool that impersonates gets none."""
    got: dict[str, dict[str, Any]] = {}
    for name in ("redmine", "bookstack", "wikijs"):

        def build(*_args: Any, name: str = name, **kwargs: Any) -> str:
            got[name] = kwargs
            return name

        monkeypatch.setitem(
            connectors.BY_NAME, name, dataclasses.replace(connectors.BY_NAME[name], server=build)
        )
    groups = {"help-bot": ["Editor"]}
    enabled = {
        name: connectors.BY_NAME[name].settings(
            enabled=True, url=f"http://{name}", account_email="c@corp.example", bot_groups=groups
        )
        for name in ("redmine", "bookstack", "wikijs")
    }
    store = SecretsStore("ab" * 32)
    async with await psycopg.AsyncConnection.connect(db_url, autocommit=True) as conn:
        for name in enabled:
            await store.put(conn, connectors.BY_NAME[name].secret, f"{name}-key", kind="api_key")
        await store.put(conn, bots.credential_name("bookstack", "help-bot"), "bs", kind="api_key")
        _, servers = await connectors.ready_servers(conn, store, enabled)
    assert sorted(servers) == ["bookstack", "redmine", "wikijs"]
    assert got["bookstack"]["bot_credentials"] == {"help-bot": ("help-bot@corp.example", "bs")}
    assert got["wikijs"]["bot_credentials"] == {}  # none kept there: its writes are refused
    assert "bot_credentials" not in got["redmine"]


@dataclass
class FakeApps:
    """A hosted tool's bot apps (R19): each app's credential works unless it's refused."""

    kind: ClassVar[str] = "api_key"
    refuses: set[str] = field(default_factory=set)

    async def check(self, bot: str, given: Mapping[str, str], cfg: object) -> tuple[Found, str]:
        if given["app_id"] in self.refuses:
            raise ConnectorSetupError(f"the tool refused app {given['app_id']}")
        return Found(f"app-{given['app_id']}", None, True, f"{bot}[bot]"), json.dumps(given)


def _hosted(apps: dict[str, dict[str, str]]) -> HostedSettings:
    return HostedSettings(url="http://x", bot_apps=SecretStr(json.dumps(apps)))


async def test_a_bots_app_is_recorded_kept_and_forgotten(db_url: str) -> None:
    """The bootstrap checks each app ``BOT_APPS`` names and keeps its credential, grants it
    nothing, changes nothing on a second start, leaves an app the tool refuses as it was, and
    forgets one dropped from the setting; the worker's servers get the recorded apps."""
    apps, store = FakeApps(), SecretsStore("ab" * 32)
    one = {"help-bot": {"app_id": "1", "private_key": "k1"}}
    both = one | {"standup-it": {"app_id": "2", "private_key": "k2"}}
    async with await psycopg.AsyncConnection.connect(db_url, autocommit=True) as conn:
        changed = await bots.sync_apps(apps, _hosted(both), "github", conn, store)
        assert len(changed) == 4  # two apps recorded, two credentials kept
        assert await bots.made(conn, "github") == {"help-bot": "app-1", "standup-it": "app-2"}
        assert await bots.sync_apps(apps, _hosted(both), "github", conn, store) == []

        apps.refuses.add("2")  # its key revoked in the tool: left as it was
        assert await bots.sync_apps(apps, _hosted(both), "github", conn, store) == []

        await bots.sync_apps(apps, _hosted(one), "github", conn, store)  # dropped
        assert await bots.made(conn, "github") == {"help-bot": "app-1"}
        gone = bots.credential_name("github", "standup-it")
        assert await store.get(conn, gone, kind="api_key") is None
        assert await bots.credentials(conn, store, "github", _hosted(one), apps=True) == {
            "help-bot": ("help-bot", json.dumps(one["help-bot"]))
        }
