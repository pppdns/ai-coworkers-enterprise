"""``build_server``: the FastMCP server with the Linear tools and their risk classes (R19).

Linear can't act as another user, so this server is ``checked`` (D42): it reads with the
platform's own Linear app, decides from the requester's teams what they may see (``access``),
and writes with the agent's bot's own app (D40), so Linear shows the bot as the author and the
text names the requester. A run nobody asked for (``as_bot``) reads and writes with the bot's
app alone, so Linear applies the team access its app was given.

The tools are the tickets type's (D31), with Redmine's names and arguments: a ``project`` is a
team's key (``ENG``), and an ``issue_id`` an issue's identifier (``ENG-12``). The requester is
known by their Linear account's email (D38). Built from Linear's GraphQL schema; what R19b must
check live is marked ``R19b:``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Annotated, Any, Literal, Self

import httpx
from fastmcp import Context, FastMCP
from fastmcp.exceptions import ToolError
from pydantic import Field

from coworkers_mcp_linear import access, queries
from coworkers_mcp_linear.auth import READ, WRITE, AuthError, auth_for

# The risk class each tool declares in its MCP metadata (M10), as Redmine's server does.
RISKS = {
    "search_issues": "read",
    "get_issue": "read",
    "create_issue": "write",
    "add_comment": "write",
    "link_issues": "write",
    "close_issue": "hard_write",
    "update_issue": "hard_write",
}
Audience = Literal["public", "restricted"]
Tracker = Literal["Bug", "Feature", "Support"]
Relation = Literal["relates", "duplicates"]
IssueId = Annotated[
    str, Field(pattern=r"^[A-Za-z][A-Za-z0-9_]*-\d+$", description="An identifier, e.g. ENG-12")
]
Project = Annotated[str, Field(pattern=r"^[A-Za-z0-9_]+$", description="A team key, e.g. ENG")]
# Linear's relation types, as the tickets type names them from each side.
_FROM = {"related": "relates", "duplicate": "duplicates", "blocks": "blocks", "similar": "similar"}
_TO = {"related": "relates", "duplicate": "duplicated by", "blocks": "blocked by"}
# Linear's priorities by name; Normal is Redmine's word for Medium.
PRIORITIES = {"no priority": 0, "urgent": 1, "high": 2, "medium": 3, "normal": 3, "low": 4}
DONE = ["completed", "canceled", "duplicate"]  # state types that aren't open


@dataclass(frozen=True)
class Person:
    """What Linear says about the requester, for ``access``."""

    sees_public: bool
    teams: frozenset[str]


def _name(user: dict[str, Any] | None) -> str | None:
    return user.get("name") if user else None


class _Linear:
    """One call's view of Linear. ``reader`` is the platform's app, or in a bot's own run the
    bot's; ``writer`` the bot's app, by name. With ``checks``, the requester (``act_as``, their
    Linear email) must be allowed each step before it's taken."""

    def __init__(
        self,
        base_url: str,
        reader: httpx.Auth,
        writer: tuple[str, httpx.Auth | None],
        act_as: str | None,
        *,
        checks: bool,
        transport: httpx.AsyncBaseTransport | None,
    ) -> None:
        self.act_as = act_as
        self.checks = checks
        self._bot, self._writer = writer
        self._reader = reader
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"), transport=transport, timeout=20.0
        )
        self._person: Person | None = None

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._client.aclose()

    async def gql(
        self, query: str, variables: Mapping[str, Any], *, what: str, write: bool = False
    ) -> dict[str, Any]:
        """The answer's ``data``, or a ToolError that reveals nothing the requester can't see:
        Linear answers a missing issue and one its caller can't see with the same error."""
        auth = self._reader
        if write:
            if self._writer is None:
                raise ToolError(
                    f"the bot {self._bot} has no Linear app to write with; an admin adds it to "
                    "the connector's BOT_APPS"
                )
            auth = self._writer
        try:
            resp = await self._client.post(
                "/graphql", json={"query": query, "variables": dict(variables)}, auth=auth
            )
        except AuthError as e:
            raise ToolError(str(e)) from None
        except httpx.HTTPError:
            raise ToolError("Linear didn't answer; try again later") from None
        try:
            body = resp.json()
        except ValueError:
            body = None
        errors = (body or {}).get("errors") if isinstance(body, dict) else None
        codes = {((e or {}).get("extensions") or {}).get("code") for e in errors or []}
        # R19b: Linear's rate limit answers 429 with RATELIMITED (developers/rate-limiting).
        if resp.status_code == 429 or "RATELIMITED" in codes:
            raise ToolError("Linear's rate limit was reached; try again later")
        if resp.status_code == 401:
            whose = f"the bot {self._bot}'s app" if write else "the platform's credential"
            raise ToolError(f"Linear refused {whose}")
        if errors:
            # R19b: the error for an issue the caller can't see isn't documented; any error on
            # a read is "not found", so nothing is told apart.
            if write:
                message = str((errors[0] or {}).get("message") or "invalid request")
                raise ToolError(f"Linear refused the bot {self._bot} on {what}: {message}")
            raise ToolError(f"{what} wasn't found, or the requester can't see it")
        if resp.status_code != 200 or not isinstance(body, dict) or body.get("data") is None:
            raise ToolError(f"Linear answered with HTTP {resp.status_code}")
        return body["data"]

    async def person(self) -> Person:
        """The requester, from Linear (once per call): one active account, not an app."""
        if self._person is None:
            data = await self.gql(queries.PERSON, {"email": self.act_as}, what="the requester")
            found = [u for u in data["users"]["nodes"] if not u.get("app")]
            if len(found) != 1 or not found[0].get("active"):
                raise ToolError("the requester has no active Linear account")
            teams = (found[0].get("teams") or {}).get("nodes") or []
            self._person = Person(
                # A guest never sees a team they aren't in, whatever else Linear says.
                sees_public=bool(found[0].get("canAccessAnyPublicTeam"))
                and not found[0].get("guest"),
                teams=frozenset(t["id"] for t in teams),
            )
        return self._person

    async def may_see(self, team: Mapping[str, Any] | None) -> bool:
        if not self.checks:
            return True
        if not team:
            return False
        person = await self.person()
        return access.may_see(
            team.get("visibility"),
            member=team.get("id") in person.teams,
            sees_public=person.sees_public,
        )

    async def check(self, team: Mapping[str, Any] | None, *, what: str) -> None:
        """Refuse unless the requester sees the team; everyone who does may write there."""
        if not await self.may_see(team):
            raise ToolError(f"{what} wasn't found, or the requester can't see it")

    async def issue_team(self, issue_id: str) -> dict[str, Any]:
        """An issue's id and team, once the requester may work on it."""
        what = f"issue {issue_id}"
        found = (await self.gql(queries.ISSUE_TEAM, {"id": issue_id}, what=what))["issue"]
        await self.check(found.get("team"), what=what)
        return found


