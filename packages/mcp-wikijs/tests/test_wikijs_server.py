"""The Wiki.js server with Wiki.js's GraphQL stubbed. Wiki.js's API key acts as its first
admin, so the server applies Wiki.js's access rule for the requester itself (M11): these tests
pin down that nothing the requester may not see is returned or written, that it acts only for a
named requester, and that each result's audience is marked (M4, M10, S4). The rule itself is
``test_access.py``'s."""

from __future__ import annotations

import base64
import json
import time
from typing import Any

import httpx
import pytest
from coworkers_mcp_wikijs import RISKS, build_server
from fastmcp import Client
from fastmcp.exceptions import ToolError

# The platform sends the person's Wiki.js email as act_as, and their own login (D38).
ALICE = {
    "act_as": "Alice@Example.com",
    "requester": "alice",
    "agent": "help-bot",
    "bot": "help-bot",
    "run_id": "r1",
}
BOTS = {"help-bot": ("help-bot@example.com", "bot-password")}  # what each bot signs in with


def _jwt(exp: float) -> str:
    claims = base64.urlsafe_b64encode(json.dumps({"exp": exp}).encode()).decode().rstrip("=")
    return f"h.{claims}.s"


RISK_CLASSES = {"read", "write", "hard_write", "external"}
READ = ["read:pages", "read:source", "read:comments", "write:comments"]


def _rule(deny: bool, match: str, path: str, roles: list[str] | None = None) -> dict[str, Any]:
    return {"deny": deny, "match": match, "path": path, "roles": roles or READ, "locales": []}


STAFF: dict[str, Any] = {
    "id": 3,
    "name": "Staff",
    "permissions": READ,
    "pageRules": [_rule(False, "START", "")],
}
SECRET_RULE = _rule(True, "START", "fin/")
EDIT = [*READ, "write:pages"]
WRITER = STAFF | {"permissions": EDIT, "pageRules": [_rule(False, "START", "", EDIT)]}


