"""R11 against the development seed's tools (scripts/test-layer identity): a person's account in
each tool, found as runs find it (D38), their teams from Redmine's groups (D33), and calls made
through the real MCP servers as their own account in each tool.

diego.alvarez has other logins in Gitea (found by his email) and Redmine (its email differs
too, so only the override finds it); everyone else has one login everywhere, and julia.becker
has no Gitea account (dev/seed/people.yaml)."""

from __future__ import annotations

import os
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
import pytest_asyncio
from pydantic_ai import Agent
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from coworkers_devseed import structure
from coworkers_platform import connectors
from coworkers_platform.connectors.accounts import ToolAccounts
from coworkers_platform.connectors.redmine import RedmineDirectory
from coworkers_platform.identity import Principal
from coworkers_platform.tool_gateway import ToolGateway

pytestmark = pytest.mark.identity

SEED = structure.load(Path(__file__).parents[4] / "dev" / "seed")
DIEGO, JULIA, TOBIAS = "diego.alvarez", "julia.becker", "tobias.brandt"


def _env(name: str) -> str:
    return os.environ[f"COWORKERS_TEST_{name}"]


def _overrides() -> dict[str, str]:
    """The seed's people whose Redmine email isn't their chat one, as docker-compose.yml sets."""
    return {p.login: p.login_in("tickets") for p in SEED.people if p.email_in("tickets") != p.email}


def _settings(*, overrides: bool = True) -> dict[str, connectors.ConnectorSettings]:
    urls = {n: _env(f"{n.upper()}_URL") for n in ("redmine", "gitea", "bookstack")}
    urls["mattermost"] = _env("MM_URL")
    return {
        name: connectors.BY_NAME[name].settings(
            enabled=True,
            url=url,
            team=SEED.org,
            accounts=_overrides() if name == "redmine" and overrides else {},
        )
        for name, url in urls.items()
    }


def _credentials() -> dict[str, str]:
    return {
        "redmine": _env("REDMINE_API_KEY"),
        "gitea": _env("GITEA_TOKEN"),
        "bookstack": _env("BOOKSTACK_TOKEN"),
        "mattermost": _env("MM_ADMIN_TOKEN"),
    }


@pytest_asyncio.fixture
async def accounts() -> AsyncIterator[ToolAccounts]:
    found = connectors.accounts(_settings(), _credentials())
    yield found
    await found.aclose()


@pytest.mark.parametrize(
    ("login", "connector", "account"),
    [
        (DIEGO, "mattermost", DIEGO),  # the chat login is the person's own
        (DIEGO, "gitea", "dalvarez"),  # found by his email
        (DIEGO, "redmine", "diego"),  # its email differs: found by the override
        (DIEGO, "bookstack", f"{DIEGO}@{SEED.domain}"),
        (TOBIAS, "gitea", TOBIAS),
        (TOBIAS, "redmine", TOBIAS),
        (JULIA, "gitea", None),  # no git account
        ("nobody.here", "redmine", None),
    ],
)
async def test_a_persons_account_in_each_seeded_tool(
    accounts: ToolAccounts, login: str, connector: str, account: str | None
) -> None:
    assert await accounts.account(connector, login) == account


async def test_without_the_override_his_redmine_account_isnt_found_or_guessed() -> None:
    found = connectors.accounts(_settings(overrides=False), _credentials())
    try:
        assert await found.account("redmine", DIEGO) is None
    finally:
        await found.aclose()


@pytest.mark.parametrize(
    ("login", "teams"),
    [
        (DIEGO, {"eng-billing"}),
        (JULIA, {"sales"}),
        (TOBIAS, {"eng-ingest"}),
        ("nobody.here", set()),
    ],
)
async def test_teams_come_from_redmines_groups(
    accounts: ToolAccounts, login: str, teams: set[str]
) -> None:
    client = httpx.AsyncClient(
        base_url=_env("REDMINE_URL"), headers={"X-Redmine-API-Key": _env("REDMINE_API_KEY")}
    )
    async with client:
        assert await RedmineDirectory(client, accounts).teams_of(login) == teams


def _admin(path: str, **params: Any) -> Any:
    resp = httpx.get(
        _env("REDMINE_URL") + path,
        params=params,
        headers={"X-Redmine-API-Key": _env("REDMINE_API_KEY")},
    )
    return resp.raise_for_status().json()


def _tickets() -> tuple[int, int]:
    """One ticket diego filed (as Redmine's ``diego``), and one in the restricted security
    project, which he isn't in and its own people (rohan.patel) are."""
    [me] = [u for u in _admin("/users.json", name="diego")["users"] if u["login"] == "diego"]
    mine = _admin("/issues.json", author_id=me["id"], status_id="*", limit=1)["issues"][0]["id"]
    restricted = _admin("/issues.json", project_id="security", status_id="*", limit=1)
    return mine, restricted["issues"][0]["id"]


async def _call(accounts: ToolAccounts, login: str, tool: str, args: dict[str, Any]) -> str:
    """One tool call through the gateway and the real server, as ``login``; what came back."""
    server = tool.split(".", 1)[0]
    enabled, credentials = _settings(), _credentials()
    gateway = ToolGateway(
        {server: connectors.build_servers(enabled, credentials, {})[server]}, accounts
    )
    seen: list[str] = []

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if not any(isinstance(m, ModelResponse) for m in messages):
            return ModelResponse(parts=[ToolCallPart(tool.replace(".", "_"), args)])
        seen.extend(
            str(p.content) for m in messages for p in m.parts if isinstance(p, ToolReturnPart)
        )
        return ModelResponse(parts=[TextPart("done")])

    principal = Principal(login, "identity-test", "eng-billing")
    toolsets = gateway.toolsets([tool], principal=principal, run_id=uuid.uuid4())
    await Agent(FunctionModel(respond), toolsets=toolsets).run("go")
    return "\n".join(seen)


async def test_calls_go_through_as_his_own_account_in_each_tool(accounts: ToolAccounts) -> None:
    mine, restricted = _tickets()
    got = await _call(accounts, DIEGO, "redmine.get_issue", {"issue_id": mine})
    assert "Diego Alvarez" in got and "error" not in got.lower(), got  # switched to "diego"
    refused = await _call(accounts, DIEGO, "redmine.get_issue", {"issue_id": restricted})
    assert "wasn't found" in refused or "can't see" in refused, refused  # as him, not as admin
    member = await _call(accounts, "rohan.patel", "redmine.get_issue", {"issue_id": restricted})
    assert f"{restricted}" in member and "wasn't found" not in member, member

    repos = await _call(accounts, DIEGO, "gitea.search_repos", {"query": "ledger"})
    assert "ledger" in repos and "no account" not in repos, repos  # Sudo as dalvarez
    none = await _call(accounts, JULIA, "gitea.search_repos", {"query": "ledger"})
    assert "has no account in gitea" in none, none
