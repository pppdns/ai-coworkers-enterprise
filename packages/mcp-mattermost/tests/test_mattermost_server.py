"""The Mattermost server with Mattermost's HTTP stubbed: a search runs as the requester with a
token revoked after the call, even when the search fails; a thread in a channel the requester
isn't in is refused; a public channel is readable by its team's members (M11)."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from coworkers_mcp_mattermost import build_server
from fastmcp import Client
from fastmcp.exceptions import ToolError

LENA = {"act_as": "lena.rossi", "agent": "helpdesk", "run_id": "r1"}
POST = {"id": "p" * 26, "channel_id": "c1", "user_id": "u2", "message": "hi", "create_at": 1}


class Stub:
    def __init__(self, *, channel_type: str = "P", member: bool = True, search: int = 200) -> None:
        self.channel_type, self.member, self.search_status = channel_type, member, search
        self.requests: list[httpx.Request] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path.removeprefix("/api/v4")
        routes: dict[str, Any] = {
            "/users/username/lena.rossi": {"id": "u1", "username": "lena.rossi"},
            "/users/u1/teams": [{"id": "t1"}],
            "/users/u1/tokens": {"id": "tok1", "token": "lena-token"},
            "/users/tokens/revoke": {},
            "/channels/c1": {"id": "c1", "type": self.channel_type, "team_id": "t1", "name": "ch"},
            "/teams/t1": {"name": "foo"},
            "/users/u2": {"username": "ada.tanaka"},
            f"/posts/{'p' * 26}/thread": {"order": [POST["id"]], "posts": {POST["id"]: POST}},
        }
        if path == "/teams/t1/posts/search":
            return httpx.Response(
                self.search_status, json={"order": [POST["id"]], "posts": {POST["id"]: POST}}
            )
        if path == "/channels/c1/members/u1":
            return httpx.Response(200 if self.member else 404, json={})
        if path == "/teams/t1/members/u1":
            return httpx.Response(200, json={})
        if path in routes:
            return httpx.Response(200, json=routes[path])
        return httpx.Response(404, json={})


async def _call(
    stub: Stub, tool: str, args: dict[str, Any], meta: dict | None = LENA, team: str | None = None
) -> Any:
    server = build_server(
        "http://mm", "admin-token", team=team, transport=httpx.MockTransport(stub.handle)
    )
    async with Client(server) as client:
        result = await client.call_tool(tool, args, meta=meta)
    return result.structured_content


@pytest.mark.parametrize("status", [200, 500])
async def test_a_search_runs_as_the_requester_and_its_token_is_always_revoked(status: int) -> None:
    stub = Stub(search=status)
    if status == 200:
        found = await _call(stub, "search_posts", {"terms": "hi"})
        assert found["result"][0]["url"] == "http://mm/foo/pl/" + "p" * 26
    else:
        with pytest.raises(ToolError):
            await _call(stub, "search_posts", {"terms": "hi"})
    paths = [r.url.path for r in stub.requests]
    at = next(i for i, p in enumerate(paths) if p.endswith("/posts/search"))
    assert stub.requests[at].headers["Authorization"] == "Bearer lena-token"
    assert any(p.endswith("/users/tokens/revoke") for p in paths[at:])


@pytest.mark.parametrize(
    ("channel_type", "member", "readable", "audience"),
    [("P", True, True, "restricted"), ("P", False, False, None), ("O", False, True, "public")],
)
async def test_a_thread_is_read_only_where_the_requester_could_read_it(
    channel_type: str, member: bool, readable: bool, audience: str | None
) -> None:
    stub = Stub(channel_type=channel_type, member=member)
    if not readable:
        with pytest.raises(ToolError, match="can't see it"):
            await _call(stub, "get_thread", {"post": "p" * 26})
        return
    got = await _call(stub, "get_thread", {"post": "http://mm/foo/pl/" + "p" * 26})
    assert (got["audience"], got["posts"][0]["author"]) == (audience, "ada.tanaka")


async def test_a_call_without_a_requester_is_refused() -> None:
    stub = Stub()
    with pytest.raises(ToolError, match="only acts for a named requester"):
        await _call(stub, "get_user", {"login": "ada.tanaka"}, meta={"agent": "x"})
    assert stub.requests == []


@pytest.mark.parametrize(
    ("server_team", "args", "asked"),
    [
        ("acme", {"channel": "ch"}, "/teams/name/acme/channels/name/ch"),  # the server's team
        ("acme", {"channel": "ch", "team": "other"}, "/teams/name/other/channels/name/ch"),
        (None, {"channel": "ch"}, None),  # no team anywhere: refused before any call
    ],
)
async def test_channel_members_uses_the_named_team_or_the_servers(
    server_team: str | None, args: dict[str, Any], asked: str | None
) -> None:
    stub = Stub()
    if asked is None:
        with pytest.raises(ToolError, match="name the Mattermost team"):
            await _call(stub, "channel_members", args, team=server_team)
        assert stub.requests == []
        return
    with pytest.raises(ToolError):  # the stub has no such channel; only the path matters
        await _call(stub, "channel_members", args, team=server_team)
    assert asked in [r.url.path.removeprefix("/api/v4") for r in stub.requests]
