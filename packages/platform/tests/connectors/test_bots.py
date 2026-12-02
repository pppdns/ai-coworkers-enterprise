"""Bots' own accounts (D40): the bootstrap makes each one ``BOT_GROUPS`` names and keeps it to
exactly those groups, changes nothing on a second start, disables one dropped from the setting,
and never takes over an account it didn't make."""

from __future__ import annotations

from dataclasses import dataclass, field, replace

import psycopg
import pytest

from coworkers_platform.connectors import bots
from coworkers_platform.connectors.base import ConnectorSetupError, Found
from coworkers_platform.connectors.redmine import RedmineSettings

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
