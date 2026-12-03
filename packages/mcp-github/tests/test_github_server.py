"""The GitHub server with GitHub's HTTP stubbed (R19a): it acts only for a named requester, asks
GitHub for the requester's role before every step and hides what they can't see, writes with
the agent's bot's own app, names its audience, and every tool declares a risk class (D42, D40,
M10, S22).

Every request the server makes, and every answer the stub gives, is checked against GitHub's own
API description (``api/operations.json``, a pinned subset): an unknown route, query parameter or
body field fails the test, and so does a stubbed answer field GitHub doesn't have. That's the
offline stand-in for GitHub until R19b runs the contract tests against a test org."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import httpx
import pytest
from coworkers_mcp_github import RISKS, access, build_server
from fastmcp import Client
from fastmcp.exceptions import ToolError

API = json.loads((Path(__file__).parent / "api" / "operations.json").read_text())["operations"]
PLATFORM, BOT = "platform-token", "help-bot-token"
ALICE = {"act_as": "alice", "requester": "alice.chat", "agent": "help-bot", "bot": "help-bot"}
BOT_RUN = {"act_as": "help-bot", "agent": "standup", "bot": "help-bot", "as_bot": True}
RISK_CLASSES = {"read", "write", "hard_write", "external"}
REPO = "acme/api"


def _pattern(route: str) -> re.Pattern[str]:
    parts = re.split(r"(\{[^}]+\})", route)
    return re.compile(
        "^"
        + "".join(
            (".+" if p == "{path}" else "[^/]+") if p.startswith("{") else re.escape(p)
            for p in parts
        )
        + "$"
    )


ROUTES = [(op, op.split(" ", 1)[0], _pattern(op.split(" ", 1)[1])) for op in API]


def _operation(request: httpx.Request) -> str:
    for op, method, pattern in ROUTES:
        if request.method == method and pattern.match(request.url.path):
            return op
    raise AssertionError(f"not in GitHub's API description: {request.method} {request.url.path}")


def _fields(answer: Any) -> set[str]:
    items = answer if isinstance(answer, list) else [answer]
    return {k for item in items if isinstance(item, dict) for k in item}


class Stub:
    """GitHub, by operation: each answer is GitHub's shape, checked against its description."""

    def __init__(self, answers: Mapping[str, Any], roles: Mapping[str, str] | None = None) -> None:
        self.answers = dict(answers)
        self.roles = dict(roles or {})  # repo → alice's role there
        self.seen: list[tuple[str, httpx.Request]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        op = _operation(request)
        spec = API[op]
        assert set(request.url.params) <= set(spec["query"]), (op, dict(request.url.params))
        if request.content:
            assert set(json.loads(request.content)) <= set(spec["body"]), op
        self.seen.append((op, request))
        if op.endswith("/permission"):
            repo = "/".join(request.url.path.split("/")[2:4])
            if repo not in self.roles:
                return httpx.Response(404, json={"message": "Not Found"})
            answer: Any = {"permission": self.roles[repo], "role_name": self.roles[repo]}
        else:
            answer = self.answers.get(op)
            if isinstance(answer, Callable):
                answer = answer(request)
            if isinstance(answer, httpx.Response):
                return answer
            if answer is None:
                return httpx.Response(404, json={"message": "Not Found"})
        assert _fields(answer) <= set(spec["answer"]), (op, _fields(answer) - set(spec["answer"]))
        return httpx.Response(spec["status"], json=answer)

    def calls(self, op: str) -> list[httpx.Request]:
        return [r for o, r in self.seen if o == op]

    def writes(self) -> list[httpx.Request]:
        return [r for _, r in self.seen if r.method != "GET"]


def _server(stub: Stub, *, bots: bool = True) -> Any:
    return build_server(
        "https://api.github.test",
        PLATFORM,
        org="acme",
        bot_credentials={"help-bot": ("help-bot", BOT)} if bots else {},
        transport=httpx.MockTransport(stub),
    )


async def _call(server: Any, tool: str, args: dict[str, Any], meta: dict | None = ALICE) -> Any:
    async with Client(server) as client:
        result = await client.call_tool(tool, args, meta=meta)
    content = result.structured_content or {}
    return content.get("result", content)


def _repo(name: str = REPO, *, private: bool = True) -> dict[str, Any]:
    return {
        "full_name": name,
        "html_url": f"https://github.test/{name}",
        "private": private,
        "visibility": "private" if private else "public",
        "description": "",
        "updated_at": "2026-11-01T00:00:00Z",
    }


def _pr(number: int = 7) -> dict[str, Any]:
    return {
        "number": number,
        "html_url": f"https://github.test/{REPO}/pull/{number}",
        "title": "Fix",
        "state": "open",
        "user": {"login": "bob"},
        "created_at": "2026-11-01T00:00:00Z",
        "updated_at": "2026-11-02T00:00:00Z",
        "requested_reviewers": [],
        "requested_teams": [],
        "merged_at": None,
        "body": "",
        "base": {"ref": "main"},
        "head": {"ref": "fix"},
    }


FILE = {"type": "file", "encoding": "base64", "content": "aGVsbG8=\n", "path": "README.md"}


async def test_every_tool_declares_a_risk_class_and_none_approves() -> None:
    async with Client(_server(Stub({}))) as client:
        tools = await client.list_tools()
    assert {t.name for t in tools} == set(RISKS)
    assert "approve_pr" not in RISKS  # an approval is the person's own (D28)
    for t in tools:
        assert (t.meta or {}).get("risk") in RISK_CLASSES, t.name


@pytest.mark.parametrize("meta", [None, {"agent": "help-bot"}, {"act_as": " ", "agent": "x"}])
async def test_a_call_without_a_requester_never_reaches_github(meta: dict | None) -> None:
    stub = Stub({})
    with pytest.raises(ToolError, match="only acts for a named requester"):
        await _call(_server(stub), "list_dir", {"repo": REPO}, meta=meta)
    assert stub.seen == []


@pytest.mark.parametrize(
    ("permission", "role_name", "action", "author", "allowed"),
    [
        ("none", "none", "read", False, False),
        ("read", "read", "read", False, True),
        ("read", "read", "comment", False, True),  # anyone who reads may comment
        ("read", "read", "request_review", False, False),
        ("read", "triage", "request_review", False, True),  # triage counts as read in permission
        ("read", "read", "close_issue", False, False),
        ("read", "read", "close_issue", True, True),  # their own issue
        ("none", "none", "close_issue", True, False),  # an author who lost access
        ("write", "write", "merge_pr", False, True),
        ("read", "triage", "merge_pr", False, False),
        ("write", "maintain", "merge_pr", False, True),  # maintain counts as write in permission
        ("read", "security-reviewer", "comment", False, True),  # a custom role: its base role
        ("write", "security-reviewer", "merge_pr", False, True),
        (None, None, "read", False, False),
    ],
)
def test_what_a_role_allows(
    permission: str | None, role_name: str | None, action: str, author: bool, allowed: bool
) -> None:
    assert access.may(access.level(permission, role_name), action, author=author) is allowed


@pytest.mark.parametrize(
    ("privacy", "org_role", "in_team", "sees"),
    [
        ("closed", "member", False, True),
        ("secret", "member", False, False),
        ("secret", "member", True, True),
        ("secret", "admin", False, True),  # owners see every team
        ("closed", None, False, False),  # not in the org
    ],
)
def test_who_sees_a_team(privacy: str, org_role: str | None, in_team: bool, sees: bool) -> None:
    assert access.may_see_team(privacy, org_role, in_team) is sees


@pytest.mark.parametrize(("role", "shown"), [(None, False), ("read", True)])
async def test_a_private_repo_is_read_only_by_whom_github_lets(
    role: str | None, shown: bool
) -> None:
    stub = Stub(
        {"GET /repos/{owner}/{repo}": _repo(), "GET /repos/{owner}/{repo}/contents/{path}": FILE},
        roles={REPO: role} if role else {},
    )
    args = {"repo": REPO, "path": "README.md"}
    if shown:
        got = await _call(_server(stub), "get_file", args)
        assert (got["text"], got["audience"]) == ("hello", "restricted")
    else:
        with pytest.raises(ToolError, match="wasn't found, or the requester can't see it"):
            await _call(_server(stub), "get_file", args)
        assert stub.calls("GET /repos/{owner}/{repo}/contents/{path}") == []  # never read
    assert all(r.headers["Authorization"] == f"Bearer {PLATFORM}" for _, r in stub.seen)


@pytest.mark.parametrize("path", ["../other/README.md", "%2e%2e/%2e%2e/%2e%2e/acme/x/contents/a"])
async def test_a_path_never_leaves_the_checked_repo(path: str) -> None:
    stub = Stub(
        {"GET /repos/{owner}/{repo}": _repo(), "GET /repos/{owner}/{repo}/contents/{path}": FILE},
        roles={REPO: "read"},
    )
    with pytest.raises(ToolError, match="give a path inside the repo"):
        await _call(_server(stub), "get_file", {"repo": REPO, "path": path})
    assert stub.seen == []


async def test_a_public_repo_needs_no_role_to_read() -> None:
    stub = Stub(
        {
            "GET /repos/{owner}/{repo}": _repo(private=False),
            "GET /repos/{owner}/{repo}/contents/{path}": FILE,
        }
    )
    got = await _call(_server(stub), "get_file", {"repo": REPO, "path": "README.md"})
    assert got["audience"] == "public"
    assert stub.calls("GET /repos/{owner}/{repo}/collaborators/{username}/permission") == []


async def test_search_leaves_out_what_the_requester_cant_see() -> None:
    items = [_repo("acme/open", private=False), _repo("acme/mine"), _repo("acme/secret")]
    stub = Stub(
        {"GET /search/repositories": {"total_count": 3, "items": items}},
        roles={"acme/mine": "read"},
    )
    got = await _call(_server(stub), "search_repos", {"query": "a"})
    assert [(r["repo"], r["audience"]) for r in got] == [
        ("acme/open", "public"),
        ("acme/mine", "restricted"),
    ]
    assert stub.calls("GET /search/repositories")[0].url.params["q"] == "a in:name org:acme"


async def test_a_write_is_the_bots_and_names_the_requester() -> None:
    stub = Stub(
        {
            "GET /repos/{owner}/{repo}": _repo(),
            "POST /repos/{owner}/{repo}/issues/{issue_number}/comments": {"id": 1},
        },
        roles={REPO: "read"},
    )
    await _call(_server(stub), "comment", {"repo": REPO, "number": 7, "text": "Looks good."})
    (write,) = stub.writes()
    assert write.headers["Authorization"] == f"Bearer {BOT}"
    body = json.loads(write.content)["body"]
    assert body == "Looks good.\n\n(for alice.chat via the agent help-bot)"
    assert "@" not in body  # an @login would notify whoever has it on GitHub


@pytest.mark.parametrize(
    ("tool", "args", "role", "refused"),
    [
        ("request_review", {"number": 7, "reviewers": ["bob"]}, "read", "may not request review"),
        ("merge_pr", {"number": 7}, "triage", "may not merge pr"),
        ("create_issue", {"title": "T", "body": "B"}, None, "wasn't found"),
    ],
)
async def test_a_write_the_requester_may_not_make_never_reaches_github(
    tool: str, args: dict[str, Any], role: str | None, refused: str
) -> None:
    stub = Stub({"GET /repos/{owner}/{repo}": _repo()}, roles={REPO: role} if role else {})
    with pytest.raises(ToolError, match=refused):
        await _call(_server(stub), tool, {"repo": REPO, **args})
    assert stub.writes() == []


async def test_the_author_may_close_their_own_issue() -> None:
    issue = {"number": 7, "user": {"login": "alice"}, "state": "open"}
    stub = Stub(
        {
            "GET /repos/{owner}/{repo}": _repo(),
            "GET /repos/{owner}/{repo}/issues/{issue_number}": issue,
            "PATCH /repos/{owner}/{repo}/issues/{issue_number}": issue | {"state": "closed"},
        },
        roles={REPO: "read"},
    )
    got = await _call(_server(stub), "close_issue", {"repo": REPO, "number": 7})
    assert got["state"] == "closed"
    assert [r.headers["Authorization"] for r in stub.writes()] == [f"Bearer {BOT}"]


async def test_a_merge_goes_as_the_bot_with_the_chosen_style() -> None:
    stub = Stub(
        {
            "GET /repos/{owner}/{repo}": _repo(),
            "PUT /repos/{owner}/{repo}/pulls/{pull_number}/merge": {"merged": True, "sha": "a"},
            "GET /repos/{owner}/{repo}/pulls/{pull_number}": _pr() | {"merged_at": "2026-11-03"},
        },
        roles={REPO: "write"},
    )
    got = await _call(_server(stub), "merge_pr", {"repo": REPO, "number": 7, "style": "squash"})
    assert got["state"] == "merged"
    (merge,) = stub.writes()
    assert json.loads(merge.content)["merge_method"] == "squash"


async def test_a_bot_without_an_app_writes_nothing() -> None:
    stub = Stub({"GET /repos/{owner}/{repo}": _repo()}, roles={REPO: "write"})
    with pytest.raises(ToolError, match="no GitHub app to write with"):
        await _call(
            _server(stub, bots=False), "create_issue", {"repo": REPO, "title": "T", "body": "B"}
        )
    assert stub.writes() == []


async def test_a_bots_own_run_reads_and_writes_with_its_app_alone() -> None:
    """D40: GitHub applies the access the bot's app was installed with; no role is asked."""
    stub = Stub(
        {
            "GET /repos/{owner}/{repo}": _repo(),
            "POST /repos/{owner}/{repo}/issues": {"number": 9, "html_url": "u", "title": "T"},
        }
    )
    got = await _call(
        _server(stub), "create_issue", {"repo": REPO, "title": "T", "body": "B"}, meta=BOT_RUN
    )
    assert got["number"] == 9
    assert {r.headers["Authorization"] for _, r in stub.seen} == {f"Bearer {BOT}"}
    assert stub.calls("GET /repos/{owner}/{repo}/collaborators/{username}/permission") == []
    assert json.loads(stub.writes()[0].content)["body"] == "B\n\n(via the agent standup)"


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        (httpx.Response(403, json={"message": "Forbidden"}), "wasn't found, or the requester"),
        (httpx.Response(404, json={"message": "Not Found"}), "wasn't found, or the requester"),
        (
            httpx.Response(403, headers={"x-ratelimit-remaining": "0"}, json={}),
            "rate limit",
        ),
        (httpx.Response(401, json={}), "refused the platform's credential"),
    ],
)
async def test_githubs_refusals_reveal_nothing(answer: httpx.Response, message: str) -> None:
    stub = Stub({"GET /repos/{owner}/{repo}": answer})
    with pytest.raises(ToolError, match=message):
        await _call(_server(stub), "list_dir", {"repo": REPO})


