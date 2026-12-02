"""``build_server``: the FastMCP server with the Redmine tools and their risk classes."""

from __future__ import annotations

from typing import Annotated, Any, Literal, Self

import httpx
from fastmcp import Context, FastMCP
from fastmcp.exceptions import ToolError
from pydantic import Field

# The risk class each tool declares in its MCP metadata (M10). The platform denies a tool that
# declares none.
RISKS = {
    "search_issues": "read",
    "get_issue": "read",
    "create_issue": "write",
    "add_comment": "write",
    "link_issues": "write",
    "close_issue": "hard_write",
    "update_issue": "hard_write",
}
Tracker = Literal["Bug", "Feature", "Support"]
Relation = Literal["relates", "duplicates"]
# A relation as the other ticket sees it: Redmine stores each one once, from one side.
_REVERSE = {
    "relates": "relates",
    "duplicates": "duplicated by",
    "blocks": "blocked by",
    "precedes": "follows",
    "copied_to": "copied from",
}
# Who may read a result (M23): every tool result names it, in an ``audience`` field on each
# ticket, and the platform treats a result without one as restricted.
Audience = Literal["public", "restricted"]


class _Redmine:
    """One call's view of Redmine, as the requester (or as the key's own account)."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        act_as: str | None,
        transport: httpx.AsyncBaseTransport | None,
        *,
        as_bot: bool = False,
    ) -> None:
        self._as_bot = as_bot
        self._member_of: set[int] | None = None  # the bot's projects, for this call
        headers = {"X-Redmine-API-Key": api_key}
        if act_as is not None:
            headers["X-Redmine-Switch-User"] = act_as
        self._client = httpx.AsyncClient(
            base_url=base_url, headers=headers, transport=transport, timeout=20.0
        )
        self._public: dict[int, bool] = {}  # project ID → public, for this call
        self._admin = httpx.AsyncClient(
            base_url=base_url,
            headers={"X-Redmine-API-Key": api_key},
            transport=transport,
            timeout=20.0,
        )

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._client.aclose()
        await self._admin.aclose()

    async def user_id(self, login: str) -> int:
        """A login's user ID, looked up with the key's own account, since only admins list
        users; it reveals only that the login exists. What the requester may do with it is
        still Redmine's call, as them."""
        try:
            resp = await self._admin.get("/users.json", params={"name": login, "status": "*"})
        except httpx.HTTPError:
            raise ToolError("Redmine didn't answer; try again later") from None
        users = [
            u
            for u in (resp.json() if resp.status_code == 200 else {}).get("users", [])
            if u.get("login") == login
        ]
        if not users:
            raise ToolError(f"Redmine has no user {login}")
        return users[0]["id"]

    async def call(self, method: str, path: str, *, what: str, **kwargs: Any) -> Any:
        try:
            resp = await self._client.request(method, path, **kwargs)
        except httpx.HTTPError:
            raise ToolError("Redmine didn't answer; try again later") from None
        if resp.status_code < 300:
            return resp.json() if resp.content else None
        match resp.status_code:
            case 403 | 404:  # one answer for both, so a reply doesn't reveal what exists
                raise ToolError(f"{what} wasn't found, or the requester can't see it")
            case 412:
                raise ToolError("the requester has no active Redmine account")
            case 422:
                try:
                    errors = (resp.json() or {}).get("errors") or ["invalid request"]
                except ValueError:  # not JSON, e.g. a proxy's error page
                    errors = ["invalid request"]
                raise ToolError("Redmine refused it: " + "; ".join(map(str, errors)))
            case 401:
                raise ToolError("Redmine refused the platform's credential")
            case code:
                raise ToolError(f"Redmine answered with HTTP {code}")

    async def writes_in(self, project: str | int) -> None:
        """A bot (D40) writes only in a project it's a member of, through its groups: Redmine's
        non-member role would let any account file and comment in a public project, and a
        bot's writes stay inside its team's projects. A person's write is Redmine's call alone."""
        if not self._as_bot:
            return
        if self._member_of is None:
            me = await self.call(
                "GET", "/users/current.json", params={"include": "memberships"}, what="the bot"
            )
            self._member_of = {int(m["project"]["id"]) for m in me["user"].get("memberships") or []}
        if isinstance(project, str):
            found = await self.call("GET", f"/projects/{project}.json", what=f"project {project}")
            project = int(found["project"]["id"])
        if project not in self._member_of:
            raise ToolError("the bot isn't a member of that project, so it doesn't write there")

    async def writes_on(self, issue_id: int) -> None:
        """``writes_in`` for the ticket's project."""
        if not self._as_bot:
            return
        found = await self.call("GET", f"/issues/{issue_id}.json", what=f"ticket #{issue_id}")
        await self.writes_in(int(found["issue"]["project"]["id"]))

    async def audience(self, issue: dict[str, Any]) -> Audience:
        """``public`` if every Redmine user may read it: a non-private ticket, without private
        notes, in a public project. Anything else is ``restricted``, so the platform keeps an
        answer built on it out of wider channels (M23)."""
        if issue.get("is_private") or any(
            j.get("private_notes") for j in issue.get("journals", [])
        ):
            return "restricted"
        project = (issue.get("project") or {}).get("id")
        if project is None:
            return "restricted"
        if project not in self._public:
            found = await self.call("GET", f"/projects/{project}.json", what=f"project {project}")
            self._public[project] = bool(found["project"].get("is_public"))
        return "public" if self._public[project] else "restricted"


