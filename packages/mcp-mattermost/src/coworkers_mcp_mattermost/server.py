"""``build_server``: the FastMCP server with the Mattermost read tools."""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime
from typing import Annotated, Any, Literal, Self

import httpx
from fastmcp import Context, FastMCP
from fastmcp.exceptions import ToolError
from pydantic import Field

log = logging.getLogger(__name__)

RISKS = {
    "search_posts": "read",
    "get_thread": "read",
    "get_user": "read",
    "channel_members": "read",
}
Audience = Literal["public", "restricted"]
_PERMALINK = re.compile(r"/pl/([a-z0-9]{26})")
_POST_ID = re.compile(r"^[a-z0-9]{26}$")
MAX_POSTS = 50
MAX_MEMBERS = 200


def _when(ms: int | None) -> str | None:
    return datetime.fromtimestamp(ms / 1000, UTC).isoformat() if ms else None


class _Mattermost:
    """One call's reads: as the shared account, checked against the requester's membership."""

    def __init__(
        self, base_url: str, token: str, login: str, transport: httpx.AsyncBaseTransport | None
    ) -> None:
        self._base = base_url.rstrip("/") + "/api/v4"
        self._transport = transport
        self._client = httpx.AsyncClient(
            base_url=self._base,
            headers={"Authorization": f"Bearer {token}"},
            transport=transport,
            timeout=20.0,
        )
        self.login = login
        self._user: dict[str, Any] | None = None
        self._channels: dict[str, dict[str, Any]] = {}
        self._teams: dict[str, str] = {}

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._client.aclose()

    async def call(
        self,
        method: str,
        path: str,
        *,
        what: str,
        client: httpx.AsyncClient | None = None,
        **kw: Any,
    ) -> Any:
        try:
            resp = await (client or self._client).request(method, path, **kw)
        except httpx.HTTPError:
            raise ToolError("Mattermost didn't answer; try again later") from None
        if resp.status_code < 300:
            return resp.json() if resp.content else None
        match resp.status_code:
            case 403 | 404:
                raise ToolError(f"{what} wasn't found, or the requester can't see it")
            case 401:
                raise ToolError("Mattermost refused the platform's credential")
            case code:
                raise ToolError(f"Mattermost answered with HTTP {code}")

    async def requester(self) -> dict[str, Any]:
        if self._user is None:
            try:
                self._user = await self.call(
                    "GET", f"/users/username/{self.login}", what="the requester"
                )
            except ToolError:
                raise ToolError("the requester has no Mattermost account") from None
        return self._user

    async def channel(self, channel_id: str) -> dict[str, Any]:
        if channel_id not in self._channels:
            self._channels[channel_id] = await self.call(
                "GET", f"/channels/{channel_id}", what="the channel"
            )
        return self._channels[channel_id]

    async def team_name(self, team_id: str) -> str:
        if team_id not in self._teams:
            team = await self.call("GET", f"/teams/{team_id}", what="the team")
            self._teams[team_id] = team.get("name") or ""
        return self._teams[team_id]

    async def readable(self, channel: dict[str, Any]) -> bool:
        """A member reads any channel they're in; anyone in its team reads a public one."""
        user = await self.requester()
        member = await self._client.get(f"/channels/{channel['id']}/members/{user['id']}")
        if member.status_code == 200:
            return True
        if channel.get("type") != "O":
            return False
        in_team = await self._client.get(f"/teams/{channel['team_id']}/members/{user['id']}")
        return in_team.status_code == 200

    async def as_requester(self) -> tuple[httpx.AsyncClient, str]:
        """A client with a short-lived access token of the requester's, for a search that
        Mattermost limits to their own channels. The caller revokes it."""
        user = await self.requester()
        made = await self.call(
            "POST",
            f"/users/{user['id']}/tokens",
            json={"description": "coworkers-platform search, revoked after one call"},
            what="a search token",
        )
        client = httpx.AsyncClient(
            base_url=self._base,
            headers={"Authorization": f"Bearer {made['token']}"},
            transport=self._transport,
            timeout=20.0,
        )
        return client, made["id"]

    async def revoke(self, token_id: str) -> None:
        try:
            resp = await self._client.post("/users/tokens/revoke", json={"token_id": token_id})
            ok = resp.status_code == 200
        except httpx.HTTPError:
            ok = False
        if not ok:  # it still lives: say so, without the token itself
            log.warning("couldn't revoke a search token", extra={"token_id": token_id})


