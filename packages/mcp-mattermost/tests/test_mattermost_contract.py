"""Contract tests against the seeded Mattermost (M36 layer check): reads reach only what the
requester could read themselves (M11, D4). The tests make a private and a public channel of
their own, post in them as ``tobias.brandt``, and archive both after; ``julia.becker`` is in the
team but not in the private channel. Both are the development seed's people
(``dev/seed/people.yaml``), who sign in with its user password."""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from coworkers_mcp_mattermost import build_server
from fastmcp import Client
from fastmcp.exceptions import ToolError

pytestmark = pytest.mark.mm_reads

URL = os.environ.get("COWORKERS_TEST_MM_URL", "")
API = URL + "/api/v4"
TEAM = "meterwise"  # the seed's Mattermost team
MEMBER, MEMBER_NAME, OUTSIDER = "tobias.brandt", "Tobias Brandt", "julia.becker"
PASSWORD = "Seed-User-2026!"  # the seed's people's (packages/devseed, stack.py)


def _sign_in(login: str, password: str) -> httpx.Client:
    resp = httpx.post(
        f"{API}/users/login", json={"login_id": login, "password": password}, timeout=20
    )
    resp.raise_for_status()
    return httpx.Client(
        base_url=API, headers={"Authorization": f"Bearer {resp.headers['Token']}"}, timeout=20
    )


@pytest.fixture(scope="module")
def world() -> Iterator[dict[str, Any]]:
    admin = httpx.Client(
        base_url=API,
        headers={"Authorization": f"Bearer {os.environ['COWORKERS_TEST_MM_ADMIN_TOKEN']}"},
        timeout=20,
    )
    member = _sign_in(MEMBER, PASSWORD)
    team = admin.get(f"/teams/name/{TEAM}").json()["id"]
    member_id = admin.get(f"/users/username/{MEMBER}").json()["id"]
    token = uuid.uuid4().hex[:10]
    channels, posts = {}, {}
    for kind in ("P", "O"):
        made = admin.post(
            "/channels",
            json={
                "team_id": team,
                "name": f"mcp-{kind.lower()}-{token}",
                "display_name": f"mcp {kind} {token}",
                "type": kind,
            },
        )
        made.raise_for_status()
        channels[kind] = made.json()["id"]
        admin.post(
            f"/channels/{channels[kind]}/members", json={"user_id": member_id}
        ).raise_for_status()
        post = member.post(
            "/posts", json={"channel_id": channels[kind], "message": f"canary{kind}{token} hello"}
        )
        post.raise_for_status()
        posts[kind] = post.json()["id"]
    try:
        yield {"token": token, "posts": posts}
    finally:
        for channel in channels.values():
            admin.delete(f"/channels/{channel}")


def _as(login: str) -> dict[str, Any]:
    return {"act_as": login, "agent": "contract-test", "run_id": "t"}


async def _call(tool: str, args: dict[str, Any], login: str) -> Any:
    server = build_server(URL, os.environ["COWORKERS_TEST_MM_ADMIN_TOKEN"], team=TEAM)
    async with Client(server) as client:
        result = await client.call_tool(tool, args, meta=_as(login))
    content = result.structured_content or {}
    return content.get("result", content)


async def test_a_private_channel_is_read_only_by_its_members(world: dict[str, Any]) -> None:
    secret = f"canaryP{world['token']}"
    found = await _call("search_posts", {"terms": secret}, MEMBER)
    assert [p["audience"] for p in found if secret in p["text"]] == ["restricted"]
    assert not [
        p for p in await _call("search_posts", {"terms": secret}, OUTSIDER) if secret in p["text"]
    ]

    thread = await _call("get_thread", {"post": world["posts"]["P"]}, MEMBER)
    assert thread["posts"][0]["author"] == MEMBER
    with pytest.raises(ToolError, match="can't see it"):
        await _call("get_thread", {"post": world["posts"]["P"]}, OUTSIDER)


async def test_a_public_channel_is_read_by_anyone_in_its_team(world: dict[str, Any]) -> None:
    thread = await _call("get_thread", {"post": world["posts"]["O"]}, OUTSIDER)
    assert thread["audience"] == "public"
    members = await _call("channel_members", {"channel": f"mcp-o-{world['token']}"}, OUTSIDER)
    assert MEMBER in [m["login"] for m in members["members"]]
    with pytest.raises(ToolError, match="can't see it"):
        await _call("channel_members", {"channel": f"mcp-p-{world['token']}"}, OUTSIDER)


async def test_a_person_and_an_unknown_requester() -> None:
    person = await _call("get_user", {"login": MEMBER}, OUTSIDER)
    assert person["name"] == MEMBER_NAME and person["title"]
    with pytest.raises(ToolError, match="no Mattermost account"):
        await _call("get_user", {"login": MEMBER}, "no.such.person")
