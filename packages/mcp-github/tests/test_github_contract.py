"""Contract tests against a GitHub test org (R19b, M36 layer check): what the server lets a
requester do is what GitHub lets them do (D4, D42), and writes are the bot's own (D40).

Written in R19a from GitHub's docs, never yet run: R19b sets up the org and fixes what they
find. The environment names (``scripts/test-layer mcp-github``):
- ``COWORKERS_TEST_GITHUB_ORG``: the test org; ``..._REPO``: a private repo in it, ``org/name``;
- ``..._APP`` and ``..._BOT_APP``: the platform's and a bot's app credentials, as JSON
  (``app_id``, ``private_key``, ``installation_id``), each app installed on the org;
- ``..._MEMBER``: a login with write on the repo; ``..._OUTSIDER``: an org member without it.

R19b: the permission canary still to add: for each repo and person, the server's answer equals
GitHub's own, asked with that person's own token (GitHub has no way to act as them).
"""

from __future__ import annotations

import os
import uuid
from typing import Any

import httpx
import pytest
from coworkers_mcp_github import build_server
from coworkers_mcp_github.auth import auth_for
from fastmcp import Client
from fastmcp.exceptions import ToolError

pytestmark = pytest.mark.github

BOT = "contract-bot"


def _env(name: str) -> str:
    return os.environ[f"COWORKERS_TEST_GITHUB_{name}"]


async def _call(tool: str, args: dict[str, Any], login: str) -> Any:
    server = build_server(
        os.environ.get("COWORKERS_TEST_GITHUB_URL", "https://api.github.com"),
        _env("APP"),
        org=_env("ORG"),
        bot_credentials={BOT: (BOT, _env("BOT_APP"))},
    )
    meta = {"act_as": login, "agent": "contract-test", "bot": BOT, "run_id": "t"}
    async with Client(server) as client:
        result = await client.call_tool(tool, args, meta=meta)
    content = result.structured_content or {}
    return content.get("result", content)


async def test_a_member_reads_the_private_repo_and_an_outsider_cant_tell_it_exists() -> None:
    repo = _env("REPO")
    listed = await _call("list_dir", {"repo": repo}, _env("MEMBER"))
    assert listed["audience"] == "restricted" and listed["entries"]
    errors = []
    for name in (repo, f"{_env('ORG')}/no-such-repo-{uuid.uuid4().hex[:8]}"):
        with pytest.raises(ToolError) as e:
            await _call("list_dir", {"repo": name}, _env("OUTSIDER"))
        errors.append(str(e.value).replace(name, "<repo>"))
    assert errors[0] == errors[1]  # refused and missing read the same (D4)


async def test_a_members_issue_is_the_bots_and_names_them() -> None:
    repo, member = _env("REPO"), _env("MEMBER")
    title = f"contract test {uuid.uuid4().hex[:8]}"
    made = await _call("create_issue", {"repo": repo, "title": title, "body": "R19b"}, member)
    try:
        url = os.environ.get("COWORKERS_TEST_GITHUB_URL", "https://api.github.com")
        async with httpx.AsyncClient(base_url=url, auth=auth_for(_env("APP"), url)) as github:
            issue = (await github.get(f"/repos/{repo}/issues/{made['number']}")).json()
        assert made["audience"] == "restricted"
        assert issue["user"]["login"].endswith("[bot]")
        assert f"(for {member} via the agent contract-test)" in issue["body"]
    finally:
        await _call("close_issue", {"repo": repo, "number": made["number"]}, member)


async def test_an_outsider_cant_write_through_the_bot() -> None:
    with pytest.raises(ToolError):
        await _call(
            "create_issue", {"repo": _env("REPO"), "title": "never", "body": "x"}, _env("OUTSIDER")
        )
