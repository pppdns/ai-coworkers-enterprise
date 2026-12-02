"""``build_server``: the FastMCP server with the BookStack tools and their risk classes.

BookStack's API can't act as another user, so the server checks the requester's own
permission on every object before it reads or writes it (M11), with BookStack's rules: an
entity's permissions for a role, else its "everyone else" permissions, else its parent's
(page, chapter, book), else the role's own permission for that type. Writes then go through the
agent's bot's own account, with the token the platform keeps for it, so BookStack applies the
bot's permissions too and shows the bot as their author (R15c); they name the requester and the
agent. A bot without a token here can't write.
"""

from __future__ import annotations

import html
from collections.abc import Mapping
from typing import Annotated, Any, Literal, Self

import httpx
from fastmcp import Context, FastMCP
from fastmcp.exceptions import ToolError
from pydantic import Field

RISKS = {
    "search": "read",
    "get_page": "read",
    "comment_on_page": "write",
    "create_page": "hard_write",
    "update_page": "hard_write",
}
Audience = Literal["public", "restricted"]
Action = Literal["view", "create", "update"]
MAX_PAGE_CHARS = 20_000


class _BookStack:
    """One call's view of BookStack: reads as the shared account, with the requester's
    permissions, and writes as the bot (``writer``)."""

    def __init__(
        self,
        base_url: str,
        token: str,
        email: str | None,
        requester: str | None,
        public_role: str,
        transport: httpx.AsyncBaseTransport | None,
        writer: tuple[str, str | None] | None = None,
    ) -> None:
        def client(token: str) -> httpx.AsyncClient:
            return httpx.AsyncClient(
                base_url=base_url.rstrip("/") + "/api",
                headers={"Authorization": f"Token {token}"},
                transport=transport,
                timeout=20.0,
            )

        self._client = client(token)
        # The bot's name and its token, or None when the bot has none here.
        self._bot, bot_token = writer or ("the agent's bot", None)
        self._writer = client(bot_token) if bot_token else None
        self.login = requester  # the person's own name, for credits; their account is the email
        self._email = email
        self._public_role = public_role
        self.user: dict[str, Any] | None = None  # id and role IDs, once looked up
        self._perms: dict[tuple[str, int], dict[str, Any]] = {}
        self._roles: dict[int, set[str]] = {}
        self._public_role_id: int | None = None
        self._book_slugs: dict[int, str] = {}

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._client.aclose()
        if self._writer is not None:
            await self._writer.aclose()

    async def call(self, method: str, path: str, *, what: str, **kwargs: Any) -> Any:
        return await self._send(self._client, None, method, path, what, kwargs)

    async def write(self, method: str, path: str, *, what: str, **kwargs: Any) -> Any:
        """A write as the bot: BookStack checks the bot's own permissions and credits it."""
        if self._writer is None:
            raise ToolError(
                f"{self._bot} has no BookStack account with API access to write with; an admin "
                "adds it to the connector's BOT_GROUPS with a role that has 'Access system API'"
            )
        return await self._send(self._writer, f"the bot {self._bot}", method, path, what, kwargs)

    @staticmethod
    async def _send(
        client: httpx.AsyncClient,
        bot: str | None,
        method: str,
        path: str,
        what: str,
        kwargs: dict[str, Any],
    ) -> Any:
        """One API call; ``bot`` names the bot it's made as, for its refusals."""
        refused = f"{bot} can't see or change it" if bot else "the requester can't see it"
        try:
            resp = await client.request(method, path, **kwargs)
        except httpx.HTTPError:
            raise ToolError("BookStack didn't answer; try again later") from None
        if resp.status_code < 300:
            if not resp.content:
                return None
            ctype = resp.headers.get("content-type", "")
            return resp.json() if "json" in ctype else resp.text
        match resp.status_code:
            case 403 | 404:
                raise ToolError(f"{what} wasn't found, or {refused}")
            case 401:
                raise ToolError("BookStack refused the platform's credential")
            case 422:
                raise ToolError(f"BookStack refused {bot or 'it'}: " + resp.text[:300])
            case code:
                raise ToolError(f"BookStack answered with HTTP {code}")

    async def requester(self) -> dict[str, Any]:
        """The requester's BookStack user: its ID and its role IDs."""
        if self.user is None:
            if self._email is None:  # own-account mode: the token's account reads as itself
                self.user = {"id": None, "roles": None}
                return self.user
            found = await self.call(
                "GET", "/users", params={"filter[email]": self._email}, what="the requester"
            )
            want = self._email.lower()
            users = [
                u for u in (found or {}).get("data") or [] if u.get("email", "").lower() == want
            ]
            if not users:
                raise ToolError("the requester has no BookStack account")
            full = await self.call("GET", f"/users/{users[0]['id']}", what="the requester")
            self.user = {"id": full["id"], "roles": [r["id"] for r in full.get("roles") or []]}
        return self.user

    async def _entity_perms(self, kind: str, entity_id: int) -> dict[str, Any]:
        key = (kind, entity_id)
        if key not in self._perms:
            self._perms[key] = await self.call(
                "GET", f"/content-permissions/{kind}/{entity_id}", what=f"{kind} {entity_id}"
            )
        return self._perms[key]

    async def _role_perms(self, role_id: int) -> set[str]:
        if role_id not in self._roles:
            found = await self.call("GET", f"/roles/{role_id}", what=f"role {role_id}")
            self._roles[role_id] = set(found.get("permissions") or [])
        return self._roles[role_id]

    async def role_may(
        self,
        role_id: int,
        action: Action,
        chain: list[tuple[str, int]],
        owner: int | None,
        user_id: int | None,
    ) -> bool:
        """BookStack's rule for one role: the nearest level with an answer decides."""
        for kind, entity_id in chain:
            perms = await self._entity_perms(kind, entity_id)
            for rp in perms.get("role_permissions") or []:
                if rp.get("role_id") == role_id:
                    return bool(rp.get(action))
            fallback = perms.get("fallback_permissions") or {}
            if fallback and not fallback.get("inheriting", True):
                return bool(fallback.get(action))
        kind = chain[0][0] if action != "create" else "page"
        system = await self._role_perms(role_id)
        if f"{kind}-{action}-all" in system:
            return True
        return owner is not None and owner == user_id and f"{kind}-{action}-own" in system

    async def may(
        self, action: Action, chain: list[tuple[str, int]], owner: int | None = None
    ) -> bool:
        """Whether the requester may do ``action`` on the first entity of ``chain`` (itself,
        then its parents)."""
        user = await self.requester()
        if user["roles"] is None:
            return True
        for role_id in user["roles"]:
            if await self.role_may(role_id, action, chain, owner, user["id"]):
                return True
        return False

    async def may_comment(self) -> bool:
        """BookStack has no per-page comment permission: a role may comment, or not."""
        user = await self.requester()
        if user["roles"] is None:
            return True
        for role_id in user["roles"]:
            if "comment-create-all" in await self._role_perms(role_id):
                return True
        return False

    async def audience(self, chain: list[tuple[str, int]], owner: int | None) -> Audience:
        """``public`` when the role every employee has may view it; else restricted."""
        if self._public_role_id is None:
            roles = await self.call("GET", "/roles", what="the roles")
            ids = [
                r["id"]
                for r in roles.get("data") or []
                if r.get("display_name") == self._public_role
            ]
            self._public_role_id = ids[0] if ids else -1
        if self._public_role_id < 0:
            return "restricted"
        public = await self.role_may(self._public_role_id, "view", chain, owner, None)
        return "public" if public else "restricted"


