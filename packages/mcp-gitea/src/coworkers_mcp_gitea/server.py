"""``build_server``: the FastMCP server with the Gitea tools and their risk classes."""

from __future__ import annotations

import base64
import binascii
from datetime import UTC, datetime
from typing import Annotated, Any, Literal, Self

import httpx
from fastmcp import Context, FastMCP
from fastmcp.exceptions import ToolError
from pydantic import Field

# The risk class each tool declares in its MCP metadata (M10). The platform denies a tool that
# declares none. Approving and merging ask first every time (D28).
RISKS = {
    "search_repos": "read",
    "get_file": "read",
    "list_dir": "read",
    "list_pull_requests": "read",
    "get_pull_request": "read",
    "team_members": "read",
    "create_issue": "write",
    "comment": "write",
    "request_review": "write",
    "close_issue": "hard_write",
    "approve_pr": "hard_write",
    "merge_pr": "hard_write",
}
# Who may read a result (M23, S22): every object in a result names it in ``audience``; the
# platform treats a result without one as restricted.
Audience = Literal["public", "restricted"]
Repo = Annotated[
    str, Field(pattern=r"^[\w.-]+/[\w.-]+$", description="owner/name, e.g. eng/billing-api")
]
MAX_FILE_CHARS = 20_000


def _now() -> datetime:
    return datetime.now(UTC)


def _age_days(stamp: str | None) -> int | None:
    if not stamp:
        return None
    try:
        then = datetime.fromisoformat(stamp)
    except ValueError:
        return None
    return (_now() - then).days


class _Gitea:
    """One call's view of Gitea, as the requester (or as the token's own account)."""

    def __init__(
        self,
        base_url: str,
        token: str,
        act_as: str | None,
        transport: httpx.AsyncBaseTransport | None,
        *,
        as_bot: bool = False,
    ) -> None:
        self._act_as = act_as
        self._as_bot = as_bot
        self._base = base_url.rstrip("/") + "/api/v1"
        self._token = token
        self._transport = transport
        headers = {"Authorization": f"token {token}"}
        if act_as is not None:
            headers["Sudo"] = act_as
        self._client = httpx.AsyncClient(
            base_url=self._base, headers=headers, transport=transport, timeout=20.0
        )
        self._private: dict[str, bool] = {}  # owner/name → private or internal, for this call

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._client.aclose()

    async def _requester_exists(self) -> bool:
        """Gitea answers 404 to a Sudo for an unknown login, the same as for a missing object;
        the admin token's own lookup tells them apart."""
        async with httpx.AsyncClient(
            base_url=self._base,
            headers={"Authorization": f"token {self._token}"},
            transport=self._transport,
            timeout=20.0,
        ) as admin:
            try:
                resp = await admin.get(f"/users/{self._act_as}")
            except httpx.HTTPError:
                return True
        return resp.status_code != 404

    async def call(self, method: str, path: str, *, what: str, **kwargs: Any) -> Any:
        try:
            resp = await self._client.request(method, path, **kwargs)
        except httpx.HTTPError:
            raise ToolError("Gitea didn't answer; try again later") from None
        if resp.status_code < 300:
            return resp.json() if resp.content else None
        match resp.status_code:
            case 403 | 404:  # one answer for both, so a reply doesn't reveal what exists
                if self._act_as is not None and not await self._requester_exists():
                    raise ToolError("the requester has no Gitea account")
                raise ToolError(f"{what} wasn't found, or the requester can't see it")
            case 401:
                raise ToolError("Gitea refused the platform's credential")
            case 405 | 409 | 422:
                raise ToolError("Gitea refused it: " + _message(resp))
            case code:
                raise ToolError(f"Gitea answered with HTTP {code}")

    async def writes_in(self, repo: str) -> None:
        """A bot (D40) writes only in a repo it may push to through its teams: any account in
        the org may comment on a repo that isn't private, and a bot's writes stay inside its
        team's repos. A person's write is Gitea's call alone, as them."""
        if not self._as_bot:
            return
        found = await self.call("GET", f"/repos/{repo}", what=f"repo {repo}")
        if not (found.get("permissions") or {}).get("push"):
            raise ToolError(f"the bot can't push to {repo}, so it doesn't write there")

    async def audience(self, repo: str) -> Audience:
        """``public`` only for a repo that's neither private nor internal; else restricted."""
        if repo not in self._private:
            found = await self.call("GET", f"/repos/{repo}", what=f"repo {repo}")
            self._private[repo] = bool(found.get("private") or found.get("internal"))
        return "restricted" if self._private[repo] else "public"


