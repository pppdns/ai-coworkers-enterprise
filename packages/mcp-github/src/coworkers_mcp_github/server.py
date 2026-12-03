"""``build_server``: the FastMCP server with the GitHub tools and their risk classes (R19).

GitHub can't act as another user, so this server is ``checked`` (D42): it reads as the
platform's own GitHub App, asks GitHub for the requester's permission on each repo first, and
writes with the agent's bot's own app (D40), so GitHub shows the bot as the author and the text
names the requester. A run nobody asked for (``as_bot``) reads and writes with the bot's app
alone, so GitHub applies the access its installation was given. There's no ``approve_pr``: an
approval is the person's own judgment, which a bot's review can't stand in for (D28).

The tools are the git type's (D31), with the same arguments as Gitea's. Built from GitHub's REST
docs; what R19b must check live is marked ``R19b:``.
"""

from __future__ import annotations

import base64
import binascii
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Annotated, Any, Literal, Self

import httpx
from fastmcp import Context, FastMCP
from fastmcp.exceptions import ToolError
from pydantic import Field

from coworkers_mcp_github import access
from coworkers_mcp_github.auth import HEADERS, AuthError, auth_for

# The risk class each tool declares in its MCP metadata (M10). The platform denies a tool that
# declares none. Closing and merging ask first every time (D28).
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
    "merge_pr": "hard_write",
}
# Who may read a result (M23, S22): every object in a result names it in ``audience``; the
# platform treats a result without one as restricted.
Audience = Literal["public", "restricted"]
Repo = Annotated[
    str, Field(pattern=r"^[\w.-]+/[\w.-]+$", description="owner/name, e.g. acme/billing-api")
]
MAX_FILE_CHARS = 20_000
DEFAULT_API = "https://api.github.com"


def _age_days(stamp: str | None) -> int | None:
    if not stamp:
        return None
    try:
        then = datetime.fromisoformat(stamp)
    except ValueError:
        return None
    return (datetime.now(UTC) - then).days


def _login(user: dict[str, Any] | None) -> str | None:
    return user.get("login") if user else None


def _message(resp: httpx.Response) -> str:
    try:
        body = resp.json()
    except ValueError:
        return "invalid request"
    return (
        str(body.get("message") or "invalid request")
        if isinstance(body, dict)
        else "invalid request"
    )


class _Hidden(Exception):
    """The requester can't see it: one answer with "missing" (D4)."""


