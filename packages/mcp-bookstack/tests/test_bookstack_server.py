"""The BookStack server with BookStack's HTTP stubbed. BookStack can't act as another user, so
the server applies BookStack's permission rules for the requester itself (M11): these tests pin
that rule down, and that nothing the requester may not see is returned or written."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from coworkers_mcp_bookstack import build_server
from fastmcp import Client
from fastmcp.exceptions import ToolError

# The platform sends the person's BookStack email as act_as, and their own login (D38).
ALICE = {
    "act_as": "Alice@Example.com",
    "requester": "alice",
    "agent": "help-bot",
    "bot": "help-bot",
    "run_id": "r1",
}
BOTS = {"help-bot": ("help-bot@example.com", "bot:token")}  # the token each bot writes with
EDITOR, PEOPLE = 2, 5
OPEN = {"inheriting": True}


def _perms(roles: dict[int, dict[str, bool]] | None = None, fallback: dict | None = None) -> dict:
    return {
        "role_permissions": [{"role_id": r} | p for r, p in (roles or {}).items()],
        "fallback_permissions": fallback or OPEN,
    }


class StubBookStack:
    def __init__(
        self,
        *,
        roles: list[int],
        perms: dict[tuple[str, int], dict] | None = None,
        system: dict[int, list[str]] | None = None,
        page: dict | None = None,
    ) -> None:
        self.user_roles = roles
        self.perms = perms or {}
        self.system = system or {EDITOR: ["page-view-all", "page-update-own"], PEOPLE: []}
        self.page = page or {
            "id": 7,
            "book_id": 1,
            "chapter_id": 3,
            "slug": "p",
            "book_slug": "b",
            "owned_by": 99,
        }
        self.writes: list[httpx.Request] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/api")
        if request.method != "GET":
            self.writes.append(request)
            return httpx.Response(200, json=self.page)
        if path == "/users":
            return httpx.Response(200, json={"data": [{"id": 917, "email": "alice@example.com"}]})
        if path == "/users/917":
            return httpx.Response(
                200, json={"id": 917, "roles": [{"id": r} for r in self.user_roles]}
            )
        if path == "/roles":
            return httpx.Response(200, json={"data": [{"id": EDITOR, "display_name": "Editor"}]})
        if path.startswith("/roles/"):
            return httpx.Response(200, json={"permissions": self.system[int(path.split("/")[-1])]})
        if path.startswith("/content-permissions/"):
            _, _, kind, eid = path.split("/")
            return httpx.Response(200, json=self.perms.get((kind, int(eid)), _perms()))
        if path == "/pages/7/export/plaintext":
            return httpx.Response(
                200, text="Reinstall the client.", headers={"content-type": "text/plain"}
            )
        if path == "/pages/7":
            return httpx.Response(200, json=self.page)
        if path == "/search":
            return httpx.Response(200, json={"data": [{"type": "page", "id": 7}]})
        return httpx.Response(404)


def _server(stub: StubBookStack, bot_credentials: dict = BOTS, **kwargs: Any) -> Any:
    return build_server(
        "http://wiki",
        "id:secret",
        public_url="http://localhost:6875",
        transport=httpx.MockTransport(stub.handle),
        bot_credentials=bot_credentials,
        **kwargs,
    )


async def _call(server: Any, tool: str, args: dict[str, Any], meta: dict | None = ALICE) -> Any:
    async with Client(server) as client:
        result = await client.call_tool(tool, args, meta=meta)
    return result.structured_content


DENY_ALL = {"inheriting": False, "view": False, "update": False}


@pytest.mark.parametrize(
    ("roles", "perms", "visible"),
    [
        # Nothing set anywhere: the role's own permission for pages decides.
        ([EDITOR], {}, True),
        ([PEOPLE], {}, False),
        # A book closed to everyone else and open to one role (the confidential book's shape).
        ([EDITOR], {("book", 1): _perms({PEOPLE: {"view": True}}, DENY_ALL)}, False),
        ([EDITOR, PEOPLE], {("book", 1): _perms({PEOPLE: {"view": True}}, DENY_ALL)}, True),
        # The nearest level with an answer wins: the chapter opens what the book closes...
        (
            [EDITOR],
            {("chapter", 3): _perms({EDITOR: {"view": True}}), ("book", 1): _perms(None, DENY_ALL)},
            True,
        ),
        # ...and the page closes what the role allows.
        ([EDITOR], {("page", 7): _perms(None, DENY_ALL)}, False),
    ],
)
async def test_the_requester_sees_a_page_only_as_bookstack_would_let_them(
    roles: list[int], perms: dict, visible: bool
) -> None:
    server = _server(StubBookStack(roles=roles, perms=perms))
    found = await _call(server, "search", {"query": "vpn"})
    assert len(found["result"]) == (1 if visible else 0)
    if not visible:
        with pytest.raises(ToolError, match="can't see it"):
            await _call(server, "get_page", {"page_id": 7})


@pytest.mark.parametrize(
    ("perms", "audience"),
    [({}, "public"), ({("book", 1): _perms({PEOPLE: {"view": True}}, DENY_ALL)}, "restricted")],
)
async def test_a_page_is_public_when_every_employee_may_read_it(perms: dict, audience: str) -> None:
    server = _server(StubBookStack(roles=[EDITOR, PEOPLE], perms=perms))
    got = await _call(server, "get_page", {"page_id": 7})
    assert (got["audience"], got["text"]) == (audience, "Reinstall the client.")
    assert got["url"] == "http://localhost:6875/books/b/page/p"


async def test_an_edit_needs_the_requesters_own_update_permission() -> None:
    stub = StubBookStack(roles=[EDITOR])  # Editor here may update only their own pages
    server = _server(stub)
    args = {"page_id": 7, "markdown": "new", "summary_of_change": "fix"}
    with pytest.raises(ToolError, match="may not edit"):
        await _call(server, "update_page", args)
    assert stub.writes == []
    stub.page["owned_by"] = 917
    await _call(server, "update_page", args)
    [write] = stub.writes
    assert json.loads(write.content)["changelog"] == "fix (for @alice via the agent help-bot)"


@pytest.mark.parametrize(
    ("system", "allowed"),
    [
        ({EDITOR: ["page-view-all"], PEOPLE: []}, False),  # the seed's own roles
        ({EDITOR: ["page-view-all"], PEOPLE: ["comment-create-all"]}, True),  # any one role may
    ],
)
async def test_a_comment_needs_one_of_the_requesters_roles_to_allow_comments(
    system: dict[int, list[str]], allowed: bool
) -> None:
    stub = StubBookStack(roles=[EDITOR, PEOPLE], system=system)
    server = _server(stub)
    if not allowed:
        with pytest.raises(ToolError, match="may not comment"):
            await _call(server, "comment_on_page", {"page_id": 7, "text": "Out of date."})
        assert stub.writes == []
    else:
        await _call(server, "comment_on_page", {"page_id": 7, "text": "Out of date."})
        [write] = stub.writes
        assert (write.method, write.url.path) == ("POST", "/api/comments")


@pytest.mark.parametrize("meta", [None, {"agent": "help-bot"}, {"act_as": "", "agent": "h"}])
async def test_a_call_without_a_requester_never_reaches_bookstack(meta: dict | None) -> None:
    stub = StubBookStack(roles=[EDITOR])
    seen: list[httpx.Request] = []
    server = build_server(
        "http://wiki",
        "id:secret",
        transport=httpx.MockTransport(lambda r: seen.append(r) or stub.handle(r)),
    )
    with pytest.raises(ToolError, match="only acts for a named requester"):
        await _call(server, "search", {"query": "vpn"}, meta=meta)
    assert seen == []


@pytest.mark.parametrize(
    ("meta", "bots", "credit"),
    [
        (ALICE, BOTS, "(for @alice via the agent help-bot)"),
        # A bot's own run (D40): the bot is the one acting, and no one asked.
        (ALICE | {"requester": None, "as_bot": True}, BOTS, "(via help-bot)"),
        # No token for the bot: refused, nothing written (R15c).
        (ALICE, {}, None),
        (ALICE | {"bot": "triage-bot"}, BOTS, None),
    ],
)
async def test_a_write_goes_as_the_bot_and_only_with_its_own_token(
    meta: dict, bots: dict, credit: str | None
) -> None:
    stub = StubBookStack(roles=[EDITOR], system={EDITOR: ["page-view-all", "comment-create-all"]})
    server = _server(stub, bot_credentials=bots)
    args = {"page_id": 7, "text": "Out of date."}
    if credit is None:
        with pytest.raises(ToolError, match="no BookStack account with API access"):
            await _call(server, "comment_on_page", args, meta=meta)
        assert stub.writes == []
        return
    await _call(server, "comment_on_page", args, meta=meta)
    [write] = stub.writes
    assert write.headers["Authorization"] == "Token bot:token"
    assert credit in json.loads(write.content)["html"]
