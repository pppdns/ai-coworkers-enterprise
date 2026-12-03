"""The Linear server with Linear stubbed (R19a): it acts only for a named requester, decides from
their teams what they may see and hides the rest, writes with the agent's bot's own app, names
its audience, and every tool declares a risk class (D42, D40, M10, S22).

Linear is faked: every request's GraphQL document is validated against Linear's own schema,
pinned in ``api/schema.graphql``, and executed against it with graphql-core over a small
workspace. A field, argument or type Linear doesn't have fails the test, and so does a stubbed
answer missing a field Linear always gives (a non-null one). That's the offline stand-in for
Linear until R19b runs the contract tests against a test workspace.

The schema is ``packages/sdk/src/schema.graphql`` from ``@linear/sdk@104.0.0`` (linear/linear at
31f4dd9db7020b6c6a472b7cdf58be900115a02d, 2026-11-25, a week old when pinned, as dependencies
are). To move the pin, download it again from the new release and update ``SHA256``."""

from __future__ import annotations

import base64
import hashlib
import json
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

import httpx
import pytest
from coworkers_mcp_linear import RISKS, access, build_server, queries
from fastmcp import Client
from fastmcp.exceptions import ToolError
from graphql import (
    GraphQLSchema,
    OperationDefinitionNode,
    build_schema,
    execute_sync,
    parse,
    validate,
)

SCHEMA_FILE = Path(__file__).parent / "api" / "schema.graphql"
SHA256 = "ee3d23e0c68f31f5297f752e86003592e6c7c7c440559a979a785516298fbc2a"


@cache
def schema() -> GraphQLSchema:
    raw = SCHEMA_FILE.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == SHA256, "the pinned schema was edited"
    return build_schema(raw.decode())


def team(id_: str, key: str, visibility: str) -> dict[str, Any]:
    return {"id": id_, "key": key, "name": key.title(), "visibility": visibility}


def user(id_: str, email: str, *, teams: list[str], guest: bool = False, **more: Any) -> dict:
    return {
        "id": id_,
        "email": email,
        "name": id_,
        "displayName": id_,
        "active": True,
        "app": False,
        "guest": guest,
        "canAccessAnyPublicTeam": not guest,
        "teams": {"nodes": [{"id": t} for t in teams]},
    } | more


STATES = [
    {"id": "s-todo", "name": "Todo", "type": "unstarted", "position": 1.0},
    {"id": "s-done", "name": "Done", "type": "completed", "position": 3.0},
    {"id": "s-fixed", "name": "Fixed", "type": "completed", "position": 2.0},
]


@dataclass
class Request:
    who: str  # the token's owner: the app's client id, or the key
    operation: str
    variables: dict[str, Any]