class _GitHub:
    """One call's view of GitHub. ``reader`` is the platform's app, or in a bot's own run the
    bot's; ``writer`` the bot's app, by name. With ``checks``, the requester (``act_as``, their
    GitHub login) must be allowed each step before it's taken."""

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
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"), headers=HEADERS, transport=transport, timeout=20.0
        )
        self._reader = reader
        self._repos: dict[str, dict[str, Any]] = {}
        self._roles: dict[str, str] = {}

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._client.aclose()

    async def call(
        self, method: str, path: str, *, what: str, write: bool = False, **kwargs: Any
    ) -> Any:
        auth = self._reader
        if write:
            if self._writer is None:
                raise ToolError(
                    f"the bot {self._bot} has no GitHub app to write with; an admin adds it "
                    "to the connector's BOT_APPS"
                )
            auth = self._writer
        try:
            resp = await self._client.request(method, path, auth=auth, **kwargs)
        except AuthError as e:
            raise ToolError(str(e)) from None
        except httpx.HTTPError:
            raise ToolError("GitHub didn't answer; try again later") from None
        if resp.status_code < 300:
            return resp.json() if resp.content else None
        # R19b: GitHub's rate limit answers 403 or 429 with x-ratelimit-remaining: 0.
        if resp.status_code == 429 or (
            resp.status_code == 403 and resp.headers.get("x-ratelimit-remaining") == "0"
        ):
            raise ToolError("GitHub's rate limit was reached; try again later")
        match resp.status_code:
            case 403 | 404:  # one answer for both, so a reply doesn't reveal what exists
                if write:
                    raise ToolError(f"GitHub refused the bot {self._bot} on {what}")
                raise ToolError(f"{what} wasn't found, or the requester can't see it")
            case 401:
                whose = f"the bot {self._bot}'s app" if write else "the platform's credential"
                raise ToolError(f"GitHub refused {whose}")
            case 405 | 409 | 422:
                raise ToolError("GitHub refused it: " + _message(resp))
            case code:
                raise ToolError(f"GitHub answered with HTTP {code}")

    async def repo(self, repo: str) -> dict[str, Any]:
        if repo not in self._repos:
            self._repos[repo] = await self.call("GET", f"/repos/{repo}", what=f"repo {repo}")
        return self._repos[repo]

    def remember(self, repo: str, found: dict[str, Any]) -> None:
        """A repo as a search found it, so its audience needs no call of its own."""
        self._repos.setdefault(repo, found)

    async def audience(self, repo: str) -> Audience:
        """``public`` only for a public repo; private and internal ones are restricted.

        R19b: internal repos (Enterprise Cloud) are readable by the enterprise's members, so
        restricted; ``visibility`` is in the repo's answer."""
        found = await self.repo(repo)
        return (
            "public"
            if found.get("visibility", "public") == "public" and not found.get("private")
            else "restricted"
        )

    async def role(self, repo: str) -> str:
        """The requester's role on ``repo``, from GitHub (cached for the call)."""
        if repo not in self._roles:
            try:
                found = await self.call(
                    "GET",
                    f"/repos/{repo}/collaborators/{self.act_as}/permission",
                    what=f"repo {repo}",
                )
            except ToolError as e:  # R19b: an outsider may get 404 rather than "none"
                if "wasn't found" not in str(e):
                    raise
                found = {}
            self._roles[repo] = access.level(found.get("permission"), found.get("role_name"))
        return self._roles[repo]

    async def may(self, repo: str, action: str, *, author: bool = False) -> bool:
        if not self.checks:
            return True
        if action == "read" and await self.audience(repo) == "public":
            return True  # anyone may read a public repo
        return access.may(await self.role(repo), action, author=author)

    async def check(self, repo: str, action: str, *, what: str, author: bool = False) -> None:
        """Refuse the step unless the requester may take it; reading first, so a repo they
        can't see stays unnamed."""
        if not await self.may(repo, "read"):
            raise ToolError(f"{what} wasn't found, or the requester can't see it")
        if action != "read" and not await self.may(repo, action, author=author):
            raise ToolError(f"the requester may not {action.replace('_', ' ')} in {repo}")