class StubWikiJs:
    def __init__(self, *, groups: list[dict] | None = None, active: bool = True) -> None:
        self.groups = groups if groups is not None else [STAFF]
        self.active = active
        self.pages = {
            7: {"id": 7, "path": "eng/runbook", "title": "Runbook", "isPublished": True},
            8: {"id": 8, "path": "fin/budget", "title": "Budget", "isPublished": True},
            9: {"id": 9, "path": "eng/draft", "title": "Draft", "isPublished": False},
        }
        self.public = [STAFF]
        self.writes: list[dict[str, Any]] = []
        self.logins: list[dict[str, Any]] = []
        self.session_ends = time.time() + 1800  # Wiki.js's sessions last half an hour

    def handle(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        query, var = body["query"], body["variables"]
        if "authentication{login" in query:
            self.logins.append(var)
            ok = var == {"u": "help-bot@example.com", "p": "bot-password"}
            login = {"jwt": _jwt(self.session_ends) if ok else None}
            return _data({"authentication": {"login": login}})
        if query.startswith("mutation"):
            self.writes.append(body | {"auth": request.headers["Authorization"]})
            done = {
                "responseResult": {"succeeded": True, "message": ""},
                "page": {"id": 7, "path": "eng/new"},
            }
            return _data({"pages": {"create": done}, "comments": {"create": done}})
        if "users{search" in query:
            found = [{"id": 917, "email": "alice@example.com"}]
            return _data({"users": {"search": found}})
        if "users{single" in query:
            return _data({"users": {"single": {"isActive": self.active, "groups": self.groups}}})
        if "pages{single" in query:
            ids = {p["path"]: i for i, p in self.pages.items()}
            page = self.pages.get(var["id"] if "id" in var else ids.get(var["p"], 0))
            if page is None:
                return httpx.Response(
                    200, json={"errors": [{"message": "This page does not exist."}]}
                )
            return _data({"pages": {"single" if "id" in var else "singleByPath": _page(page)}})
        if "pages{search" in query:
            # The search index's own ids, not the pages': the server goes by path.
            results = [
                {"id": str(i + 100), "path": p["path"], "locale": "en"}
                for i, p in self.pages.items()
            ]
            return _data({"pages": {"search": {"results": results}}})
        if "groups{list" in query:
            return _data(
                {"groups": {"list": [{"id": g["id"], "name": g["name"]} for g in self.public]}}
            )
        if "groups{single" in query:
            return _data(
                {"groups": {"single": next(g for g in self.public if g["id"] == var["id"])}}
            )
        return httpx.Response(500)


def _data(data: dict[str, Any]) -> httpx.Response:
    return httpx.Response(200, json={"data": data})


def _page(page: dict[str, Any]) -> dict[str, Any]:
    return {
        "locale": "en", "description": "", "publishStartDate": "", "publishEndDate": "",
        "createdAt": "2026-01-01T00:00:00.000Z", "updatedAt": "2026-02-01T00:00:00.000Z",
        "tags": [], "content": "# Source", "render": "<h1>Rendered</h1>",
    } | page  # fmt: skip


def _server(stub: StubWikiJs, bot_credentials: dict = BOTS, **kwargs: Any) -> Any:
    return build_server(
        "http://wikijs:3000",
        "api-key",
        public_url="http://localhost:13030",
        public_group="Staff",
        transport=httpx.MockTransport(stub.handle),
        bot_credentials=bot_credentials,
        **kwargs,
    )


async def _call(server: Any, tool: str, args: dict[str, Any], meta: dict | None = ALICE) -> Any:
    async with Client(server) as client:
        result = await client.call_tool(tool, args, meta=meta)
    content = result.structured_content or {}
    return content.get("result", content)


async def test_every_tool_declares_a_risk_class() -> None:
    async with Client(_server(StubWikiJs())) as client:
        tools = await client.list_tools()
    assert {t.name for t in tools} == set(RISKS)
    for t in tools:
        assert (t.meta or {}).get("risk") in RISK_CLASSES, t.name


@pytest.mark.parametrize("meta", [None, {"agent": "help-bot"}, {"act_as": " ", "agent": "x"}])
async def test_a_call_without_a_requester_never_reaches_wikijs(meta: dict | None) -> None:
    seen: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(500)

    server = build_server("http://wikijs:3000", "k", transport=httpx.MockTransport(record))
    with pytest.raises(ToolError, match="only acts for a named requester"):
        await _call(server, "search", {"query": "x"}, meta=meta)
    assert seen == []


@pytest.mark.parametrize(
    ("groups", "page_id", "visible"),
    [
        ([STAFF], 7, True),
        ([STAFF | {"pageRules": [*STAFF["pageRules"], SECRET_RULE]}], 8, False),
        ([{**STAFF, "permissions": ["read:comments"]}], 7, False),  # no read:pages
        ([STAFF], 9, False),  # unpublished, and they may not edit it
        ([WRITER], 9, True),  # unpublished, and they may edit it
        ([STAFF], 404, False),  # missing: the same answer as forbidden
    ],
)
async def test_the_requester_sees_a_page_only_as_wikijs_would_let_them(
    groups: list[dict], page_id: int, visible: bool
) -> None:
    server = _server(StubWikiJs(groups=groups))
    if visible:
        assert (await _call(server, "get_page", {"page_id": page_id}))["id"] == page_id
    else:
        with pytest.raises(ToolError, match="wasn't found, or the requester can't see it"):
            await _call(server, "get_page", {"page_id": page_id})


async def test_search_leaves_out_what_the_requester_may_not_see() -> None:
    staff = STAFF | {"pageRules": [*STAFF["pageRules"], SECRET_RULE]}
    got = await _call(_server(StubWikiJs(groups=[staff])), "search", {"query": "budget"})
    assert [r["path"] for r in got] == ["eng/runbook"]


async def test_an_inactive_or_unknown_requester_has_no_account() -> None:
    with pytest.raises(ToolError, match=r"has no Wiki\.js account"):
        await _call(_server(StubWikiJs(active=False)), "search", {"query": "x"})


@pytest.mark.parametrize(
    ("public", "audience"),
    [([STAFF], "public"), ([STAFF | {"pageRules": [SECRET_RULE]}], "restricted")],
)
async def test_a_page_is_public_when_the_public_group_may_read_it(
    public: list[dict], audience: str
) -> None:
    stub = StubWikiJs()
    stub.public = public
    assert (await _call(_server(stub), "get_page", {"page_id": 7}))["audience"] == audience


async def test_the_source_needs_its_own_permission() -> None:
    no_source = {**STAFF, "permissions": ["read:pages"]}
    got = await _call(_server(StubWikiJs(groups=[no_source])), "get_page", {"page_id": 7})
    assert got["text"] == "Rendered"


@pytest.mark.parametrize(
    ("tool", "args", "needs"),
    [
        (
            "update_page",
            {"page_id": 7, "markdown": "x", "summary_of_change": "y -->"},
            "write:pages",
        ),
        ("create_page", {"name": "N", "markdown": "x", "path": "eng/new"}, "write:pages"),
        ("comment_on_page", {"page_id": 7, "text": "x"}, "write:comments"),
    ],
)
async def test_a_write_needs_the_requesters_own_permission(
    tool: str, args: dict[str, Any], needs: str
) -> None:
    without = WRITER | {"permissions": [p for p in EDIT if p != needs]}
    stub = StubWikiJs(groups=[without])
    with pytest.raises(ToolError, match="may not"):
        await _call(_server(stub), tool, args)
    assert stub.writes == []
    stub.groups = [WRITER]
    await _call(_server(stub), tool, args)
    (write,) = stub.writes
    text = write["variables"]["c"]
    assert "for @alice via the agent help-bot" in text
    if tool != "comment_on_page":  # out of sight: one HTML comment, which its text can't end
        assert text.rstrip().endswith("-->") and text.count("-->") == 1 and "&lt;!--" not in text


async def test_an_edit_keeps_the_page_published_as_it_was() -> None:
    stub = StubWikiJs(groups=[WRITER])
    await _call(
        _server(stub), "update_page", {"page_id": 9, "markdown": "x", "summary_of_change": "y"}
    )
    assert stub.writes[0]["variables"]["pub"] is False


async def test_an_edit_keeps_what_wikijs_would_clear() -> None:
    stub = StubWikiJs(groups=[WRITER])
    stub.pages[7] |= {"publishStartDate": "2026-01-01T00:00:00.000Z", "scriptCss": "h1{}"}
    await _call(
        _server(stub), "update_page", {"page_id": 7, "markdown": "x", "summary_of_change": "y"}
    )
    sent = stub.writes[0]["variables"]
    assert (sent["publishStartDate"], sent["scriptCss"]) == ("2026-01-01T00:00:00.000Z", "h1{}")
    assert "publishEndDate" not in sent  # unset stays unset


@pytest.mark.parametrize(
    ("meta", "bots", "credit"),
    [
        (ALICE, BOTS, "(for @alice via the agent help-bot)"),
        # A bot's own run (D40): the bot is the one acting, and no one asked.
        (ALICE | {"requester": None, "as_bot": True}, BOTS, "(via help-bot)"),
        # No password for the bot, or a wrong one: refused, nothing written (R15c).
        (ALICE, {}, None),
        (ALICE, {"help-bot": ("help-bot@example.com", "stale")}, None),
    ],
)
async def test_a_write_goes_as_the_bot_and_only_with_its_own_session(
    meta: dict, bots: dict, credit: str | None
) -> None:
    stub = StubWikiJs(groups=[WRITER])
    server = _server(stub, bot_credentials=bots)
    args = {"page_id": 7, "text": "Out of date."}
    if credit is None:
        with pytest.raises(ToolError, match=r"no Wiki\.js account|refused the sign-in"):
            await _call(server, "comment_on_page", args, meta=meta)
        assert stub.writes == []
        return
    stub.session_ends = time.time() + 60  # a session near its end isn't kept
    await _call(server, "comment_on_page", args, meta=meta)
    await _call(server, "comment_on_page", args, meta=meta)
    assert len(stub.logins) == 2
    stub.session_ends = time.time() + 1800  # one that isn't is: Wiki.js limits sign-ins
    await _call(server, "comment_on_page", args, meta=meta)
    await _call(server, "comment_on_page", args, meta=meta)
    assert len(stub.logins) == 3
    assert stub.writes[-1]["auth"] == f"Bearer {_jwt(stub.session_ends)}"
    assert credit in stub.writes[0]["variables"]["c"]