@dataclass
class FakeLinear:
    """One workspace: teams PUB (public), SEC (private) and SUB (restricted, in SEC); issues
    PUB-1, SEC-1 and SUB-1; alice in SEC, bob in no team, gus a guest in PUB."""

    teams: dict[str, dict[str, Any]] = field(
        default_factory=lambda: {
            "t-pub": team("t-pub", "PUB", "public"),
            "t-sec": team("t-sec", "SEC", "private"),
            "t-sub": team("t-sub", "SUB", "restricted"),
            "t-ops": team("t-ops", "OPS", "public"),
        }
    )
    people: list[dict[str, Any]] = field(
        default_factory=lambda: [
            user("u-alice", "alice@acme.test", teams=["t-sec"]),
            user("u-bob", "bob@acme.test", teams=[]),
            user("u-gus", "gus@partner.test", teams=["t-pub"], guest=True),
            user("u-gone", "gone@acme.test", teams=["t-sec"], active=False),
        ]
    )
    issues: dict[str, dict[str, Any]] = field(default_factory=dict)
    seen: list[Request] = field(default_factory=list)
    tokens: list[tuple[str, str]] = field(default_factory=list)  # client id, scope
    refuse: dict[str, httpx.Response] = field(default_factory=dict)  # operation → answer
    keep_state: bool = False  # ignores a state change, as a team's settings may

    def __post_init__(self) -> None:
        for n, key in enumerate(("PUB", "SEC", "SUB", "OPS")):
            self.add_issue(f"{key}-1", f"t-{key.lower()}", title=f"Printer jam {n}")

    def add_issue(self, identifier: str, team_id: str, **more: Any) -> dict[str, Any]:
        issue = {
            "id": f"i-{identifier.lower()}",
            "identifier": identifier,
            "url": f"https://linear.test/acme/issue/{identifier}",
            "title": "An issue",
            "updatedAt": "2026-11-02T00:00:00.000Z",
            "createdAt": "2026-11-01T00:00:00.000Z",
            "priorityLabel": "High",
            "priority": 2.0,
            "state": STATES[0],
            "team": self.teams[team_id],
            "assignee": None,
            "description": "It jams.",
            "creator": {"name": "bob"},
            "comments": {"nodes": []},
            "relations": {"nodes": []},
            "inverseRelations": {"nodes": []},
        } | more
        self.issues[identifier] = issue
        return issue

    def ops(self, who: str | None = None) -> list[str]:
        return [r.operation for r in self.seen if who is None or r.who == who]

    def writes(self) -> list[Request]:
        mutations = {"Create", "Comment", "Relate", "Update"}
        return [r for r in self.seen if r.operation in mutations]

    # The fake's resolvers: graphql-core calls a callable field with its arguments.

    def _users(self, _info: Any, filter: dict, **_: Any) -> dict:
        def match(u: dict[str, Any], f: dict[str, Any]) -> bool:
            if "email" in f and u["email"].lower() != f["email"]["eqIgnoreCase"].lower():
                return False
            if (
                "displayName" in f
                and u["displayName"].lower() != f["displayName"]["eqIgnoreCase"].lower()
            ):
                return False
            if "active" in f and u["active"] != f["active"]["eq"]:
                return False
            if "app" in f and u["app"] != f["app"]["eq"]:
                return False
            return "or" not in f or any(match(u, alt) for alt in f["or"])

        return {"nodes": [u for u in self.people if match(u, filter)]}

    def _issue(self, _info: Any, id: str) -> dict:
        for issue in self.issues.values():  # by identifier or UUID, as Linear finds them
            if id.upper() == issue["identifier"] or id == issue["id"]:
                return issue
        raise LookupError("Entity not found")

    def _filtered(self, filter: dict | None, term: str = "") -> list[dict]:
        filter = filter or {}
        out = [i for i in self.issues.values() if term.lower() in i["title"].lower()]
        if "team" in filter:
            key = filter["team"]["key"]["eqIgnoreCase"].upper()
            out = [i for i in out if i["team"]["key"] == key]
        if "state" in filter:
            out = [i for i in out if i["state"]["type"] not in filter["state"]["type"]["nin"]]
        return out

    def _create(self, _info: Any, input: dict) -> dict:
        made = self.add_issue(
            f"{self.teams[input['teamId']]['key']}-{len(self.issues) + 1}",
            input["teamId"],
            title=input["title"],
            description=input.get("description"),
        )
        return {"success": True, "issue": made}

    def _update(self, _info: Any, id: str, input: dict) -> dict:
        issue = next(i for i in self.issues.values() if i["id"] == id)
        if "stateId" in input and not self.keep_state:
            issue["state"] = next(s for s in STATES if s["id"] == input["stateId"])
        if "title" in input:
            issue["title"] = input["title"]
        if "priority" in input:
            issue["priority"] = float(input["priority"])
        if "assigneeId" in input:
            issue["assignee"] = next(u for u in self.people if u["id"] == input["assigneeId"])
        return {"success": True, "issue": issue}

    def root(self) -> dict[str, Any]:
        return {
            "users": self._users,
            "viewer": {"id": "app-1", "name": "Coworkers", "displayName": "coworkers", "app": True},
            "teams": lambda _i, filter, **_: {
                "nodes": [
                    t
                    for t in self.teams.values()
                    if t["key"] == filter["key"]["eqIgnoreCase"].upper()
                ]
            },
            "issue": self._issue,
            "searchIssues": lambda _i, term, filter=None, **_: {
                "nodes": self._filtered(filter, term)
            },
            "issues": lambda _i, filter=None, **_: {"nodes": self._filtered(filter)},
            "team": lambda _i, id: self.teams[id] | {"states": {"nodes": STATES}},
            "issueCreate": self._create,
            "commentCreate": lambda _i, input: {"success": True, "comment": {"id": "c-1"}},
            "issueRelationCreate": lambda _i, input, **_: {
                "success": True,
                "issueRelation": {"id": "r-1", "type": input["type"]},
            },
            "issueUpdate": self._update,
        }

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/oauth/token":
            form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
            basic = request.headers["Authorization"].removeprefix("Basic ")
            client_id, secret = base64.b64decode(basic).decode().split(":", 1)
            assert form["grant_type"] == "client_credentials"
            if secret != f"{client_id}-secret":
                return httpx.Response(400, json={"error": "invalid_client"})
            self.tokens.append((client_id, form["scope"]))
            return httpx.Response(
                200, json={"access_token": f"tok-{client_id}", "expires_in": 2591999}
            )
        assert request.url.path == "/graphql", request.url.path
        body = json.loads(request.content)
        document = parse(body["query"])
        errors = validate(schema(), document)
        assert not errors, [e.message for e in errors]
        op = document.definitions[0]
        assert isinstance(op, OperationDefinitionNode) and op.name is not None
        operation = op.name.value
        who = request.headers["Authorization"].removeprefix("Bearer ").removeprefix("tok-")
        self.seen.append(Request(who, operation, body.get("variables") or {}))
        if operation in self.refuse:
            return self.refuse[operation]
        result = execute_sync(
            schema(), document, root_value=self.root(), variable_values=body.get("variables")
        )
        answer: dict[str, Any] = {"data": result.data}
        if result.errors:
            answer["errors"] = [{"message": e.message} for e in result.errors]
        return httpx.Response(200, json=answer)


