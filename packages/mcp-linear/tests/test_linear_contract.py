"""Contract tests against a Linear test workspace (R19b, M36 layer check): what the server lets
a requester do is what Linear lets them do (D4, D42), and writes are the bot's own (D40).

Written in R19a from Linear's schema and docs, never yet run: R19b sets up the workspace and
fixes what they find. The environment names (``scripts/test-layer mcp-linear``):
- ``COWORKERS_TEST_LINEAR_APP`` and ``..._BOT_APP``: the platform's and a bot's OAuth apps, as
  JSON (``client_id``, ``client_secret``), each with client credentials on and access to the
  team;
- ``..._TEAM``: a private team's key; ``..._MEMBER``: the email of a member of it;
  ``..._OUTSIDER``: the email of a workspace member who isn't.

R19b: the permission canary still to add: for each team and person, the server's answer equals
Linear's own, asked with that person's own API key (Linear has no way to act as them).
"""

from __future__ import annotations

import os
from typing import Any

import httpx
import pytest
from coworkers_mcp_linear import build_server
from coworkers_mcp_linear.auth import READ, auth_for
from fastmcp import Client
from fastmcp.exceptions import ToolError

pytestmark = pytest.mark.linear

BOT = "contract-bot"
URL = os.environ.get("COWORKERS_TEST_LINEAR_URL", "https://api.linear.app")


def _env(name: str) -> str:
    return os.environ[f"COWORKERS_TEST_LINEAR_{name}"]


async def _call(tool: str, args: dict[str, Any], email: str) -> Any:
    server = build_server(URL, _env("APP"), bot_credentials={BOT: (BOT, _env("BOT_APP"))})
    meta = {"act_as": email, "agent": "contract-test", "bot": BOT, "run_id": "t"}
    async with Client(server) as client:
        result = await client.call_tool(tool, args, meta=meta)
    content = result.structured_content or {}
    return content.get("result", content)


async def test_a_members_issue_is_the_bots_and_an_outsider_cant_tell_it_exists() -> None:
    team, member = _env("TEAM"), _env("MEMBER")
    args = {"project": team, "subject": "contract test", "description": "R19b"}
    made = await _call("create_issue", args, member)
    try:
        assert made["audience"] == "restricted"
        got = await _call("get_issue", {"issue_id": made["id"]}, member)
        assert (
            "(for " in got["description"] and "via the agent contract-test)" in got["description"]
        )
        async with httpx.AsyncClient(base_url=URL, auth=auth_for(_env("APP"), URL, READ)) as api:
            query = "query($id: String!) { issue(id: $id) { creator { app } botActor { name } } }"
            answer = await api.post(
                "/graphql", json={"query": query, "variables": {"id": made["id"]}}
            )
        issue = answer.json()["data"]["issue"]
        assert (issue["creator"] or {}).get("app") or issue["botActor"]  # the bot's, not theirs
        errors = []
        for issue_id in (made["id"], f"{team}-999999"):
            with pytest.raises(ToolError) as e:
                await _call("get_issue", {"issue_id": issue_id}, _env("OUTSIDER"))
            errors.append(str(e.value).replace(issue_id, "<issue>"))
        assert errors[0] == errors[1]  # refused and missing read the same (D4)
    finally:
        await _call("close_issue", {"issue_id": made["id"]}, member)


async def test_an_outsider_cant_write_through_the_bot() -> None:
    args = {"project": _env("TEAM"), "subject": "never", "description": "x"}
    with pytest.raises(ToolError):
        await _call("create_issue", args, _env("OUTSIDER"))
