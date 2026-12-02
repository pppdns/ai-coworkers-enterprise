"""Bots' own accounts (D40) against the development seed's tools (scripts/test-layer identity):
the bootstrap's adapters make a throwaway bot in one team's groups, and a run nobody asked for
then reads what that team can, nothing else, and writes nowhere outside it.

The bot, ``platform-test-bot``, is put in eng-billing's groups and left disabled with no
groups afterwards (deleted in BookStack); the seed doesn't count it as a difference (``scripts/seed
verify``). No ticket, comment or issue is written: every write here is one the servers refuse
before it reaches the tool."""

from __future__ import annotations

import os
import re
import uuid
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
import pytest_asyncio
from pydantic_ai import Agent
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from coworkers_platform import connectors
from coworkers_platform.connectors.accounts import ToolAccounts
from coworkers_platform.connectors.base import BotTool
from coworkers_platform.identity import Principal
from coworkers_platform.tool_gateway import ToolGateway

pytestmark = pytest.mark.identity

BOT = "platform-test-bot"
# eng-billing's groups: its Redmine group and Gitea team, and BookStack's everyone role with the
# close checklist's audience (finance's, as a stand-in for a level granted by a group).
GROUPS = {
    "redmine": ["eng-billing"],
    "gitea": ["meterwise/eng-billing"],
    "bookstack": ["Editor", "audience-page-close-checklist"],
}


def _env(name: str) -> str:
    return os.environ[f"COWORKERS_TEST_{name}"]


def _settings() -> dict[str, connectors.ConnectorSettings]:
    urls = {n: _env(f"{n.upper()}_URL") for n in GROUPS}
    return {
        name: connectors.BY_NAME[name].settings(
            enabled=True,
            url=url,
            account_email="coworkers@meterwise.example",
            bot_groups={BOT: GROUPS[name]},
        )
        for name, url in urls.items()
    }


def _credentials() -> dict[str, str]:
    return {
        "redmine": _env("REDMINE_API_KEY"),
        "gitea": _env("GITEA_TOKEN"),
        "bookstack": _env("BOOKSTACK_TOKEN"),
    }


def _client(name: str) -> httpx.AsyncClient:
    c = connectors.BY_NAME[name]
    return httpx.AsyncClient(
        base_url=_settings()[name].base_url, headers=c.headers(_credentials()[name]), timeout=30
    )


def _bots(name: str, client: httpx.AsyncClient) -> BotTool:
    make = connectors.BY_NAME[name].bots
    assert make is not None
    return make(client)


@pytest_asyncio.fixture
async def accounts() -> AsyncIterator[ToolAccounts]:
    """The bot made in each tool, as the bootstrap's sync makes it; disabled afterwards."""
    made = []
    for name, cfg in _settings().items():
        async with _client(name) as client:
            tool = _bots(name, client)
            email = cfg.bot_email(BOT)
            assert email is not None
            found = await tool.find(BOT, email) or await tool.create(
                BOT, email, BOT, set(GROUPS[name])
            )
            await tool.set_active(found, True)
            await tool.set_groups(found, set(GROUPS[name]))
            assert await tool.groups(found) == set(GROUPS[name])  # exactly what was asked
            made.append((name, found))

    async def ids(connector: str) -> dict[str, str]:  # as the bootstrap records them
        return {BOT: dict(made)[connector].id} if connector in dict(made) else {}

    found_accounts = connectors.accounts(_settings(), _credentials(), made=ids)
    yield found_accounts
    await found_accounts.aclose()
    for name, found in made:
        async with _client(name) as client:
            tool = _bots(name, client)
            await tool.set_groups(found, set())
            await tool.set_active(found, False)