PLATFORM = json.dumps({"client_id": "platform", "client_secret": "platform-secret"})
BOT = json.dumps({"client_id": "help-bot-app", "client_secret": "help-bot-app-secret"})
ALICE = {"act_as": "alice@acme.test", "requester": "alice", "agent": "help-bot", "bot": "help-bot"}
BOB = ALICE | {"act_as": "bob@acme.test", "requester": "bob"}
GUS = ALICE | {"act_as": "gus@partner.test", "requester": "gus"}
BOT_RUN = {"act_as": "help-bot", "agent": "standup", "bot": "help-bot", "as_bot": True}
RISK_CLASSES = {"read", "write", "hard_write", "external"}
READS = {"Person", "IssueTeam", "Issue", "Team", "Search", "List", "States", "Assignee"}


def _server(linear: FakeLinear, *, bots: bool = True) -> Any:
    return build_server(
        "https://api.linear.test",
        PLATFORM,
        bot_credentials={"help-bot": ("help-bot", BOT)} if bots else {},
        transport=httpx.MockTransport(linear),
    )


async def _call(server: Any, tool: str, args: dict[str, Any], meta: dict | None = ALICE) -> Any:
    async with Client(server) as client:
        result = await client.call_tool(tool, args, meta=meta)
    content = result.structured_content or {}
    return content.get("result", content)


def test_every_document_is_one_linear_accepts() -> None:
    for name, document in queries.ALL.items():
        errors = validate(schema(), parse(document))
        assert not errors, (name, [e.message for e in errors])


async def test_every_tool_declares_a_risk_class() -> None:
    async with Client(_server(FakeLinear())) as client:
        tools = await client.list_tools()
    assert {t.name for t in tools} == set(RISKS)
    for t in tools:
        assert (t.meta or {}).get("risk") in RISK_CLASSES, t.name


@pytest.mark.parametrize("meta", [None, {"agent": "help-bot"}, {"act_as": " ", "agent": "x"}])
async def test_a_call_without_a_requester_never_reaches_linear(meta: dict | None) -> None:
    linear = FakeLinear()
    with pytest.raises(ToolError, match="only acts for a named requester"):
        await _call(_server(linear), "get_issue", {"issue_id": "PUB-1"}, meta=meta)
    assert linear.seen == []


@pytest.mark.parametrize(
    ("visibility", "member", "sees_public", "sees"),
    [
        ("public", False, True, True),  # every member sees a public team
        ("public", False, False, False),  # a guest only the teams they're in
        ("public", True, False, True),
        ("private", False, True, False),
        ("private", True, True, True),
        ("restricted", False, True, False),  # inside a private team: its own members only
        ("restricted", True, True, True),
        (None, False, True, False),  # anything unknown counts as private
    ],
)
def test_who_sees_a_team(
    visibility: str | None, member: bool, sees_public: bool, sees: bool
) -> None:
    assert access.may_see(visibility, member=member, sees_public=sees_public) is sees


