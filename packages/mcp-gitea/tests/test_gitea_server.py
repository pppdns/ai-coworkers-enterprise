"""The Gitea server with Gitea's HTTP stubbed: it acts as the named requester, refuses to act as
itself, tells an unknown requester from a missing object, maps Gitea's errors without revealing
what exists, marks each result's audience, and notices a merge Gitea didn't make (M4, S4)."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from coworkers_mcp_gitea import RISKS, build_server
from fastmcp import Client
from fastmcp.exceptions import ToolError

LENA = {"act_as": "lena.rossi", "agent": "triage", "run_id": "r1"}
PR = {"number": 1, "title": "Retry", "state": "open", "created_at": "2026-09-29T15:11:12Z"}

Handler = Callable[[httpx.Request], httpx.Response]


def _server(handler: Handler, **kwargs: Any) -> tuple[Any, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    server = build_server(
        "http://gitea:3000",
        "admin-token",
        public_url="http://localhost:3000",
        transport=httpx.MockTransport(record),
        **kwargs,
    )
    return server, seen


def _routes(table: dict[tuple[str, str], Any]) -> Handler:
    def handle(request: httpx.Request) -> httpx.Response:
        key = (request.method, request.url.path.removeprefix("/api/v1"))
        if key not in table:
            return httpx.Response(404, json={"message": "The target couldn't be found."})
        found = table[key]
        return found if isinstance(found, httpx.Response) else httpx.Response(200, json=found)

    return handle


async def _call(server: Any, tool: str, args: dict[str, Any], meta: dict | None = LENA) -> Any:
    async with Client(server) as client:
        result = await client.call_tool(tool, args, meta=meta)
    return result.structured_content


async def test_a_call_acts_as_the_requester_and_writes_name_the_agent() -> None:
    server, seen = _server(
        _routes(
            {
                ("POST", "/repos/foo/svc/issues"): {"number": 4, "title": "T"},
                ("GET", "/repos/foo/svc"): {"private": True},
            }
        )
    )
    found = await _call(server, "create_issue", {"repo": "foo/svc", "title": "T", "body": "b"})
    assert found["url"] == "http://localhost:3000/foo/svc/issues/4"
    post = seen[0]
    assert (post.headers["Sudo"], post.headers["Authorization"]) == (
        "lena.rossi",
        "token admin-token",
    )
    assert json.loads(post.content)["body"] == "b\n\n(via the Foo agent triage)"


@pytest.mark.parametrize("meta", [None, {"agent": "triage"}, {"act_as": " ", "agent": "t"}])
async def test_a_call_without_a_requester_never_reaches_gitea(meta: dict | None) -> None:
    server, seen = _server(_routes({}))
    with pytest.raises(ToolError, match="only acts for a named requester"):
        await _call(server, "search_repos", {"query": "x"}, meta=meta)
    assert seen == []


async def test_own_account_mode_is_read_only_and_sends_no_sudo() -> None:
    server, seen = _server(
        _routes({("GET", "/repos/search"): {"data": []}}), read_only=True, own_account=True
    )
    async with Client(server) as client:
        names = {t.name for t in await client.list_tools()}
    assert names == {n for n, r in RISKS.items() if r == "read"}
    await _call(server, "search_repos", {"query": "x"}, meta=None)
    assert "Sudo" not in seen[0].headers


@pytest.mark.parametrize(
    ("user_status", "message"),
    [
        (404, "the requester has no Gitea account"),
        (200, "wasn't found, or the requester can't see it"),
    ],
)
async def test_a_404_names_an_unknown_requester_apart_from_a_missing_object(
    user_status: int, message: str
) -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/users/lena.rossi":
            assert "Sudo" not in request.headers  # the admin's own lookup
            return httpx.Response(user_status, json={})
        return httpx.Response(404, json={"message": "The target couldn't be found."})

    server, _ = _server(handle)
    with pytest.raises(ToolError, match=message):
        await _call(server, "get_pull_request", {"repo": "foo/svc", "number": 1})


@pytest.mark.parametrize(
    ("status", "message"),
    [
        (403, "wasn't found, or the requester can't see it"),
        (405, "Gitea refused it: not allowed"),
        (401, "refused the platform's credential"),
        (500, "HTTP 500"),
    ],
)
async def test_gitea_errors_reach_the_model_as_reasons(status: int, message: str) -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path.startswith("/api/v1/users/"):
            return httpx.Response(200, json={})
        return httpx.Response(status, json={"message": "not allowed"})

    server, _ = _server(handle)
    with pytest.raises(ToolError, match=message):
        await _call(server, "merge_pr", {"repo": "foo/svc", "number": 1})


@pytest.mark.parametrize(
    ("repo", "expected"),
    [
        ({"private": False, "internal": False}, "public"),
        ({"private": True, "internal": False}, "restricted"),
        ({"private": False, "internal": True}, "restricted"),
    ],
)
async def test_a_result_is_public_only_from_a_public_repo(repo: dict, expected: str) -> None:
    server, _ = _server(
        _routes({("GET", "/repos/foo/svc/pulls"): [PR], ("GET", "/repos/foo/svc"): repo})
    )
    found = await _call(server, "list_pull_requests", {"repo": "foo/svc"})
    assert found["result"][0]["audience"] == expected


async def test_a_merge_gitea_didnt_make_is_an_error() -> None:
    server, _ = _server(
        _routes(
            {
                ("POST", "/repos/foo/svc/pulls/1/merge"): httpx.Response(200),
                ("GET", "/repos/foo/svc/pulls/1"): PR | {"merged": False},
            }
        )
    )
    with pytest.raises(ToolError, match="didn't merge"):
        await _call(server, "merge_pr", {"repo": "foo/svc", "number": 1})