@pytest.mark.parametrize(
    ("privacy", "org_role", "in_team", "shown"),
    [("closed", "member", False, True), ("secret", "member", False, False)],
)
async def test_a_secret_team_shows_only_to_its_members(
    privacy: str, org_role: str, in_team: bool, shown: bool
) -> None:
    stub = Stub(
        {
            "GET /orgs/{org}/teams/{team_slug}": {"privacy": privacy, "html_url": "t"},
            "GET /orgs/{org}/memberships/{username}": {"role": org_role, "state": "active"},
            "GET /orgs/{org}/teams/{team_slug}/memberships/{username}": (
                {"state": "active"} if in_team else None
            ),
            "GET /orgs/{org}/teams/{team_slug}/members": [{"login": "bob"}],
        }
    )
    args = {"org": "acme", "team": "billing"}
    if shown:
        got = await _call(_server(stub), "team_members", args)
        assert (got["members"], got["audience"]) == ([{"login": "bob", "name": ""}], "restricted")
    else:
        with pytest.raises(ToolError, match="wasn't found"):
            await _call(_server(stub), "team_members", args)
        assert stub.calls("GET /orgs/{org}/teams/{team_slug}/members") == []


async def test_every_tools_requests_are_githubs_own() -> None:
    """Each tool once, as someone GitHub lets do everything: every request it makes, and every
    answer the stub gives, fits GitHub's description; together they use every operation the
    server needs (the sign-in's are tested with the connector)."""
    issue = {"number": 7, "user": {"login": "bob"}, "state": "closed", "html_url": "u"}
    stub = Stub(
        {
            "GET /search/repositories": {"total_count": 1, "items": [_repo()]},
            "GET /repos/{owner}/{repo}": _repo(),
            "GET /repos/{owner}/{repo}/contents/{path}": lambda r: (
                FILE if r.url.path.endswith(".md") else [{"name": "a", "type": "file"}]
            ),
            "GET /repos/{owner}/{repo}/pulls": [_pr()],
            "GET /repos/{owner}/{repo}/pulls/{pull_number}": _pr() | {"mergeable": True},
            "GET /repos/{owner}/{repo}/pulls/{pull_number}/reviews": [
                {"user": {"login": "bob"}, "state": "APPROVED", "submitted_at": "x", "body": ""}
            ],
            "POST /repos/{owner}/{repo}/pulls/{pull_number}/requested_reviewers": _pr(),
            "PUT /repos/{owner}/{repo}/pulls/{pull_number}/merge": {"merged": True},
            "GET /repos/{owner}/{repo}/issues/{issue_number}": issue,
            "PATCH /repos/{owner}/{repo}/issues/{issue_number}": issue,
            "POST /repos/{owner}/{repo}/issues": issue,
            "POST /repos/{owner}/{repo}/issues/{issue_number}/comments": {"id": 1},
            "GET /orgs/{org}/teams/{team_slug}": {"privacy": "secret", "html_url": "t"},
            "GET /orgs/{org}/memberships/{username}": {"role": "member", "state": "active"},
            "GET /orgs/{org}/teams/{team_slug}/memberships/{username}": {"state": "active"},
            "GET /orgs/{org}/teams/{team_slug}/members": [{"login": "bob"}],
        },
        roles={REPO: "admin"},
    )
    server, pr = _server(stub), {"repo": REPO, "number": 7}
    calls = [
        ("search_repos", {"query": "api"}),
        ("get_file", {"repo": REPO, "path": "README.md", "ref": "main"}),
        ("list_dir", {"repo": REPO, "path": "src"}),
        ("list_pull_requests", {"repo": REPO, "state": "all", "limit": 5}),
        ("get_pull_request", pr),
        ("team_members", {"org": "acme", "team": "billing"}),
        ("create_issue", {"repo": REPO, "title": "T", "body": "B"}),
        ("comment", pr | {"text": "Hi"}),
        ("request_review", pr | {"reviewers": ["bob"], "teams": ["billing"]}),
        ("close_issue", pr | {"comment": "Done"}),
        ("merge_pr", pr),
    ]
    for tool, args in calls:
        await _call(server, tool, args)
    signing_in = {"GET /app", "GET /orgs/{org}/installation"}
    signing_in.add("POST /app/installations/{installation_id}/access_tokens")
    assert {op for op, _ in stub.seen} == set(API) - signing_in


def test_signing_in_reads_only_fields_github_gives() -> None:
    """The sign-in calls the connector and ``auth`` make, against the same description."""
    used = {
        "GET /app": {"slug"},
        "GET /orgs/{org}/installation": {"id"},
        "POST /app/installations/{installation_id}/access_tokens": {"token", "expires_at"},
    }
    for op, fields in used.items():
        assert fields <= set(API[op]["answer"]), op