async def _book_slug(b: _BookStack, page: dict[str, Any]) -> str:
    if page.get("book_slug"):
        return page["book_slug"]
    book_id = page["book_id"]
    if book_id not in b._book_slugs:
        book = await b.call("GET", f"/books/{book_id}", what=f"book {book_id}")
        b._book_slugs[book_id] = book.get("slug") or str(book_id)
    return b._book_slugs[book_id]


class _Hidden(ToolError):
    """The requester may not see it: search leaves such a hit out; any other error fails."""


def _chain(page: dict[str, Any]) -> list[tuple[str, int]]:
    chain = [("page", page["id"])]
    if page.get("chapter_id"):
        chain.append(("chapter", page["chapter_id"]))
    chain.append(("book", page["book_id"]))
    return chain


def build_server(
    base_url: str,
    token: str,
    *,
    public_url: str | None = None,
    public_role: str = "Editor",
    read_only: bool = False,
    own_account: bool = False,
    bot_credentials: Mapping[str, tuple[str, str]] | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> FastMCP:
    """The BookStack MCP server.

    - ``token`` is ``<id>:<secret>`` of an admin account, which must see everything so it can
      check the requester's permissions.
    - The requester is the BookStack user whose email is ``_meta.act_as`` (BookStack has no
      usernames); the platform finds that email for them (D38). ``_meta.requester``, the
      person's own login, names them in credits.
    - ``public_role``: the role every employee has; content it can view is ``public`` (S22).
    - ``bot_credentials``: bot → its account's email and the ``<id>:<secret>`` token it writes
      with (R15c). A write goes through the token of ``_meta.bot``; a bot without one can't
      write.
    - ``read_only``, ``own_account`` and ``transport`` as in the Redmine server.
    """
    links = (public_url or base_url).rstrip("/")
    server = FastMCP("bookstack", mask_error_details=True)

    def meta_of(ctx: Context) -> dict[str, Any]:
        return dict(ctx.request_context.meta or {}) if ctx.request_context else {}

    def bookstack(ctx: Context) -> _BookStack:
        meta = meta_of(ctx)
        act_as = meta.get("act_as")
        if not (isinstance(act_as, str) and act_as.strip()):
            act_as = None
        if act_as is None and not own_account:
            raise ToolError("this server only acts for a named requester")
        requester = meta.get("requester")
        if not (isinstance(requester, str) and requester.strip()):
            requester = None if meta.get("as_bot") else act_as  # a bot's own run has no one
        bot = meta.get("bot")
        writer = None
        if isinstance(bot, str) and bot:
            found = (bot_credentials or {}).get(bot)
            writer = (bot, found[1] if found else None)
        return _BookStack(base_url, token, act_as, requester, public_role, transport, writer)

    def credit(ctx: Context, login: str | None) -> str:
        agent = meta_of(ctx).get("agent") or "an agent"
        return f"for @{login} via the agent {agent}" if login else f"via {agent}"

    async def url(b: _BookStack, page: dict[str, Any]) -> str:
        return f"{links}/books/{await _book_slug(b, page)}/page/{page.get('slug')}"

    def tool(name: str, *, title: str) -> Any:
        risk = RISKS[name]
        return server.tool(
            name=name,
            meta={"risk": risk},
            annotations={"title": title, "readOnlyHint": risk == "read"},
        )

    async def visible_page(b: _BookStack, page_id: int) -> dict[str, Any]:
        page = await b.call("GET", f"/pages/{page_id}", what=f"page {page_id}")
        if page.get("draft") or not await b.may("view", _chain(page), page.get("owned_by")):
            raise _Hidden(f"page {page_id} wasn't found, or the requester can't see it")
        return page

    async def summary(b: _BookStack, page: dict[str, Any]) -> dict[str, Any]:
        return {
            "audience": await b.audience(_chain(page), page.get("owned_by")),
            "id": page["id"],
            "name": page.get("name"),
            "url": await url(b, page),
            "book_id": page.get("book_id"),
            "updated_at": page.get("updated_at"),
        }

    @tool("search", title="Search the wiki")
    async def search(
        query: Annotated[str, Field(min_length=1, description="Words to look for")],
        ctx: Context,
        limit: Annotated[int, Field(ge=1, le=20)] = 8,
    ) -> list[dict[str, Any]]:
        """Wiki pages the requester may read that match, best first, with a short preview."""
        async with bookstack(ctx) as b:
            await b.requester()  # an unknown requester fails here, not as hidden results

            async def hits(words: str) -> list[dict[str, Any]]:
                found = await b.call(
                    "GET",
                    "/search",
                    params={"query": f"{words} {{type:page}}", "count": min(limit * 2, 40)},
                    what="the search",
                )
                return (found or {}).get("data") or []

            # BookStack matches pages with every word; when that finds nothing, try the
            # longest words one by one, so a long question still finds its page.
            results = await hits(query)
            if not results and len(words := query.split()) > 1:
                seen: set[int] = set()
                for word in sorted(words, key=len, reverse=True)[:3]:
                    for hit in await hits(word):
                        if hit["id"] not in seen:
                            seen.add(hit["id"])
                            results.append(hit)
            out: list[dict[str, Any]] = []
            for hit in results:
                if hit.get("type") != "page" or len(out) >= limit:
                    continue
                try:
                    page = await visible_page(b, hit["id"])
                except _Hidden:
                    continue  # not the requester's to see: left out, not named
                preview = (hit.get("preview_html") or {}).get("content") or ""
                out.append(
                    await summary(b, page)
                    | {"book": (hit.get("book") or {}).get("name"), "preview": _text(preview)[:300]}
                )
            return out

    @tool("get_page", title="Read a wiki page")
    async def get_page(page_id: int, ctx: Context) -> dict[str, Any]:
        """One wiki page's text, with when it was last updated and its tags."""
        async with bookstack(ctx) as b:
            page = await visible_page(b, page_id)
            text = await b.call("GET", f"/pages/{page_id}/export/plaintext", what=f"page {page_id}")
            base = await summary(b, page)
        text = text if isinstance(text, str) else ""
        return base | {
            "text": text[:MAX_PAGE_CHARS],
            "truncated": len(text) > MAX_PAGE_CHARS,
            "created_at": page.get("created_at"),
            "tags": [
                {"name": t.get("name"), "value": t.get("value")} for t in page.get("tags") or []
            ],
        }

    if read_only:
        return server

    @tool("comment_on_page", title="Comment on a wiki page")
    async def comment_on_page(
        page_id: int, text: Annotated[str, Field(min_length=1)], ctx: Context
    ) -> dict[str, Any]:
        """Add a comment to a wiki page, for example to flag that it's out of date."""
        async with bookstack(ctx) as b:
            page = await visible_page(b, page_id)
            if not await b.may_comment():
                raise ToolError("the requester may not comment in the wiki")
            body = "".join(f"<p>{html.escape(p)}</p>" for p in text.split("\n\n") if p.strip())
            body += f"<p><em>({html.escape(credit(ctx, b.login))})</em></p>"
            await b.write(
                "POST", "/comments", json={"page_id": page_id, "html": body}, what=f"page {page_id}"
            )
            link = await url(b, page)
        return {"audience": "public", "id": page_id, "url": link, "commented": True}

    @tool("create_page", title="Create a wiki page")
    async def create_page(
        name: Annotated[str, Field(min_length=1, max_length=255)],
        markdown: Annotated[str, Field(min_length=1)],
        ctx: Context,
        book_id: int | None = None,
        chapter_id: int | None = None,
    ) -> dict[str, Any]:
        """Create a page in a book or a chapter the requester may add pages to."""
        if (book_id is None) == (chapter_id is None):
            raise ToolError("give exactly one of book_id and chapter_id")
        async with bookstack(ctx) as b:
            chain: list[tuple[str, int]]
            if chapter_id is not None:
                chapter = await b.call(
                    "GET", f"/chapters/{chapter_id}", what=f"chapter {chapter_id}"
                )
                chain = [("chapter", chapter_id), ("book", chapter["book_id"])]
            else:
                assert book_id is not None
                chain = [("book", book_id)]
            if not await b.may("view", chain) or not await b.may("create", chain):
                raise ToolError("the requester may not add pages there")
            body: dict[str, Any] = {
                "name": name,
                "markdown": markdown,
                "changelog": f"Created {credit(ctx, b.login)}"[:180],
            }
            body |= {"chapter_id": chapter_id} if chapter_id is not None else {"book_id": book_id}
            page = await b.write("POST", "/pages", json=body, what="the new page")
            user = await b.requester()
            if user["id"] is not None:  # the requester owns what they had made (the bot wrote it)
                await b.call(
                    "PUT",
                    f"/content-permissions/page/{page['id']}",
                    json={"owner_id": user["id"]},
                    what=f"page {page['id']}",
                )
                page["owned_by"] = user["id"]
            return await summary(b, page)

    @tool("update_page", title="Edit a wiki page")
    async def update_page(
        page_id: int,
        markdown: Annotated[str, Field(min_length=1, description="The page's whole new text")],
        summary_of_change: Annotated[str, Field(min_length=1, max_length=120)],
        ctx: Context,
        name: Annotated[str | None, Field(max_length=255)] = None,
    ) -> dict[str, Any]:
        """Replace a page's text, as a new revision the page's history keeps."""
        async with bookstack(ctx) as b:
            page = await visible_page(b, page_id)
            if not await b.may("update", _chain(page), page.get("owned_by")):
                raise ToolError(f"the requester may not edit page {page_id}")
            body: dict[str, Any] = {
                "markdown": markdown,
                "changelog": f"{summary_of_change} ({credit(ctx, b.login)})"[:180],
            }
            if name:
                body["name"] = name
            updated = await b.write("PUT", f"/pages/{page_id}", json=body, what=f"page {page_id}")
            return await summary(b, updated)

    return server


def _text(fragment: str) -> str:
    """Plain text of a search preview: tags dropped, entities decoded."""
    out, depth = [], 0
    for ch in fragment:
        if ch == "<":
            depth += 1
        elif ch == ">":
            depth = max(0, depth - 1)
        elif depth == 0:
            out.append(ch)
    return html.unescape("".join(out)).strip()
