"""The Redmine server with Redmine's HTTP stubbed: it acts as the named requester, refuses to
act as itself, maps Redmine's errors without revealing what exists, and notices a close that
Redmine ignored (M4, S4)."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from coworkers_mcp_redmine import build_server
from fastmcp import Client
from fastmcp.exceptions import ToolError

ALICE = {"act_as": "alice", "agent": "triage-bot", "run_id": "r1"}
ISSUE = {
    "id": 7,
    "project": {"name": "Platform tests"},
    "status": {"id": 1, "name": "New"},
    "subject": "VPN fails",
}

Handler = Callable[[httpx.Request], httpx.Response]


def _server(handler: Handler, **kwargs: Any) -> tuple[Any, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    server = build_server(
        "http://redmine:3000",
        "admin-key",
        public_url="http://localhost:3080",
        transport=httpx.MockTransport(record),
        **kwargs,
    )
    return server, seen


async def _call(server: Any, tool: str, args: dict[str, Any], meta: dict | None = ALICE) -> Any:
    async with Client(server) as client:
        result = await client.call_tool(tool, args, meta=meta)
    return result.structured_content


async def test_a_projects_tickets_are_listed_without_search_words() -> None:
    server, seen = _server(lambda r: httpx.Response(200, json={"issues": [ISSUE]}))
    await _call(server, "search_issues", {"project": "it"})
    [request] = seen
    assert request.url.params.get_list("f[]") == ["status_id"]  # every open ticket in it
    with pytest.raises(ToolError, match="a project"):
        await _call(server, "search_issues", {})
    assert len(seen) == 1


async def test_a_call_acts_as_the_requester_in_its_metadata() -> None:
    server, seen = _server(lambda r: httpx.Response(200, json={"issues": [ISSUE]}))
    found = await _call(server, "search_issues", {"query": "vpn", "project": "it"})
    assert found["result"][0]["url"] == "http://localhost:3080/issues/7"
    [request] = seen
    assert request.headers["X-Redmine-Switch-User"] == "alice"
    assert request.headers["X-Redmine-API-Key"] == "admin-key"
    params = request.url.params
    assert params.get_list("f[]") == ["any_searchable", "status_id"]
    assert (params["v[any_searchable][]"], params["project_id"]) == ("vpn", "it")


@pytest.mark.parametrize(
    "meta",
    [
        None,
        {"agent": "triage-bot"},
        # Redmine ignores a blank Switch-User header and answers as the admin key's account.
        {"act_as": "", "agent": "triage-bot"},
        {"act_as": "  ", "agent": "triage-bot"},
    ],
)
async def test_a_call_without_a_requester_never_reaches_redmine(meta: dict | None) -> None:
    server, seen = _server(lambda r: httpx.Response(200, json={"issues": []}))
    with pytest.raises(ToolError, match="only acts for a named requester"):
        await _call(server, "search_issues", {"query": "vpn"}, meta=meta)
    assert seen == []


async def test_own_account_mode_is_read_only_and_switches_to_nobody() -> None:
    server, seen = _server(
        lambda r: httpx.Response(200, json={"issues": []}), read_only=True, own_account=True
    )
    async with Client(server) as client:
        assert {t.name for t in await client.list_tools()} == {"search_issues", "get_issue"}
    await _call(server, "search_issues", {"query": "vpn"}, meta=None)
    assert "X-Redmine-Switch-User" not in seen[0].headers


@pytest.mark.parametrize(
    ("status", "body", "message"),
    [
        (403, {}, "wasn't found, or the requester can't see it"),
        (404, {}, "wasn't found, or the requester can't see it"),
        (412, {}, "no active Redmine account"),
        (422, {"errors": ["Subject cannot be blank"]}, "Subject cannot be blank"),
        (401, {}, "refused the platform's credential"),
        (500, {}, "HTTP 500"),
    ],
)
async def test_redmine_errors_reach_the_model_as_plain_reasons(
    status: int, body: dict, message: str
) -> None:
    server, _ = _server(lambda r: httpx.Response(status, json=body))
    with pytest.raises(ToolError, match=message):
        await _call(server, "get_issue", {"issue_id": 7})


async def test_a_write_names_the_agent_that_made_it() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(201, json={"issue": ISSUE | json.loads(request.content)["issue"]})

    server, seen = _server(handler)
    await _call(server, "create_issue", {"project": "it", "subject": "s", "description": "d"})
    sent = json.loads(seen[0].content)["issue"]
    assert sent["description"] == "d\n\n(via the agent triage-bot)"


async def test_a_close_that_redmine_ignored_is_an_error() -> None:
    statuses = {
        "issue_statuses": [{"id": 1, "name": "New"}, {"id": 5, "name": "Closed", "is_closed": True}]
    }

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/issue_statuses.json":
            return httpx.Response(200, json=statuses)
        if request.method == "PUT":
            assert json.loads(request.content)["issue"]["status_id"] == 5
            return httpx.Response(204)
        return httpx.Response(200, json={"issue": ISSUE})  # still New: the workflow said no

    server, _ = _server(handler)
    with pytest.raises(ToolError, match="may not close it"):
        await _call(server, "close_issue", {"issue_id": 7})


@pytest.mark.parametrize(
    ("issue", "project_public", "audience"),
    [
        ({"project": {"id": 3}}, True, "public"),
        ({"project": {"id": 3}}, False, "restricted"),
        ({"project": {"id": 3}, "is_private": True}, True, "restricted"),
        (
            {"project": {"id": 3}, "journals": [{"notes": "n", "private_notes": True}]},
            True,
            "restricted",
        ),
        ({"project": {}}, True, "restricted"),  # no project to check: assume the worst
    ],
)
async def test_each_ticket_says_who_may_read_it(
    issue: dict[str, Any], project_public: bool, audience: str
) -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/projects/3.json":
            return httpx.Response(200, json={"project": {"id": 3, "is_public": project_public}})
        return httpx.Response(200, json={"issue": ISSUE | issue})

    server, _ = _server(handle)
    got = await _call(server, "get_issue", {"issue_id": 7})
    assert got["audience"] == audience


async def test_an_update_redmine_ignored_is_an_error() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/issue_statuses.json":
            return httpx.Response(200, json={"issue_statuses": [{"id": 2, "name": "In Progress"}]})
        if request.method == "PUT":
            return httpx.Response(204)
        return httpx.Response(200, json={"issue": ISSUE})  # status still New: the workflow refused

    server, seen = _server(handle)
    with pytest.raises(ToolError, match="didn't change status"):
        await _call(server, "update_issue", {"issue_id": 7, "status": "In Progress"})
    [put] = [r for r in seen if r.method == "PUT"]
    assert json.loads(put.content)["issue"]["status_id"] == 2


@pytest.mark.parametrize(
    ("relation", "seen_from_7"),
    [
        ({"issue_id": 7, "issue_to_id": 9, "relation_type": "duplicates"}, ("duplicates", 9)),
        ({"issue_id": 9, "issue_to_id": 7, "relation_type": "duplicates"}, ("duplicated by", 9)),
        ({"issue_id": 9, "issue_to_id": 7, "relation_type": "relates"}, ("relates", 9)),
        ({"issue_id": 9, "issue_to_id": 7, "relation_type": "copied_to"}, ("copied from", 9)),
    ],
)
async def test_a_relation_reads_from_the_ticket_asked_for(
    relation: dict[str, Any], seen_from_7: tuple[str, int]
) -> None:
    server, seen = _server(
        lambda r: httpx.Response(200, json={"issue": ISSUE | {"relations": [relation]}})
    )
    got = await _call(server, "get_issue", {"issue_id": 7})
    kind, other = seen_from_7
    assert got["related"] == [
        {"relation": kind, "id": other, "url": f"http://localhost:3080/issues/{other}"}
    ]
    assert seen[0].url.params["include"] == "journals,relations"


async def test_a_link_is_made_as_the_requester_and_never_to_itself() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            201, json={"relation": {"id": 31, **json.loads(request.content)["relation"]}}
        )

    server, seen = _server(handle)
    made = await _call(
        server, "link_issues", {"issue_id": 7, "other_id": 9, "relation": "duplicates"}
    )
    [post] = seen
    assert (post.method, post.url.path) == ("POST", "/issues/7/relations.json")
    assert post.headers["X-Redmine-Switch-User"] == "alice"
    assert json.loads(post.content) == {
        "relation": {"issue_to_id": 9, "relation_type": "duplicates"}
    }
    assert (made["relation_id"], made["other_url"]) == (31, "http://localhost:3080/issues/9")
    with pytest.raises(ToolError, match="linked to itself"):
        await _call(server, "link_issues", {"issue_id": 7, "other_id": 7})
    assert len(seen) == 1


# A bot (a scheduled run, D40) writes only in a project it's a member of: Redmine's non-member
# role would let any account file and comment in a public project.
BOT = {"act_as": "standup-it", "as_bot": True, "agent": "standup-bot", "run_id": "r1"}
MEMBER_OF = {"user": {"login": "standup-it", "memberships": [{"project": {"id": 1}}]}}
PROJECTS = {"it": 1, "billing": 2}
TICKETS = {7: 1, 8: 2}  # ticket → its project


def _bot_redmine(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if path == "/users/current.json":
        return httpx.Response(200, json=MEMBER_OF)
    if path.startswith("/projects/"):
        key = path.removeprefix("/projects/").removesuffix(".json")
        project = int(key) if key.isdigit() else PROJECTS[key]
        return httpx.Response(200, json={"project": {"id": project, "is_public": True}})
    if request.method == "GET" and path.startswith("/issues/"):
        number = int(path.removeprefix("/issues/").removesuffix(".json"))
        return httpx.Response(200, json={"issue": ISSUE | {"project": {"id": TICKETS[number]}}})
    if path.endswith("/relations.json"):
        return httpx.Response(201, json={"relation": {"id": 31}})
    if request.method == "POST":
        return httpx.Response(201, json={"issue": ISSUE | {"project": {"id": 1}}})
    return httpx.Response(204)


@pytest.mark.parametrize(
    ("tool", "args", "meta", "allowed"),
    [
        ("create_issue", {"project": "it", "subject": "s", "description": "d"}, BOT, True),
        ("create_issue", {"project": "billing", "subject": "s", "description": "d"}, BOT, False),
        ("add_comment", {"issue_id": 7, "text": "t"}, BOT, True),
        ("add_comment", {"issue_id": 8, "text": "t"}, BOT, False),
        ("link_issues", {"issue_id": 7, "other_id": 8}, BOT, False),
        ("close_issue", {"issue_id": 8}, BOT, False),
        ("update_issue", {"issue_id": 8, "comment": "c"}, BOT, False),
        # A person's write is Redmine's call alone, as them (S4): no membership check.
        ("add_comment", {"issue_id": 8, "text": "t"}, ALICE, True),
    ],
)
async def test_a_bot_writes_only_where_it_is_a_member(
    tool: str, args: dict[str, Any], meta: dict, allowed: bool
) -> None:
    server, seen = _server(_bot_redmine)
    writes = lambda: [r for r in seen if r.method in ("POST", "PUT")]
    if allowed:
        await _call(server, tool, args, meta=meta)
        assert writes()
    else:
        with pytest.raises(ToolError, match="isn't a member"):
            await _call(server, tool, args, meta=meta)
        assert writes() == []
    asked = [r for r in seen if r.url.path == "/users/current.json"]
    assert bool(asked) == ("as_bot" in meta)
    assert all(r.headers["X-Redmine-Switch-User"] == meta["act_as"] for r in asked)