def summary(issue: Mapping[str, Any]) -> dict[str, Any]:
    """An issue as the tickets type lists it (Redmine's fields)."""
    team = issue.get("team") or {}
    return {
        "audience": access.audience(team.get("visibility")),
        "id": issue.get("identifier"),
        "url": issue.get("url"),
        "project": team.get("key"),
        "tracker": None,
        "status": (issue.get("state") or {}).get("name"),
        "subject": issue.get("title"),
        "assigned_to": _name(issue.get("assignee")),
        "updated_on": issue.get("updatedAt"),
    }


def build_server(
    base_url: str,
    token: str,
    *,
    public_url: str | None = None,
    bot_credentials: Mapping[str, tuple[str, str]] | None = None,
    read_only: bool = False,
    own_account: bool = False,
    transport: httpx.AsyncBaseTransport | None = None,
) -> FastMCP:
    """The Linear MCP server.

    - ``base_url`` is Linear's API (``https://api.linear.app``); ``token`` the platform app's
      stored credential (``auth.App`` as JSON), or a personal API key used as it is.
    - ``bot_credentials``: bot → its account (its name) and its app's credential (D40, R19).
    - ``read_only`` registers only the read tools.
    - Without ``own_account``, a call that names no requester is refused. With it (the coding
      agents' stdio mode), it reads as the key's account with no check of its own.
    - ``transport`` replaces the HTTP transport, for tests.
    """
    del public_url  # Linear's answers carry their own links
    server = FastMCP("linear", mask_error_details=True)
    auths: dict[tuple[str, str], httpx.Auth] = {}

    def auth(credential: str, scope: str) -> httpx.Auth:
        """One auth per credential for the server's life, so its tokens are reused."""
        if (credential, scope) not in auths:
            auths[credential, scope] = auth_for(credential, base_url, scope, transport=transport)
        return auths[credential, scope]

    def meta_of(ctx: Context) -> dict[str, Any]:
        return dict(ctx.request_context.meta or {}) if ctx.request_context else {}

    def linear(ctx: Context) -> _Linear:
        meta = meta_of(ctx)
        act_as = meta.get("act_as")
        if not (isinstance(act_as, str) and act_as.strip()):
            act_as = None
        if act_as is None and not own_account:
            raise ToolError("this server only acts for a named requester")
        bot = str(meta.get("bot") or "")
        found = (bot_credentials or {}).get(bot)
        writer = auth(found[1], WRITE) if found else None
        if meta.get("as_bot") is True:
            # A bot's own run (D40): its app reads and writes; Linear applies its team access.
            if writer is None:
                raise ToolError(f"the bot {bot} has no Linear app; an admin adds it to BOT_APPS")
            return _Linear(
                base_url, writer, (bot, writer), act_as, checks=False, transport=transport
            )
        return _Linear(
            base_url,
            auth(token, READ),
            (bot, writer),
            act_as,
            checks=act_as is not None,
            transport=transport,
        )

    def credit(ctx: Context) -> str:
        """Names the agent and the person it wrote for (S12, D40), without an @."""
        meta = meta_of(ctx)
        agent = meta.get("agent") or "an agent"
        person = None if meta.get("as_bot") else meta.get("requester") or meta.get("act_as")
        return (
            f"\n\n(for {person} via the agent {agent})"
            if person
            else f"\n\n(via the agent {agent})"
        )

    def tool(name: str, *, title: str) -> Any:
        risk = RISKS[name]
        return server.tool(
            name=name,
            meta={"risk": risk},
            annotations={"title": title, "readOnlyHint": risk == "read"},
        )

    async def comment_on(lin: _Linear, issue: Mapping[str, Any], text: str, what: str) -> None:
        await lin.gql(
            queries.COMMENT,
            {"input": {"issueId": issue["id"], "body": text}},
            what=what,
            write=True,
        )

    @tool("search_issues", title="Search tickets")
    async def search_issues(
        ctx: Context,
        query: Annotated[
            str | None,
            Field(min_length=1, description="Words in the title, text or comments"),
        ] = None,
        project: Annotated[str | None, Field(description="A team key, e.g. ENG")] = None,
        open_only: bool = True,
        limit: Annotated[int, Field(ge=1, le=50)] = 20,
    ) -> list[dict[str, Any]]:
        """Search the issues the requester can see. Without words, every issue in ``project``,
        most recently updated first, such as its open ones for a digest."""
        if query is None and project is None:
            raise ToolError("give words to search for, a project, or both")
        where: dict[str, Any] = {}
        if project is not None:
            where["team"] = {"key": {"eqIgnoreCase": project}}
        if open_only:
            where["state"] = {"type": {"nin": DONE}}
        first = min(limit * 2, 50)  # room for what the requester can't see
        async with linear(ctx) as lin:
            what = f"project {project}" if project else "the search"
            if query is not None:
                # R19b: searchIssues is limited to 30 calls a minute (its schema description).
                data = await lin.gql(
                    queries.SEARCH, {"term": query, "filter": where, "first": first}, what=what
                )
                nodes = data["searchIssues"]["nodes"]
            else:
                # R19b: that orderBy updatedAt lists the latest first.
                data = await lin.gql(queries.LIST, {"filter": where, "first": first}, what=what)
                nodes = data["issues"]["nodes"]
            out = []
            for issue in nodes:
                if await lin.may_see(issue.get("team")):  # not theirs to see: left out, unnamed
                    out.append(summary(issue))
                if len(out) == limit:
                    break
            return out

    @tool("get_issue", title="Read a ticket")
    async def get_issue(issue_id: IssueId, ctx: Context) -> dict[str, Any]:
        """One issue with its description, comments and related issues."""
        what = f"issue {issue_id}"
        async with linear(ctx) as lin:
            issue = (await lin.gql(queries.ISSUE, {"id": issue_id}, what=what))["issue"]
            await lin.check(issue.get("team"), what=what)
            related = []
            for side, names, key in (
                ("relations", _FROM, "relatedIssue"),
                ("inverseRelations", _TO, "issue"),
            ):
                for rel in (issue.get(side) or {}).get("nodes") or []:
                    other = rel.get(key) or {}
                    if await lin.may_see(other.get("team")):  # never name what they can't see
                        kind = str(rel.get("type"))
                        related.append(
                            {
                                "relation": names.get(kind, kind),
                                "id": other.get("identifier"),
                                "url": other.get("url"),
                            }
                        )
        comments = (issue.get("comments") or {}).get("nodes") or []
        return summary(issue) | {
            "priority": issue.get("priorityLabel"),
            "author": _name(issue.get("creator")),
            "created_on": issue.get("createdAt"),
            "description": issue.get("description") or "",
            "comments": [
                {
                    "by": _name(c.get("user")) or _name(c.get("botActor")),
                    "on": c.get("createdAt"),
                    "text": c.get("body"),
                }
                for c in sorted(comments, key=lambda c: str(c.get("createdAt")))
            ],
            "related": related,
        }

    if read_only:
        return server

    @tool("create_issue", title="File a ticket")
    async def create_issue(
        project: Project,
        subject: Annotated[str, Field(min_length=1, max_length=255)],
        description: str,
        ctx: Context,
        tracker: Tracker | None = None,
    ) -> dict[str, Any]:
        """File an issue in a team for the requester, as the agent's bot. Easy to undo: it can
        be closed. Linear has no trackers, so ``tracker`` is left out and said so."""
        what = f"project {project}"
        async with linear(ctx) as lin:
            teams = (await lin.gql(queries.TEAM, {"key": project}, what=what))["teams"]["nodes"]
            if len(teams) != 1:
                raise ToolError(f"{what} wasn't found, or the requester can't see it")
            await lin.check(teams[0], what=what)
            # R19b: that Linear shows the bot's app as the issue's creator.
            created = await lin.gql(
                queries.CREATE,
                {
                    "input": {
                        "teamId": teams[0]["id"],
                        "title": subject,
                        "description": description + credit(ctx),
                    }
                },
                what=what,
                write=True,
            )
        issue = created["issueCreate"].get("issue")
        if not created["issueCreate"].get("success") or not issue:
            raise ToolError(f"Linear didn't file the issue in {what}")
        return summary(issue) | ({"ignored": ["tracker"]} if tracker else {})

    @tool("add_comment", title="Comment on a ticket")
    async def add_comment(
        issue_id: IssueId, text: Annotated[str, Field(min_length=1)], ctx: Context
    ) -> dict[str, Any]:
        """Add a comment to an issue for the requester, as the agent's bot."""
        what = f"issue {issue_id}"
        async with linear(ctx) as lin:
            issue = await lin.issue_team(issue_id)
            await comment_on(lin, issue, text + credit(ctx), what)
        # Nothing read from the issue comes back but its link, so the result reveals nothing.
        return {"audience": "public", "id": issue_id, "url": issue.get("url"), "commented": True}

    @tool("link_issues", title="Link two tickets")
    async def link_issues(
        issue_id: IssueId,
        other_id: IssueId,
        ctx: Context,
        relation: Annotated[
            Relation,
            Field(description="relates; Linear refuses duplicates here, since it closes the issue"),
        ] = "relates",
    ) -> dict[str, Any]:
        """Link an issue to another for the requester, as the agent's bot, such as a report to
        the known bug it's about. Easy to undo: the link can be removed. Only ``relates``: in
        Linear a duplicate link closes the issue, which needs ``close_issue`` and its approval."""
        if relation != "relates":
            # R19b: a duplicate relation closes the source as a duplicate (its schema notes).
            raise ToolError(
                "in Linear, marking a duplicate closes the issue: link them as relates, and close "
                "it with close_issue"
            )
        if issue_id.upper() == other_id.upper():
            raise ToolError("an issue can't be linked to itself")
        async with linear(ctx) as lin:
            issue = await lin.issue_team(issue_id)
            other = await lin.issue_team(other_id)
            # Linear replaces another relation between the pair: never here. R19b: from
            # issueRelationCreate's schema description; the first 50 relations each way are read.
            links = await lin.gql(queries.LINKS, {"id": issue["id"]}, what=f"issue {issue_id}")
            pairs = [
                (rel.get("type"), (rel.get(key) or {}).get("id"))
                for side, key in (("relations", "relatedIssue"), ("inverseRelations", "issue"))
                for rel in ((links["issue"].get(side) or {}).get("nodes") or [])
            ]
            kinds = {kind for kind, found in pairs if found == other["id"]} - {"related"}
            if kinds:
                raise ToolError(
                    f"{issue_id} and {other_id} are already linked ({', '.join(sorted(kinds))}); "
                    "change that in Linear"
                )
            made = await lin.gql(
                queries.RELATE,
                {
                    "input": {
                        "issueId": issue["id"],
                        "relatedIssueId": other["id"],
                        "type": "related",
                    }
                },
                what=f"issue {issue_id} or {other_id}",
                write=True,
            )
        # Nothing read from either issue comes back but their links.
        return {
            "audience": "public",
            "relation_id": made["issueRelationCreate"]["issueRelation"]["id"],
            "id": issue_id,
            "url": issue.get("url"),
            "relation": relation,
            "other_id": other_id,
            "other_url": other.get("url"),
        }

    async def states(lin: _Linear, team: Mapping[str, Any], what: str) -> list[dict[str, Any]]:
        data = await lin.gql(queries.STATES, {"team": team["id"]}, what=what)
        return data["team"]["states"]["nodes"]

    async def update(
        lin: _Linear, issue: Mapping[str, Any], change: dict[str, Any], what: str
    ) -> dict[str, Any]:
        done = await lin.gql(
            queries.UPDATE, {"id": issue["id"], "input": change}, what=what, write=True
        )
        after = done["issueUpdate"].get("issue")
        if not done["issueUpdate"].get("success") or not after:
            raise ToolError(f"Linear didn't change {what}")
        return after

    @tool("close_issue", title="Close a ticket")
    async def close_issue(issue_id: IssueId, ctx: Context, comment: str = "") -> dict[str, Any]:
        """Close an issue for the requester, as the agent's bot, with a closing comment: it moves
        to its team's first completed status."""
        what = f"issue {issue_id}"
        async with linear(ctx) as lin:
            issue = await lin.issue_team(issue_id)
            completed = [
                s for s in await states(lin, issue["team"], what) if s["type"] == "completed"
            ]
            if not completed:
                raise ToolError(f"Linear's team {issue['team'].get('key')} has no completed status")
            status = min(completed, key=lambda s: float(s.get("position") or 0))
            after = await update(lin, issue, {"stateId": status["id"]}, what)
            if (after.get("state") or {}).get("type") != "completed":
                raise ToolError(f"Linear didn't close {what}")
            # After the change, so a comment never reports what didn't happen.
            await comment_on(lin, issue, (comment or "Closed.") + credit(ctx), what)
        return summary(after)

    @tool("update_issue", title="Change a ticket")
    async def update_issue(
        issue_id: IssueId,
        ctx: Context,
        subject: Annotated[str | None, Field(max_length=255)] = None,
        description: str | None = None,
        status: Annotated[str | None, Field(description="A status name, e.g. In Progress")] = None,
        assignee: Annotated[
            str | None, Field(description="Their email or Linear name, e.g. jane.doe")
        ] = None,
        priority: Annotated[
            str | None, Field(description="Urgent, High, Medium, Low or No priority")
        ] = None,
        comment: str = "",
    ) -> dict[str, Any]:
        """Change an issue's fields for the requester, as the agent's bot; only the fields given
        change, and a comment records who asked."""
        what = f"issue {issue_id}"
        change: dict[str, Any] = {}
        async with linear(ctx) as lin:
            issue = await lin.issue_team(issue_id)
            if subject is not None:
                change["title"] = subject
            if description is not None:
                change["description"] = description
            if status is not None:
                ids = [
                    s["id"]
                    for s in await states(lin, issue["team"], what)
                    if s["name"].casefold() == status.casefold()
                ]
                if not ids:
                    raise ToolError(
                        f"Linear's team {issue['team'].get('key')} has no status {status}"
                    )
                change["stateId"] = ids[0]
            if priority is not None:
                if priority.casefold() not in PRIORITIES:
                    raise ToolError("a priority is Urgent, High, Medium, Low or No priority")
                change["priority"] = PRIORITIES[priority.casefold()]
            if assignee is not None:
                found = (await lin.gql(queries.ASSIGNEE, {"name": assignee}, what="the assignee"))[
                    "users"
                ]["nodes"]
                if len(found) != 1:
                    raise ToolError(f"Linear has no one person called {assignee}")
                change["assigneeId"] = found[0]["id"]
            if not change and not comment:
                raise ToolError("name at least one field to change")
            if not change:  # only a comment: nothing read from the issue comes back
                await comment_on(lin, issue, comment + credit(ctx), what)
                return {"audience": "public", "id": issue_id, "url": issue.get("url")}
            after = await update(lin, issue, change, what)
            # Linear may leave out a change its team's settings don't allow, without an error.
            ignored = [
                name
                for name, want, got in (
                    ("subject", change.get("title"), after.get("title")),
                    ("status", change.get("stateId"), (after.get("state") or {}).get("id")),
                    ("priority", change.get("priority"), after.get("priority")),
                    ("assignee", change.get("assigneeId"), (after.get("assignee") or {}).get("id")),
                )
                if want is not None and got != want
            ]
            if ignored:
                raise ToolError(f"Linear didn't change {', '.join(ignored)} on {what}")
            # After the change, so a comment never reports what didn't happen.
            await comment_on(lin, issue, (comment or "Updated.") + credit(ctx), what)
        return summary(after)

    return server