async def _call(accounts: ToolAccounts, tool: str, args: dict[str, Any]) -> str:
    """One tool call in a run nobody asked for, through the gateway and the real server."""
    server = tool.split(".", 1)[0]
    servers = connectors.build_servers(
        _settings(), _credentials(), {}
    )  # it writes in Redmine and Gitea only
    gateway = ToolGateway({server: servers[server]}, accounts)
    seen: list[str] = []

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if not any(isinstance(m, ModelResponse) for m in messages):
            return ModelResponse(parts=[ToolCallPart(tool.replace(".", "_"), args)])
        seen.extend(
            str(p.content) for m in messages for p in m.parts if isinstance(p, ToolReturnPart)
        )
        return ModelResponse(parts=[TextPart("done")])

    principal = Principal(None, "standup-bot", "eng-billing")
    toolsets = gateway.toolsets([tool], principal=principal, run_id=uuid.uuid4(), bot=BOT)
    await Agent(FunctionModel(respond), toolsets=toolsets).run("go")
    return "\n".join(seen)


def _refused(text: str) -> bool:
    return any(m in text for m in ("wasn't found", "can't see", "isn't a member", "can't push"))


async def test_a_bot_reads_its_teams_places_and_nothing_else(accounts: ToolAccounts) -> None:
    billing = await _call(
        accounts, "redmine.search_issues", {"query": "invoice", "project": "billing"}
    )
    assert "'id':" in billing and not _refused(billing), billing  # its group's project
    people = await _call(accounts, "redmine.search_issues", {"query": "leave", "project": "people"})
    assert _refused(people), people  # a restricted project of another team

    infra = await _call(accounts, "gitea.list_pull_requests", {"repo": "meterwise/infra"})
    assert _refused(infra), infra  # a private repo of another team
    ledger = await _call(accounts, "gitea.list_dir", {"repo": "meterwise/ledger", "path": ""})
    assert "README" in ledger, ledger

    close = await _call(accounts, "bookstack.search", {"query": "Month-end close checklist"})
    assert "Month-end close checklist" in close, close  # the role it was given
    stipend = await _call(accounts, "bookstack.search", {"query": "relocation stipend"})
    assert "Relocation" not in stipend, stipend  # People Ops Confidential: not its role


async def test_a_bot_writes_nowhere_outside_its_team(accounts: ToolAccounts) -> None:
    found = await _call(accounts, "redmine.search_issues", {"query": "printer", "project": "it"})
    ticket = int(re.findall(r"'id': (\d+)", found)[0])  # a public project's ticket
    comment = await _call(accounts, "redmine.add_comment", {"issue_id": ticket, "text": "x"})
    assert "isn't a member" in comment, comment  # Redmine itself would have let it
    filed = await _call(
        accounts,
        "redmine.create_issue",
        {"project": "it", "subject": "x", "description": "x"},
    )
    assert "isn't a member" in filed, filed

    pr = await _call(
        accounts, "gitea.comment", {"repo": "meterwise/ingest-api", "number": 1, "text": "x"}
    )
    assert "can't push" in pr, pr  # readable by every org account, but not its team's


async def test_a_bot_may_write_in_its_teams_places(accounts: ToolAccounts) -> None:
    """What the servers' write checks read, asked as the bot itself, so nothing is written:
    Redmine lists the project its group is in among its memberships, and Gitea lets it push
    to its team's repo. Otherwise every write of a run nobody asked for would be refused."""
    async with _client("redmine") as redmine:
        me = await redmine.get(
            "/users/current.json",
            params={"include": "memberships"},
            headers={"X-Redmine-Switch-User": BOT},
        )
        billing = await redmine.get("/projects/billing.json")
    projects = {m["project"]["id"] for m in me.raise_for_status().json()["user"]["memberships"]}
    assert billing.raise_for_status().json()["project"]["id"] in projects, projects

    async with _client("gitea") as gitea:
        repo = await gitea.get("/api/v1/repos/meterwise/rating-engine", headers={"Sudo": BOT})
    assert repo.raise_for_status().json()["permissions"]["push"], repo.json()["permissions"]