def _message(resp: httpx.Response) -> str:
    try:
        body = resp.json() or {}
    except ValueError:
        return "invalid request"
    return (
        str(body.get("message") or "invalid request")
        if isinstance(body, dict)
        else "invalid request"
    )


def _login(user: dict[str, Any] | None) -> str | None:
    return user.get("login") if user else None


def build_server(
    base_url: str,
    token: str,
    *,
    public_url: str | None = None,
    read_only: bool = False,
    own_account: bool = False,
    transport: httpx.AsyncBaseTransport | None = None,
) -> FastMCP:
    """The Gitea MCP server.

    - ``base_url`` is where the server reaches Gitea; ``public_url`` is where people do, for the
      links in results (defaults to ``base_url``).
    - ``read_only`` registers only the read tools.
    - Without ``own_account``, a call that names no requester is refused, so the admin token
      never acts as itself. With it (the coding-agent stdio mode), it acts as the token's account.
    - ``transport`` replaces the HTTP transport, for tests.
    """
    links = (public_url or base_url).rstrip("/")
    server = FastMCP("gitea", mask_error_details=True)

    def meta_of(ctx: Context) -> dict[str, Any]:
        return dict(ctx.request_context.meta or {}) if ctx.request_context else {}

    def gitea(ctx: Context) -> _Gitea:
        act_as = meta_of(ctx).get("act_as")
        # A blank Sudo would act as the admin token itself: anything but a login is "no one".
        if not (isinstance(act_as, str) and act_as.strip()):
            act_as = None
        if act_as is None and not own_account:
            raise ToolError("this server only acts for a named requester")
        # The platform names a bot's own account for a run nobody asked for (D40).
        return _Gitea(base_url, token, act_as, transport, as_bot=meta_of(ctx).get("as_bot") is True)

    def footer(ctx: Context) -> str:
        """Names the acting agent in what it writes (S12)."""
        agent = meta_of(ctx).get("agent")
        return f"\n\n(via the agent {agent})" if agent else ""

    def link(path: str) -> str:
        return f"{links}/{path}"

    def tool(name: str, *, title: str) -> Any:
        risk = RISKS[name]
        return server.tool(
            name=name,
            meta={"risk": risk},
            annotations={"title": title, "readOnlyHint": risk == "read"},
        )

    async def pull_summary(g: _Gitea, repo: str, pr: dict[str, Any]) -> dict[str, Any]:
        return {
            "audience": await g.audience(repo),
            "repo": repo,
            "number": pr["number"],
            "url": link(f"{repo}/pulls/{pr['number']}"),
            "title": pr.get("title"),
            "state": "merged" if pr.get("merged") else pr.get("state"),
            "author": _login(pr.get("user")),
            "created_at": pr.get("created_at"),
            "age_days": _age_days(pr.get("created_at")),
            "updated_at": pr.get("updated_at"),
            "requested_reviewers": [_login(u) for u in pr.get("requested_reviewers") or []],
            "requested_teams": [t.get("name") for t in pr.get("requested_reviewers_teams") or []],
        }

    @tool("search_repos", title="Find repositories")
    async def search_repos(
        query: Annotated[str, Field(description="Words in the repo name; empty lists all")],
        ctx: Context,
        limit: Annotated[int, Field(ge=1, le=50)] = 20,
    ) -> list[dict[str, Any]]:
        """Repositories the requester can see whose name matches."""
        async with gitea(ctx) as g:
            found = await g.call(
                "GET", "/repos/search", params={"q": query, "limit": limit}, what="the search"
            )
            return [
                {
                    "audience": "restricted" if r.get("private") or r.get("internal") else "public",
                    "repo": r["full_name"],
                    "url": link(r["full_name"]),
                    "description": r.get("description") or "",
                    "updated_at": r.get("updated_at"),
                }
                for r in found.get("data") or []
            ]

    async def contents(g: _Gitea, repo: str, path: str, ref: str | None) -> Any:
        if ".." in path.split("/") or "?" in path or "#" in path:
            raise ToolError("give a path inside the repo, e.g. docs/runbook.md")
        params = {"ref": ref} if ref else None
        return await g.call(
            "GET",
            f"/repos/{repo}/contents/{path.lstrip('/')}",
            params=params,
            what=f"{repo}/{path}",
        )

    @tool("get_file", title="Read a file")
    async def get_file(
        repo: Repo,
        path: Annotated[str, Field(min_length=1, description="e.g. CODEOWNERS or docs/runbook.md")],
        ctx: Context,
        ref: Annotated[
            str | None, Field(description="A branch or commit; default branch if empty")
        ] = None,
    ) -> dict[str, Any]:
        """One text file from a repository, such as CODEOWNERS, README.md or a doc."""
        async with gitea(ctx) as g:
            found = await contents(g, repo, path, ref)
            if not isinstance(found, dict) or found.get("type") != "file":
                raise ToolError(f"{repo}/{path} is not a file; use list_dir")
            try:
                text = base64.b64decode(found.get("content") or "").decode("utf-8")
            except binascii.Error, UnicodeDecodeError:
                raise ToolError(f"{repo}/{path} is not a text file") from None
            return {
                "audience": await g.audience(repo),
                "repo": repo,
                "path": found.get("path", path),
                "url": found.get("html_url") or link(f"{repo}/src/branch/main/{path}"),
                "text": text[:MAX_FILE_CHARS],
                "truncated": len(text) > MAX_FILE_CHARS,
            }

    @tool("list_dir", title="List a folder")
    async def list_dir(
        repo: Repo,
        ctx: Context,
        path: Annotated[str, Field(description="A folder; empty for the top")] = "",
    ) -> dict[str, Any]:
        """The files and folders in one folder of a repository."""
        async with gitea(ctx) as g:
            found = await contents(g, repo, path, None)
            if not isinstance(found, list):
                raise ToolError(f"{repo}/{path} is a file; use get_file")
            return {
                "audience": await g.audience(repo),
                "repo": repo,
                "path": path,
                "entries": [{"name": e["name"], "type": e.get("type")} for e in found],
            }

    @tool("list_pull_requests", title="List pull requests")
    async def list_pull_requests(
        repo: Repo,
        ctx: Context,
        state: Literal["open", "closed", "all"] = "open",
        limit: Annotated[int, Field(ge=1, le=50)] = 20,
    ) -> list[dict[str, Any]]:
        """A repository's pull requests, newest first, with their age and requested reviewers."""
        async with gitea(ctx) as g:
            found = await g.call(
                "GET",
                f"/repos/{repo}/pulls",
                params={"state": state, "limit": limit, "sort": "newest"},
                what=f"repo {repo}",
            )
            return [await pull_summary(g, repo, pr) for pr in found or []]

    @tool("get_pull_request", title="Read a pull request")
    async def get_pull_request(repo: Repo, number: int, ctx: Context) -> dict[str, Any]:
        """One pull request with its description, reviews and whether it can merge."""
        what = f"pull request {repo}#{number}"
        async with gitea(ctx) as g:
            pr = await g.call("GET", f"/repos/{repo}/pulls/{number}", what=what)
            reviews = await g.call("GET", f"/repos/{repo}/pulls/{number}/reviews", what=what)
            base = await pull_summary(g, repo, pr)
        return base | {
            "description": pr.get("body") or "",
            "base": (pr.get("base") or {}).get("ref"),
            "head": (pr.get("head") or {}).get("ref"),
            "mergeable": pr.get("mergeable"),
            "reviews": [
                {
                    "by": _login(r.get("user")),
                    "state": r.get("state"),
                    "at": r.get("submitted_at"),
                    "text": r.get("body") or "",
                }
                for r in reviews or []
                if r.get("state") not in {"REQUEST_REVIEW", "PENDING"}
            ],
        }

    @tool("team_members", title="List a team's members")
    async def team_members(
        org: Annotated[str, Field(description="The organisation, e.g. eng")],
        team: Annotated[str, Field(min_length=1, description="The team name, e.g. team-billing")],
        ctx: Context,
    ) -> dict[str, Any]:
        """The members of one team, as named in CODEOWNERS (@org/team). Gitea shows them only to
        the team's own members and the organisation's owners."""
        what = f"team {org}/{team}"
        async with gitea(ctx) as g:
            found = await g.call("GET", f"/orgs/{org}/teams/search", params={"q": team}, what=what)
            ids = [t["id"] for t in (found or {}).get("data") or [] if t.get("name") == team]
            if not ids:
                raise ToolError(f"{what} wasn't found, or the requester can't see it")
            members = await g.call("GET", f"/teams/{ids[0]}/members", what=what)
        # Membership of an organisation that isn't public is for its members only.
        return {
            "audience": "restricted",
            "team": f"{org}/{team}",
            "url": link(f"org/{org}/teams/{team}"),
            "members": [
                {"login": m.get("login"), "name": m.get("full_name") or ""} for m in members or []
            ],
        }

    if read_only:
        return server

    @tool("create_issue", title="Open an issue")
    async def create_issue(
        repo: Repo,
        title: Annotated[str, Field(min_length=1, max_length=255)],
        body: str,
        ctx: Context,
    ) -> dict[str, Any]:
        """Open an issue in a repository as the requester. Easy to undo: it can be closed."""
        async with gitea(ctx) as g:
            await g.writes_in(repo)
            created = await g.call(
                "POST",
                f"/repos/{repo}/issues",
                json={"title": title, "body": body + footer(ctx)},
                what=f"repo {repo}",
            )
            return {
                "audience": await g.audience(repo),
                "repo": repo,
                "number": created["number"],
                "url": link(f"{repo}/issues/{created['number']}"),
                "title": created.get("title"),
            }

    @tool("comment", title="Comment on an issue or pull request")
    async def comment(
        repo: Repo, number: int, text: Annotated[str, Field(min_length=1)], ctx: Context
    ) -> dict[str, Any]:
        """Add a comment to an issue or a pull request as the requester."""
        async with gitea(ctx) as g:
            await g.writes_in(repo)
            await g.call(
                "POST",
                f"/repos/{repo}/issues/{number}/comments",
                json={"body": text + footer(ctx)},
                what=f"{repo}#{number}",
            )
        # Nothing read from the repo comes back, so the result itself reveals nothing.
        return {"audience": "public", "repo": repo, "number": number, "commented": True}

    @tool("request_review", title="Request a review")
    async def request_review(
        repo: Repo,
        number: int,
        ctx: Context,
        reviewers: Annotated[list[str], Field(description="Logins")] = [],  # noqa: B006
        teams: Annotated[list[str], Field(description="Team names, without the org")] = [],  # noqa: B006
    ) -> dict[str, Any]:
        """Ask people or teams to review a pull request, as the requester."""
        if not reviewers and not teams:
            raise ToolError("name at least one reviewer or team")
        what = f"pull request {repo}#{number}"
        async with gitea(ctx) as g:
            await g.writes_in(repo)
            await g.call(
                "POST",
                f"/repos/{repo}/pulls/{number}/requested_reviewers",
                json={"reviewers": reviewers, "team_reviewers": teams},
                what=what,
            )
            pr = await g.call("GET", f"/repos/{repo}/pulls/{number}", what=what)
            return await pull_summary(g, repo, pr)

    @tool("close_issue", title="Close an issue or pull request")
    async def close_issue(
        repo: Repo, number: int, ctx: Context, comment: str = ""
    ) -> dict[str, Any]:
        """Close an issue or a pull request as the requester, with an optional comment."""
        what = f"{repo}#{number}"
        async with gitea(ctx) as g:
            await g.writes_in(repo)
            if comment:
                await g.call(
                    "POST",
                    f"/repos/{repo}/issues/{number}/comments",
                    json={"body": comment + footer(ctx)},
                    what=what,
                )
            closed = await g.call(
                "PATCH", f"/repos/{repo}/issues/{number}", json={"state": "closed"}, what=what
            )
            if (closed or {}).get("state") != "closed":
                raise ToolError(f"Gitea didn't close {what}")
            return {
                "audience": await g.audience(repo),
                "repo": repo,
                "number": number,
                "url": (closed or {}).get("html_url") or link(f"{repo}/issues/{number}"),
                "state": "closed",
            }

    @tool("approve_pr", title="Approve a pull request")
    async def approve_pr(
        repo: Repo, number: int, ctx: Context, comment: str = ""
    ) -> dict[str, Any]:
        """Approve a pull request as the requester. Gitea refuses an author's own approval."""
        what = f"pull request {repo}#{number}"
        async with gitea(ctx) as g:
            await g.writes_in(repo)
            review = await g.call(
                "POST",
                f"/repos/{repo}/pulls/{number}/reviews",
                json={"event": "APPROVED", "body": (comment or "Approved.") + footer(ctx)},
                what=what,
            )
            if (review or {}).get("state") != "APPROVED":
                raise ToolError(f"Gitea didn't record an approval on {what}")
            pr = await g.call("GET", f"/repos/{repo}/pulls/{number}", what=what)
            return await pull_summary(g, repo, pr) | {"approved_by": _login(review.get("user"))}

    @tool("merge_pr", title="Merge a pull request")
    async def merge_pr(
        repo: Repo,
        number: int,
        ctx: Context,
        style: Literal["merge", "squash", "rebase"] = "merge",
    ) -> dict[str, Any]:
        """Merge a pull request as the requester; Gitea's branch protection still applies."""
        what = f"pull request {repo}#{number}"
        async with gitea(ctx) as g:
            await g.writes_in(repo)
            await g.call(
                "POST",
                f"/repos/{repo}/pulls/{number}/merge",
                json={"Do": style, "MergeMessageField": f"Merge {what}{footer(ctx)}"},
                what=what,
            )
            pr = await g.call("GET", f"/repos/{repo}/pulls/{number}", what=what)
            if not pr.get("merged"):
                raise ToolError(f"Gitea didn't merge {what}")
            return await pull_summary(g, repo, pr)

    return server