@pytest.mark.parametrize(
    ("meta", "issue", "audience"),
    [
        (ALICE, "SEC-1", "restricted"),  # her private team
        (BOB, "SEC-1", None),  # not in it
        (BOB, "PUB-1", "public"),
        (GUS, "PUB-1", "public"),  # a guest in the team
        (GUS, "SUB-1", None),
        (GUS, "OPS-1", None),  # a public team a guest isn't in
        (ALICE, "SUB-1", None),  # in the private team, not in its sub-team
    ],
)
async def test_an_issue_is_read_only_by_whom_its_team_lets(
    meta: dict, issue: str, audience: str | None
) -> None:
    linear = FakeLinear()
    if audience:
        got = await _call(_server(linear), "get_issue", {"issue_id": issue}, meta=meta)
        assert (got["id"], got["audience"]) == (issue, audience)
    else:
        with pytest.raises(ToolError, match="wasn't found, or the requester can't see it"):
            await _call(_server(linear), "get_issue", {"issue_id": issue}, meta=meta)
    assert set(linear.ops()) <= READS and {r.who for r in linear.seen} == {"platform"}


async def test_a_disabled_or_unknown_account_reads_nothing() -> None:
    linear = FakeLinear()
    for who in ("gone@acme.test", "nobody@acme.test"):
        with pytest.raises(ToolError, match="no active Linear account"):
            await _call(
                _server(linear), "get_issue", {"issue_id": "PUB-1"}, ALICE | {"act_as": who}
            )


async def test_search_and_links_leave_out_what_the_requester_cant_see() -> None:
    linear = FakeLinear()
    linear.issues["PUB-1"]["relations"] = {
        "nodes": [
            {"type": "related", "relatedIssue": linear.issues["SEC-1"]},
            {"type": "duplicate", "relatedIssue": linear.issues["SUB-1"]},
        ]
    }
    found = await _call(_server(linear), "search_issues", {"query": "jam"}, meta=BOB)
    assert [i["id"] for i in found] == ["PUB-1", "OPS-1"]  # the public teams'; not SEC or SUB
    got = await _call(_server(linear), "get_issue", {"issue_id": "PUB-1"}, meta=BOB)
    assert got["related"] == []
    got = await _call(_server(linear), "get_issue", {"issue_id": "PUB-1"}, meta=ALICE)
    assert [(r["relation"], r["id"]) for r in got["related"]] == [("relates", "SEC-1")]


async def test_a_write_is_the_bots_and_names_the_requester() -> None:
    linear = FakeLinear()
    await _call(_server(linear), "add_comment", {"issue_id": "SEC-1", "text": "Seen it."})
    (write,) = linear.writes()
    assert write.who == "help-bot-app"
    body = write.variables["input"]["body"]
    assert body == "Seen it.\n\n(for alice via the agent help-bot)"
    assert "@" not in body  # an @ could mention someone in Linear
    # The platform's app only ever asks to read; a bot's app reads and writes.
    assert set(linear.tokens) == {("platform", "read"), ("help-bot-app", "read,write")}


@pytest.mark.parametrize(
    ("tool", "args"),
    [
        ("create_issue", {"project": "SEC", "subject": "S", "description": "D"}),
        ("add_comment", {"issue_id": "SEC-1", "text": "T"}),
        ("link_issues", {"issue_id": "PUB-1", "other_id": "SEC-1"}),
        ("close_issue", {"issue_id": "SEC-1"}),
        ("update_issue", {"issue_id": "SEC-1", "priority": "Low"}),
    ],
)
async def test_a_write_the_requester_may_not_make_never_reaches_linear(
    tool: str, args: dict[str, Any]
) -> None:
    linear = FakeLinear()
    with pytest.raises(ToolError, match="wasn't found, or the requester can't see it"):
        await _call(_server(linear), tool, args, meta=BOB)
    assert linear.writes() == []


async def test_a_bot_without_an_app_writes_nothing() -> None:
    linear = FakeLinear()
    with pytest.raises(ToolError, match="no Linear app to write with"):
        await _call(_server(linear, bots=False), "add_comment", {"issue_id": "SEC-1", "text": "T"})
    assert linear.writes() == []