def _name(ref: dict[str, Any] | None) -> str | None:
    return ref.get("name") if ref else None


def _related(issue_id: int, relation: dict[str, Any]) -> tuple[str, int]:
    """A relation from this ticket's side: its type and the other ticket."""
    kind = str(relation.get("relation_type"))
    if relation.get("issue_id") == issue_id:
        return kind.replace("_", " "), int(relation["issue_to_id"])
    return _REVERSE.get(kind, kind), int(relation["issue_id"])


def build_server(
    base_url: str,
    api_key: str,
    *,
    public_url: str | None = None,
    read_only: bool = False,
    own_account: bool = False,
    transport: httpx.AsyncBaseTransport | None = None,
) -> FastMCP:
    """The Redmine MCP server.

    - ``base_url`` is where the server reaches Redmine; ``public_url`` is where people do, for
      the links in results (defaults to ``base_url``).
    - ``read_only`` registers only the read tools.
    - Without ``own_account``, a call that names no requester is refused, so the admin key never
      acts as itself. With it (the coding-agent stdio mode), such a call acts as the key's own
      account.
    - ``transport`` replaces the HTTP transport, for tests.
    """
    links = (public_url or base_url).rstrip("/")
    server = FastMCP("redmine", mask_error_details=True)

    def redmine(ctx: Context) -> _Redmine:
        meta = dict(ctx.request_context.meta or {}) if ctx.request_context else {}
        act_as = meta.get("act_as")
        # Redmine ignores a blank X-Redmine-Switch-User and answers as the key's own account,
        # an admin: anything but a real login is "no requester".
        if not (isinstance(act_as, str) and act_as.strip()):
            act_as = None
        if act_as is None and not own_account:
            raise ToolError("this server only acts for a named requester")
        # The platform names a bot's own account for a run nobody asked for (D40).
        return _Redmine(base_url, api_key, act_as, transport, as_bot=meta.get("as_bot") is True)

    def footer(ctx: Context) -> str:
        """Names the acting agent in what it writes (S12)."""
        meta = dict(ctx.request_context.meta or {}) if ctx.request_context else {}
        agent = meta.get("agent")
        return f"\n\n(via the agent {agent})" if agent else ""

    def url(issue_id: int) -> str:
        return f"{links}/issues/{issue_id}"

    async def summary(r: _Redmine, issue: dict[str, Any]) -> dict[str, Any]:
        return {
            "audience": await r.audience(issue),
            "id": issue["id"],
            "url": url(issue["id"]),
            "project": _name(issue.get("project")),
            "tracker": _name(issue.get("tracker")),
            "status": _name(issue.get("status")),
            "subject": issue.get("subject"),
            "assigned_to": _name(issue.get("assigned_to")),
            "updated_on": issue.get("updated_on"),
        }

    def tool(name: str, *, title: str) -> Any:
        risk = RISKS[name]
        return server.tool(
            name=name,
            meta={"risk": risk},
            annotations={"title": title, "readOnlyHint": risk == "read"},
        )

    @tool("search_issues", title="Search tickets")
    async def search_issues(
        ctx: Context,
        query: Annotated[
            str | None,
            Field(min_length=1, description="Words in the subject, text or notes"),
        ] = None,
        project: Annotated[str | None, Field(description="A project identifier, e.g. it")] = None,
        open_only: bool = True,
        limit: Annotated[int, Field(ge=1, le=100)] = 20,
    ) -> list[dict[str, Any]]:
        """Search the tickets the requester can see, most recently updated first. Without
        words, every ticket in ``project``, such as its open ones for a digest."""
        if query is None and project is None:
            raise ToolError("give words to search for, a project, or both")
        params: list[tuple[str, str | int]] = []
        if query is not None:
            params += [
                ("f[]", "any_searchable"),
                ("op[any_searchable]", "~"),
                ("v[any_searchable][]", query),
            ]
        params += [
            ("f[]", "status_id"),
            ("op[status_id]", "o" if open_only else "*"),
            ("sort", "updated_on:desc"),
            ("limit", limit),
        ]
        if project:
            params.append(("project_id", project))
        async with redmine(ctx) as r:
            what = f"project {project}" if project else "the search"
            found = await r.call("GET", "/issues.json", params=params, what=what)
            return [await summary(r, issue) for issue in found["issues"]]

    @tool("get_issue", title="Read a ticket")
    async def get_issue(issue_id: int, ctx: Context) -> dict[str, Any]:
        """One ticket with its description and comments."""
        async with redmine(ctx) as r:
            found = await r.call(
                "GET",
                f"/issues/{issue_id}.json",
                params={"include": "journals,relations"},
                what=f"ticket #{issue_id}",
            )
            issue = found["issue"]
            base = await summary(r, issue)
        # Redmine lists only the relations whose other ticket the requester can see.
        related = [_related(issue["id"], rel) for rel in issue.get("relations") or []]
        return base | {
            "priority": _name(issue.get("priority")),
            "author": _name(issue.get("author")),
            "created_on": issue.get("created_on"),
            "description": issue.get("description") or "",
            "comments": [
                {"by": _name(j.get("user")), "on": j.get("created_on"), "text": j["notes"]}
                for j in issue.get("journals", [])
                if j.get("notes")
            ],
            "related": [
                {"relation": kind, "id": other, "url": url(other)} for kind, other in related
            ],
        }

    if read_only:
        return server

    @tool("create_issue", title="File a ticket")
    async def create_issue(
        project: Annotated[str, Field(description="The project identifier, e.g. it")],
        subject: Annotated[str, Field(min_length=1, max_length=255)],
        description: str,
        ctx: Context,
        tracker: Tracker | None = None,
    ) -> dict[str, Any]:
        """File a ticket as the requester. Easy to undo: it can be closed."""
        body: dict[str, Any] = {
            "project_id": project,
            "subject": subject,
            "description": description + footer(ctx),
        }
        async with redmine(ctx) as r:
            await r.writes_in(project)
            if tracker is not None:
                trackers = await r.call("GET", "/trackers.json", what="the trackers")
                ids = [t["id"] for t in trackers["trackers"] if t["name"] == tracker]
                if not ids:
                    raise ToolError(f"Redmine has no tracker {tracker}; leave it out")
                body["tracker_id"] = ids[0]
            created = await r.call(
                "POST", "/issues.json", json={"issue": body}, what=f"project {project}"
            )
            return await summary(r, created["issue"])

    @tool("add_comment", title="Comment on a ticket")
    async def add_comment(
        issue_id: int, text: Annotated[str, Field(min_length=1)], ctx: Context
    ) -> dict[str, Any]:
        """Add a comment to a ticket as the requester."""
        async with redmine(ctx) as r:
            await r.writes_on(issue_id)
            await r.call(
                "PUT",
                f"/issues/{issue_id}.json",
                json={"issue": {"notes": text + footer(ctx)}},
                what=f"ticket #{issue_id}",
            )
        # Nothing read from the ticket comes back, so the result itself reveals nothing.
        return {"audience": "public", "id": issue_id, "url": url(issue_id), "commented": True}

    @tool("link_issues", title="Link two tickets")
    async def link_issues(
        issue_id: int,
        other_id: int,
        ctx: Context,
        relation: Annotated[
            Relation, Field(description="relates, or duplicates: issue_id repeats other_id")
        ] = "relates",
    ) -> dict[str, Any]:
        """Link a ticket to another as the requester, such as a report to the known bug it's
        about. Easy to undo: the link can be removed."""
        if issue_id == other_id:
            raise ToolError("a ticket can't be linked to itself")
        async with redmine(ctx) as r:
            await r.writes_on(issue_id)
            await r.writes_on(other_id)
            made = await r.call(
                "POST",
                f"/issues/{issue_id}/relations.json",
                json={"relation": {"issue_to_id": other_id, "relation_type": relation}},
                what=f"ticket #{issue_id} or #{other_id}",
            )
        # Nothing read from either ticket comes back, so the result itself reveals nothing.
        return {
            "audience": "public",
            "relation_id": made["relation"]["id"],
            "id": issue_id,
            "url": url(issue_id),
            "relation": relation,
            "other_id": other_id,
            "other_url": url(other_id),
        }

    @tool("close_issue", title="Close a ticket")
    async def close_issue(issue_id: int, ctx: Context, comment: str = "") -> dict[str, Any]:
        """Close a ticket as the requester, with an optional closing comment."""
        what = f"ticket #{issue_id}"
        async with redmine(ctx) as r:
            await r.writes_on(issue_id)
            statuses = await r.call("GET", "/issue_statuses.json", what="the statuses")
            closed = [s for s in statuses["issue_statuses"] if s.get("is_closed")]
            if not closed:
                raise ToolError("Redmine has no closed status")
            status = next((s for s in closed if s["name"] == "Closed"), closed[0])
            notes = (comment or "Closed.") + footer(ctx)
            update = {"issue": {"status_id": status["id"], "notes": notes}}
            await r.call("PUT", f"/issues/{issue_id}.json", json=update, what=what)
            # Redmine ignores a status change its workflow doesn't allow, without an error.
            after = await r.call("GET", f"/issues/{issue_id}.json", what=what)
            issue = after["issue"]
            if (issue.get("status") or {}).get("id") not in {s["id"] for s in closed}:
                raise ToolError(f"Redmine didn't close {what}: the requester may not close it")
            return await summary(r, issue)

    @tool("update_issue", title="Change a ticket")
    async def update_issue(
        issue_id: int,
        ctx: Context,
        subject: Annotated[str | None, Field(max_length=255)] = None,
        description: str | None = None,
        status: Annotated[str | None, Field(description="A status name, e.g. In Progress")] = None,
        assignee: Annotated[str | None, Field(description="A login, e.g. jane.doe")] = None,
        priority: Annotated[str | None, Field(description="A priority name, e.g. High")] = None,
        comment: str = "",
    ) -> dict[str, Any]:
        """Change a ticket's fields as the requester; only the fields given change."""
        what = f"ticket #{issue_id}"
        update: dict[str, Any] = {}
        async with redmine(ctx) as r:
            await r.writes_on(issue_id)
            if subject is not None:
                update["subject"] = subject
            if description is not None:
                update["description"] = description
            if status is not None:
                found = await r.call("GET", "/issue_statuses.json", what="the statuses")
                ids = [x["id"] for x in found["issue_statuses"] if x["name"] == status]
                if not ids:
                    raise ToolError(f"Redmine has no status {status}")
                update["status_id"] = ids[0]
            if priority is not None:
                found = await r.call(
                    "GET", "/enumerations/issue_priorities.json", what="the priorities"
                )
                ids = [x["id"] for x in found["issue_priorities"] if x["name"] == priority]
                if not ids:
                    raise ToolError(f"Redmine has no priority {priority}")
                update["priority_id"] = ids[0]
            if assignee is not None:
                update["assigned_to_id"] = await r.user_id(assignee)
            if not update and not comment:
                raise ToolError("name at least one field to change")
            update["notes"] = (comment or "Updated.") + footer(ctx)
            await r.call("PUT", f"/issues/{issue_id}.json", json={"issue": update}, what=what)
            # Redmine ignores a change its workflow or the requester's role doesn't allow.
            after = (await r.call("GET", f"/issues/{issue_id}.json", what=what))["issue"]
            ignored = [
                name
                for name, key, want in (
                    ("status", "status", update.get("status_id")),
                    ("priority", "priority", update.get("priority_id")),
                    ("assignee", "assigned_to", update.get("assigned_to_id")),
                )
                if want is not None and (after.get(key) or {}).get("id") != want
            ]
            if subject is not None and after.get("subject") != subject:
                ignored.append("subject")
            if ignored:
                raise ToolError(f"Redmine didn't change {', '.join(ignored)} on {what}")
            return await summary(r, after)

    return server