def build_server(
    base_url: str,
    token: str,
    *,
    public_url: str | None = None,
    org: str | None = None,
    bot_credentials: Mapping[str, tuple[str, str]] | None = None,
    read_only: bool = False,
    own_account: bool = False,
    transport: httpx.AsyncBaseTransport | None = None,
) -> FastMCP:
    """The GitHub MCP server.

    - ``base_url`` is GitHub's API (``https://api.github.com``, or a GitHub Enterprise Server's
      ``/api/v3``); ``token`` the platform app's stored credential (``auth.App`` as JSON), or a
      token used as it is.
    - ``org``: the organisation repo search looks in.
    - ``bot_credentials``: bot → its account (its name) and its app's credential (D40, R19).
    - ``read_only`` registers only the read tools.
    - Without ``own_account``, a call that names no requester is refused. With it (the coding
      agents' stdio mode), it reads as the token's account with no check of its own.
    - ``transport`` replaces the HTTP transport, for tests.
    """
    del public_url  # GitHub's answers carry their own links (html_url)
    server = FastMCP("github", mask_error_details=True)
    auths: dict[str, httpx.Auth] = {}

    def auth(credential: str) -> httpx.Auth:
        """One auth per credential for the server's life, so its tokens are reused."""
        if credential not in auths:
            auths[credential] = auth_for(credential, base_url, transport=transport)
        return auths[credential]

    def meta_of(ctx: Context) -> dict[str, Any]:
        return dict(ctx.request_context.meta or {}) if ctx.request_context else {}

    def github(ctx: Context) -> _GitHub:
        meta = meta_of(ctx)
        act_as = meta.get("act_as")
        if not (isinstance(act_as, str) and act_as.strip()):
            act_as = None
        if act_as is None and not own_account:
            raise ToolError("this server only acts for a named requester")
        bot = str(meta.get("bot") or "")
        found = (bot_credentials or {}).get(bot)
        writer = auth(found[1]) if found else None
        if meta.get("as_bot") is True:
            # A bot's own run (D40): its app reads and writes; GitHub applies its installation.
            if writer is None:
                raise ToolError(f"the bot {bot} has no GitHub app; an admin adds it to BOT_APPS")
            return _GitHub(
                base_url, writer, (bot, writer), act_as, checks=False, transport=transport
            )
        return _GitHub(
            base_url,
            auth(token),
            (bot, writer),
            act_as,
            checks=act_as is not None,
            transport=transport,
        )

    def credit(ctx: Context) -> str:
        """Names the agent and the person it wrote for (S12, D40); no @, which would notify
        whoever has that login on GitHub."""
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

    async def pull_summary(g: _GitHub, repo: str, pr: dict[str, Any]) -> dict[str, Any]:
        merged = pr.get("merged") or pr.get("merged_at")
        return {
            "audience": await g.audience(repo),
            "repo": repo,
            "number": pr["number"],
            "url": pr.get("html_url"),
            "title": pr.get("title"),
            "state": "merged" if merged else pr.get("state"),
            "author": _login(pr.get("user")),
            "created_at": pr.get("created_at"),
            "age_days": _age_days(pr.get("created_at")),
            "updated_at": pr.get("updated_at"),
            "requested_reviewers": [_login(u) for u in pr.get("requested_reviewers") or []],
            "requested_teams": [t.get("slug") for t in pr.get("requested_teams") or []],
        }

    @tool("search_repos", title="Find repositories")
    async def search_repos(
        query: Annotated[str, Field(description="Words in the repo name; empty lists all")],
        ctx: Context,
        limit: Annotated[int, Field(ge=1, le=50)] = 20,
    ) -> list[dict[str, Any]]:
        """Repositories the requester can see whose name matches."""
        words = f"{query} in:name" if query.strip() else ""
        q = " ".join(part for part in (words, f"org:{org}" if org else "") if part)
        if not q:
            raise ToolError("give words to look for")
        async with github(ctx) as g:
            # R19b: an installation's search sees the repos it's installed on, and public ones.
            found = await g.call(
                "GET",
                "/search/repositories",
                params={"q": q, "per_page": min(limit * 2, 100)},
                what="the search",
            )
            out = []
            for r in (found or {}).get("items") or []:
                repo = r["full_name"]
                g.remember(repo, r)
                if not await g.may(repo, "read"):
                    continue  # not theirs to see: left out, unnamed
                out.append(
                    {
                        "audience": await g.audience(repo),
                        "repo": repo,
                        "url": r.get("html_url"),
                        "description": r.get("description") or "",
                        "updated_at": r.get("updated_at"),
                    }
                )
                if len(out) == limit:
                    break
            return out

    async def contents(g: _GitHub, repo: str, path: str, ref: str | None) -> Any:
        # Percent-escapes and backslashes too: an escaped ".." would reach GitHub unnormalized.
        if ".." in path.split("/") or any(c in path for c in "?#%\\"):
            raise ToolError("give a path inside the repo, e.g. docs/runbook.md")
        await g.check(repo, "read", what=f"{repo}/{path}")
        return await g.call(
            "GET",
            f"/repos/{repo}/contents/{path.strip('/')}",
            params={"ref": ref} if ref else None,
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
        async with github(ctx) as g:
            found = await contents(g, repo, path, ref)
            if not isinstance(found, dict) or found.get("type") != "file":
                raise ToolError(f"{repo}/{path} is not a file; use list_dir")
            # R19b: a file over 1 MB comes back with no content (encoding "none").
            if found.get("encoding") != "base64":
                raise ToolError(f"{repo}/{path} is too large to read here")
            try:
                text = base64.b64decode(found.get("content") or "").decode("utf-8")
            except binascii.Error, UnicodeDecodeError:
                raise ToolError(f"{repo}/{path} is not a text file") from None
            return {
                "audience": await g.audience(repo),
                "repo": repo,
                "path": found.get("path", path),
                "url": found.get("html_url"),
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
        async with github(ctx) as g:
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
        async with github(ctx) as g:
            await g.check(repo, "read", what=f"repo {repo}")
            found = await g.call(
                "GET",
                f"/repos/{repo}/pulls",
                params={"state": state, "per_page": limit, "sort": "created", "direction": "desc"},
                what=f"repo {repo}",
            )
            return [await pull_summary(g, repo, pr) for pr in found or []]

    @tool("get_pull_request", title="Read a pull request")
    async def get_pull_request(repo: Repo, number: int, ctx: Context) -> dict[str, Any]:
        """One pull request with its description, reviews and whether it can merge."""
        what = f"pull request {repo}#{number}"
        async with github(ctx) as g:
            await g.check(repo, "read", what=what)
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
                if r.get("state") != "PENDING"
            ],
        }

    @tool("team_members", title="List a team's members")
    async def team_members(
        org: Annotated[str, Field(pattern=r"^[\w.-]+$", description="The organisation, e.g. acme")],
        team: Annotated[
            str, Field(pattern=r"^[\w.-]+$", description="The team's slug, e.g. billing")
        ],
        ctx: Context,
    ) -> dict[str, Any]:
        """The members of one team, as named in CODEOWNERS (@org/team). GitHub shows a secret
        team only to its own members and the organisation's owners."""
        what = f"team {org}/{team}"
        async with github(ctx) as g:
            found = await g.call("GET", f"/orgs/{org}/teams/{team}", what=what)
            if g.checks:
                try:
                    membership = await g.call(
                        "GET", f"/orgs/{org}/memberships/{g.act_as}", what=what
                    )
                except ToolError:
                    membership = {}
                in_team = False
                if found.get("privacy") == "secret":
                    try:
                        mine = await g.call(
                            "GET", f"/orgs/{org}/teams/{team}/memberships/{g.act_as}", what=what
                        )
                        in_team = mine.get("state") == "active"
                    except ToolError:
                        in_team = False
                role = membership.get("role") if membership.get("state") == "active" else None
                if not access.may_see_team(found.get("privacy"), role, in_team):
                    raise ToolError(f"{what} wasn't found, or the requester can't see it")
            members = await g.call(
                "GET", f"/orgs/{org}/teams/{team}/members", params={"per_page": 100}, what=what
            )
        # An organisation's membership is for its members only.
        return {
            "audience": "restricted",
            "team": f"{org}/{team}",
            "url": found.get("html_url"),
            "members": [{"login": m.get("login"), "name": ""} for m in members or []],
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
        """Open an issue in a repository for the requester, as the agent's bot. Easy to undo: it
        can be closed."""
        async with github(ctx) as g:
            await g.check(repo, "create_issue", what=f"repo {repo}")
            created = await g.call(
                "POST",
                f"/repos/{repo}/issues",
                json={"title": title, "body": body + credit(ctx)},
                what=f"repo {repo}",
                write=True,
            )
            return {
                "audience": await g.audience(repo),
                "repo": repo,
                "number": created["number"],
                "url": created.get("html_url"),
                "title": created.get("title"),
            }

    @tool("comment", title="Comment on an issue or pull request")
    async def comment(
        repo: Repo, number: int, text: Annotated[str, Field(min_length=1)], ctx: Context
    ) -> dict[str, Any]:
        """Add a comment to an issue or a pull request for the requester, as the agent's bot."""
        what = f"{repo}#{number}"
        async with github(ctx) as g:
            await g.check(repo, "comment", what=what)
            await g.call(
                "POST",
                f"/repos/{repo}/issues/{number}/comments",
                json={"body": text + credit(ctx)},
                what=what,
                write=True,
            )
        # Nothing read from the repo comes back, so the result itself reveals nothing.
        return {"audience": "public", "repo": repo, "number": number, "commented": True}

    @tool("request_review", title="Request a review")
    async def request_review(
        repo: Repo,
        number: int,
        ctx: Context,
        reviewers: Annotated[list[str], Field(description="Logins")] = [],  # noqa: B006
        teams: Annotated[list[str], Field(description="Team slugs, without the org")] = [],  # noqa: B006
    ) -> dict[str, Any]:
        """Ask people or teams to review a pull request, for the requester."""
        if not reviewers and not teams:
            raise ToolError("name at least one reviewer or team")
        what = f"pull request {repo}#{number}"
        async with github(ctx) as g:
            await g.check(repo, "request_review", what=what)
            await g.call(
                "POST",
                f"/repos/{repo}/pulls/{number}/requested_reviewers",
                json={"reviewers": reviewers, "team_reviewers": teams},
                what=what,
                write=True,
            )
            pr = await g.call("GET", f"/repos/{repo}/pulls/{number}", what=what)
            return await pull_summary(g, repo, pr)

    @tool("close_issue", title="Close an issue or pull request")
    async def close_issue(
        repo: Repo, number: int, ctx: Context, comment: str = ""
    ) -> dict[str, Any]:
        """Close an issue or a pull request for the requester, with an optional comment."""
        what = f"{repo}#{number}"
        async with github(ctx) as g:
            await g.check(repo, "read", what=what)
            issue = await g.call("GET", f"/repos/{repo}/issues/{number}", what=what)
            author = g.act_as is not None and _login(issue.get("user")) == g.act_as
            await g.check(repo, "close_issue", what=what, author=author)
            if comment:
                await g.call(
                    "POST",
                    f"/repos/{repo}/issues/{number}/comments",
                    json={"body": comment + credit(ctx)},
                    what=what,
                    write=True,
                )
            closed = await g.call(
                "PATCH",
                f"/repos/{repo}/issues/{number}",
                json={"state": "closed"},
                what=what,
                write=True,
            )
            if (closed or {}).get("state") != "closed":
                raise ToolError(f"GitHub didn't close {what}")
            return {
                "audience": await g.audience(repo),
                "repo": repo,
                "number": number,
                "url": (closed or {}).get("html_url"),
                "state": "closed",
            }

    @tool("merge_pr", title="Merge a pull request")
    async def merge_pr(
        repo: Repo,
        number: int,
        ctx: Context,
        style: Literal["merge", "squash", "rebase"] = "merge",
    ) -> dict[str, Any]:
        """Merge a pull request for the requester, who must be allowed to merge there, as the
        agent's bot; GitHub's branch protection applies to the bot."""
        what = f"pull request {repo}#{number}"
        async with github(ctx) as g:
            await g.check(repo, "merge_pr", what=what)
            # R19b: whether branch protection lets an app merge, and needs it on a bypass list.
            merged = await g.call(
                "PUT",
                f"/repos/{repo}/pulls/{number}/merge",
                json={"merge_method": style, "commit_message": f"Merge {what}{credit(ctx)}"},
                what=what,
                write=True,
            )
            if not (merged or {}).get("merged"):
                raise ToolError(f"GitHub didn't merge {what}")
            pr = await g.call("GET", f"/repos/{repo}/pulls/{number}", what=what)
            return await pull_summary(g, repo, pr)

    return server