def build_server(
    base_url: str,
    token: str,
    *,
    public_url: str | None = None,
    team: str | None = None,
    default_requester: str | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> FastMCP:
    """The Mattermost MCP server, reads only.

    - ``token`` is a system admin's, so it can check membership and make a requester's
      short-lived search token.
    - ``default_requester``: who a call naming nobody reads as (the coding-agent stdio mode);
      without it, such a call is refused.
    - ``team``: the team a tool uses when the call names none (the deployment's own).
    """
    links = (public_url or base_url).rstrip("/")
    default_team = team
    server = FastMCP("mattermost", mask_error_details=True)

    def mattermost(ctx: Context) -> _Mattermost:
        meta = dict(ctx.request_context.meta or {}) if ctx.request_context else {}
        act_as = meta.get("act_as")
        if not (isinstance(act_as, str) and act_as.strip()):
            act_as = default_requester
        if act_as is None:
            raise ToolError("this server only acts for a named requester")
        return _Mattermost(base_url, token, act_as, transport)

    def tool(name: str, *, title: str) -> Any:
        return server.tool(
            name=name,
            meta={"risk": RISKS[name]},
            annotations={"title": title, "readOnlyHint": True},
        )

    async def shaped(m: _Mattermost, post: dict[str, Any], users: dict[str, str]) -> dict[str, Any]:
        channel = await m.channel(post["channel_id"])
        team = await m.team_name(channel.get("team_id") or "") if channel.get("team_id") else ""
        uid = post.get("user_id") or ""
        if uid not in users:
            try:
                found = await m.call("GET", f"/users/{uid}", what="a user")
                users[uid] = found.get("username") or uid
            except ToolError:
                users[uid] = uid
        return {
            "audience": "public" if channel.get("type") == "O" else "restricted",
            "id": post["id"],
            "url": f"{links}/{team}/pl/{post['id']}" if team else None,
            "channel": channel.get("name"),
            "author": users[uid],
            "at": _when(post.get("create_at")),
            "thread": post.get("root_id") or post["id"],
            "text": post.get("message") or "",
        }

    @tool("search_posts", title="Search messages")
    async def search_posts(
        terms: Annotated[
            str, Field(min_length=1, description="Words to find; Mattermost's search syntax")
        ],
        ctx: Context,
        limit: Annotated[int, Field(ge=1, le=MAX_POSTS)] = 10,
    ) -> list[dict[str, Any]]:
        """Messages in the channels the requester is in, newest first, as their own search."""
        async with mattermost(ctx) as m:
            user = await m.requester()
            teams = await m.call("GET", f"/users/{user['id']}/teams", what="the requester's teams")
            client, token_id = await m.as_requester()
            try:
                posts: list[dict[str, Any]] = []
                async with client:
                    for each in teams or []:
                        found = await m.call(
                            "POST",
                            f"/teams/{each['id']}/posts/search",
                            json={"terms": terms, "is_or_search": False, "per_page": limit},
                            what="the search",
                            client=client,
                        )
                        posts += [found["posts"][i] for i in found.get("order") or []]
            finally:
                await m.revoke(token_id)
            posts.sort(key=lambda p: p.get("create_at") or 0, reverse=True)
            users: dict[str, str] = {}
            return [await shaped(m, p, users) for p in posts[:limit]]

    @tool("get_thread", title="Read a thread")
    async def get_thread(
        post: Annotated[str, Field(description="A post's ID or its permalink")], ctx: Context
    ) -> dict[str, Any]:
        """A whole thread, oldest first, if the requester may read its channel."""
        link = _PERMALINK.search(post)
        post_id = link.group(1) if link else post.strip()
        if not _POST_ID.match(post_id):
            raise ToolError("give a post ID or a permalink (…/pl/<id>)")
        async with mattermost(ctx) as m:
            found = await m.call("GET", f"/posts/{post_id}/thread", what="the thread")
            first = found["posts"][found["order"][0]] if found.get("order") else None
            if first is None or not await m.readable(await m.channel(first["channel_id"])):
                raise ToolError("the thread wasn't found, or the requester can't see it")
            ordered = sorted(found["posts"].values(), key=lambda p: p.get("create_at") or 0)
            users: dict[str, str] = {}
            shaped_posts = [await shaped(m, p, users) for p in ordered[:MAX_POSTS]]
        return {
            "audience": shaped_posts[0]["audience"],
            "channel": shaped_posts[0]["channel"],
            "url": shaped_posts[0]["url"],
            "posts": [{k: p[k] for k in ("author", "at", "text")} for p in shaped_posts],
        }

    @tool("get_user", title="Look a person up")
    async def get_user(
        login: Annotated[
            str, Field(pattern=r"^[a-z0-9._-]+$", description="Their username, e.g. jane.doe")
        ],
        ctx: Context,
    ) -> dict[str, Any]:
        """A person's name, job title, and whether they're online, away or out of office."""
        async with mattermost(ctx) as m:
            await m.requester()
            user = await m.call("GET", f"/users/username/{login}", what=f"user {login}")
            status = await m.call("GET", f"/users/{user['id']}/status", what=f"user {login}")
        custom = (user.get("props") or {}).get("customStatus")
        return {
            "audience": "public",
            "login": user.get("username"),
            "name": f"{user.get('first_name', '')} {user.get('last_name', '')}".strip(),
            "title": user.get("position") or "",
            "status": (status or {}).get("status"),
            "custom_status": custom if isinstance(custom, str) else None,
            "active": not user.get("delete_at"),
        }

    @tool("channel_members", title="List a channel's members")
    async def channel_members(
        channel: Annotated[
            str,
            Field(
                pattern=r"^[a-z0-9_-]+$",
                description="The channel's name, e.g. team-billing",
            ),
        ],
        ctx: Context,
        team: Annotated[
            str | None,
            Field(
                pattern=r"^[a-z0-9_-]+$",
                description="The Mattermost team's name; leave it out for the company's team",
            ),
        ] = None,
    ) -> dict[str, Any]:
        """Who is in a channel the requester may read, such as a team's own channel."""
        team = team or default_team
        if team is None:
            raise ToolError("name the Mattermost team: this server has no default team")
        async with mattermost(ctx) as m:
            found = await m.call(
                "GET", f"/teams/name/{team}/channels/name/{channel}", what=f"channel {channel}"
            )
            if not await m.readable(found):
                raise ToolError(f"channel {channel} wasn't found, or the requester can't see it")
            members = await m.call(
                "GET",
                f"/users?in_channel={found['id']}&per_page={MAX_MEMBERS}&active=true",
                what=f"channel {channel}",
            )
        return {
            "audience": "public" if found.get("type") == "O" else "restricted",
            "channel": channel,
            "members": [
                {"login": u.get("username"), "title": u.get("position") or ""}
                for u in members or []
                if not u.get("is_bot")
            ],
        }

    return server