async def test_a_bots_own_run_reads_and_writes_with_its_app_alone() -> None:
    """D40: Linear applies the team access the bot's app was given; no one is checked."""
    linear = FakeLinear()
    args = {"project": "SEC", "subject": "Standup", "description": "Notes"}
    got = await _call(_server(linear), "create_issue", args, meta=BOT_RUN)
    assert got["project"] == "SEC"
    assert {r.who for r in linear.seen} == {"help-bot-app"}
    assert "Person" not in linear.ops()
    assert (
        linear.writes()[0].variables["input"]["description"] == "Notes\n\n(via the agent standup)"
    )


@pytest.mark.parametrize(
    ("relation", "existing", "refused"),
    [
        ("duplicates", None, "marking a duplicate closes the issue"),  # it'd close unasked
        ("relates", "blocks", r"already linked \(blocks\)"),  # Linear would replace it
    ],
)
async def test_a_link_that_would_close_or_replace_is_refused(
    relation: str, existing: str | None, refused: str
) -> None:
    linear = FakeLinear()
    if existing:
        linear.issues["PUB-1"]["inverseRelations"] = {
            "nodes": [{"type": existing, "issue": linear.issues["SEC-1"]}]
        }
    args = {"issue_id": "SEC-1", "other_id": "PUB-1", "relation": relation}
    if existing:
        args = {"issue_id": "PUB-1", "other_id": "SEC-1", "relation": relation}
    with pytest.raises(ToolError, match=refused):
        await _call(_server(linear), "link_issues", args)
    assert linear.writes() == []


async def test_closing_moves_to_the_first_completed_status_with_a_comment() -> None:
    linear = FakeLinear()
    got = await _call(_server(linear), "close_issue", {"issue_id": "SEC-1"})
    assert got["status"] == "Fixed"  # the lowest-placed completed status
    update, comment = linear.writes()  # the comment only once it's closed
    assert comment.variables["input"]["body"] == "Closed.\n\n(for alice via the agent help-bot)"
    assert update.variables["input"] == {"stateId": "s-fixed"}


async def test_a_change_linear_left_out_is_reported() -> None:
    linear = FakeLinear(keep_state=True)
    with pytest.raises(ToolError, match="didn't change status on issue SEC-1"):
        await _call(_server(linear), "update_issue", {"issue_id": "SEC-1", "status": "Done"})
    assert [w.operation for w in linear.writes()] == ["Update"]  # no comment saying it did


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        (
            httpx.Response(429, json={"errors": [{"extensions": {"code": "RATELIMITED"}}]}),
            "rate limit",
        ),
        (httpx.Response(401, json={}), "refused the platform's credential"),
        (httpx.Response(200, json={"errors": [{"message": "Entity not found"}]}), "wasn't found"),
        (httpx.Response(502, text="Bad gateway"), "HTTP 502"),
    ],
)
async def test_linears_refusals_reveal_nothing(answer: httpx.Response, message: str) -> None:
    linear = FakeLinear(refuse={"Issue": answer})
    with pytest.raises(ToolError, match=message):
        await _call(_server(linear), "get_issue", {"issue_id": "PUB-1"})


async def test_every_tools_documents_are_linears_own() -> None:
    """Each tool once, as someone Linear lets do everything: every document the fake ran was
    validated and executed against Linear's schema, and together they use every document but
    the connector's own (``VIEWER``)."""
    linear = FakeLinear()
    linear.people[0]["teams"]["nodes"] += [{"id": "t-pub"}, {"id": "t-sub"}]
    server = _server(linear)
    calls = [
        ("search_issues", {"query": "jam", "project": "PUB", "open_only": False}),
        ("search_issues", {"project": "SEC"}),
        ("get_issue", {"issue_id": "SEC-1"}),
        ("create_issue", {"project": "SUB", "subject": "S", "description": "D", "tracker": "Bug"}),
        ("add_comment", {"issue_id": "SEC-1", "text": "Hi"}),
        ("link_issues", {"issue_id": "SEC-1", "other_id": "PUB-1"}),
        ("update_issue", {"issue_id": "SEC-1", "priority": "Urgent", "assignee": "u-bob"}),
        ("close_issue", {"issue_id": "PUB-1", "comment": "Fixed in 1.2"}),
    ]
    for tool, args in calls:
        await _call(server, tool, args)
    documents = {name.title().replace("_", "") for name in queries.ALL} - {"Viewer"}
    assert set(linear.ops()) == documents
